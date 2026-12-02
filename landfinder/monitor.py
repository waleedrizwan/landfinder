"""What a run is doing: its log, the stop signal, timings and blocks, and the progress file the dashboard reads."""
import glob, json, os, re, subprocess, sys, threading, time
from collections import Counter, deque
from contextlib import contextmanager
from datetime import datetime
from html import unescape

from . import paths

STOP = threading.Event()
_LOG_LOCK = threading.Lock()


def log(msg):
    name = threading.current_thread().name
    tag = "" if name == "MainThread" else "%s " % name
    line = "[%s] %s%s" % (datetime.now().strftime("%H:%M:%S"), tag, msg)
    with _LOG_LOCK:
        print(line, flush=True)
    LIVE.lines.append(line)


BROWSER_USE_HOUR, PROXY_GB, DIRECT_GB = 0.02, 5.0, 0.20  # Browser Use cloud prices, USD (checked 2026-11-02)


def source_of(url):
    return next((s for s in ("properstar", "landwatch", "kijiji", "realtor", "olx", "mercadolibre", "ieichiba", "zillow",
                             "immobiliare", "encuentra24", "homes") if s in url), "other")


def mins(secs):
    return "%dm%02ds" % divmod(int(secs), 60)


class Metrics:
    """Timings and bytes for every page fetched, every Chrome window and every phase of a run. Each event goes to
    logs/metrics-<time>.jsonl as it happens; summary() adds them up at the end to show where the time and data go."""

    def __init__(self):
        self.events, self.lock, self.t0, self.file = [], threading.Lock(), time.time(), None
        self.run = datetime.now().strftime("%Y-%m-%d-%H%M%S")
        self.path = os.path.join(paths.LOGS, "metrics-%s.jsonl" % self.run)

    def add(self, kind, **e):
        e = dict(kind=kind, t=round(time.time() - self.t0, 2), worker=threading.current_thread().name, **e)
        with self.lock:
            self.events.append(e)
            if self.file is None:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                self.file = open(self.path, "a")
            self.file.write(json.dumps(e) + "\n")
            self.file.flush()

    @contextmanager
    def phase(self, name):
        t, main = time.time(), threading.current_thread().name == "MainThread"
        LIVE.phases[name] = t
        if main:  # the HTTP sites' phases run in their own threads alongside; the dashboard shows those per thread
            LIVE.phase = name
        try:
            yield
        finally:
            self.add("phase", name=name, secs=round(time.time() - t, 2))
            if main:
                LIVE.phase = None

    def summary(self):
        """What the run spent its time and bandwidth on, as lines of text."""
        ev = list(self.events)
        fetches = [e for e in ev if e["kind"] == "fetch"]
        out = ["run took %s; phases: %s" % (mins(time.time() - self.t0), ", ".join(
            "%s %s" % (e["name"], mins(e["secs"])) for e in ev if e["kind"] == "phase"))]

        # seconds per page, by stage: nav = loading the page (or the HTTP request), ready = waiting for the listings
        # to appear, read = copying the HTML out, delay = polite pause before the next page, waits = blocks and retries
        listed = {}
        for e in ev:
            if e["kind"] == "parsed":
                listed.setdefault(e["source"], []).append(e["n"])
        fmt = "%-28s %5s %4s %6s | %5s %5s %5s %5s %5s | %7s %7s %4s | %6s"
        out += ["", fmt % ("fetches", "pages", "fail", "median", "nav", "ready", "read", "delay", "waits",
                           "KB/page", "MB", "req", "list/p")]
        groups = {}
        for e in fetches:
            groups.setdefault((e["via"], e["source"], e["what"]), []).append(e)
        for (via, src, what), es in sorted(groups.items()):
            n = len(es)
            avg = lambda k: "%.1f" % (sum(e.get(k) or 0 for e in es) / n)
            lp = listed.get(src) if what == "search" else None
            out.append(fmt % ("%s %s %s" % (via, src, what), n, sum(not e["ok"] for e in es),
                              "%.1fs" % sorted(e["secs"] for e in es)[n // 2], avg("nav_s"), avg("ready_s"),
                              avg("read_s"), avg("delay_s"), avg("wait_s"),
                              "%.0f" % (sum(e["bytes"] for e in es) / n / 1024), "%.1f" % (sum(e["bytes"] for e in es) / 1e6),
                              avg("requests") if via == "chrome" else "-", "%.0f" % (sum(lp) / len(lp)) if lp else "-"))

        bad = Counter()
        for e in fetches:
            for b in e.get("blocked") or []:
                bad["%s blocked (%s)" % (e["source"], b)] += 1
            if e.get("errors"):
                bad["%s fetch errors" % e["source"]] += e["errors"]
            if e.get("ready_hit") is False:
                bad["%s listings never appeared (waited 20s)" % e["source"]] += 1
            for st in e.get("statuses") or [e.get("status")]:
                if st and st != 200:
                    bad["%s HTTP %s" % (e["source"], st)] += 1
        if bad:
            out += ["", "problems: " + "; ".join("%s x%d" % kv for kv in bad.most_common())]

        jobs = sorted((e for e in ev if e["kind"] == "job"), key=lambda e: -e["secs"])
        if jobs:
            out += ["", "slowest browser jobs: " + ", ".join("%s %s %s (%d pages)" % (e["source"], e["key"], mins(e["secs"]),
                                                                                    e["pages"]) for e in jobs[:5])]

        wins = [e for e in ev if e["kind"] == "window"]
        http = sum(e["bytes"] for e in fetches if e["via"] == "http")
        if wins:
            hours = sum(w["open_s"] for w in wins) / 3600
            gb = sum(w["bytes"] for w in wins) / 1e9
            pages = sum(w["pages"] for w in wins)
            types, hosts = Counter(), Counter()
            for w in wins:
                types.update(w["types"])
                hosts.update(w.get("hosts") or {})
            out += ["", "chrome: %d windows, %.2f browser-hours, %.1fs to launch on average, busy %d%% of the time open "
                        "(the rest is idle at the end of the queue), %d pages, %.1f MB = %.0f KB/page" % (
                            len(wins), hours, sum(w["launch_s"] for w in wins) / len(wins),
                            100 * sum(w["busy_s"] for w in wins) / max(1, hours * 3600), pages, gb * 1e3,
                            gb * 1e6 / max(1, pages)),
                    "  downloaded by type: " + ", ".join("%s %.1f MB" % (t, b / 1e6) for t, b in types.most_common(7)),
                    "  biggest type + host: " + ", ".join("%s %.1f MB" % (h, b / 1e6) for h, b in hosts.most_common(12))]
            browser, proxy, direct = hours * BROWSER_USE_HOUR, gb * PROXY_GB, gb * DIRECT_GB
            out.append("  Browser Use cloud for this run: browser $%.3f + residential proxy $%.3f = $%.3f "
                       "(direct instead of proxy: $%.3f); per 1,000 Chrome pages: $%.2f" % (
                           browser, proxy, browser + proxy, browser + direct, (browser + proxy) / max(1, pages) * 1000))
        out.append("plain HTTP: %.1f MB" % (http / 1e6))
        return out

    def run_summary(self, args=""):
        """This run in one line for data/runs.jsonl: pages, failures and blocks per site, for the dashboard's history."""
        with self.lock:
            ev = list(self.events)
        pages, failed, blocks = Counter(), Counter(), Counter()
        for e in ev:
            if e["kind"] == "fetch":
                pages[e["source"]] += 1
                failed[e["source"]] += not e["ok"]
            elif e["kind"] == "block":
                blocks[e["source"]] += 1
        return dict(run=self.run, start=datetime.fromtimestamp(self.t0).isoformat(timespec="seconds"),
                    secs=round(time.time() - self.t0), args=args, pages=dict(pages), failed=dict(failed), blocks=dict(blocks),
                    gave_up=[e["source"] for e in ev if e["kind"] == "gave_up"])

    def report(self, args=""):
        lines = self.summary()
        with open(self.path.replace(".jsonl", "-summary.txt"), "w") as f:
            f.write("\n".join(lines) + "\n")
        for line in lines:
            log(line)
        log("metrics: %s (+ -summary.txt)" % os.path.relpath(self.path, paths.ROOT))
        os.makedirs(paths.DATA, exist_ok=True)
        with open(os.path.join(paths.DATA, "runs.jsonl"), "a") as f:
            f.write(json.dumps(self.run_summary(args)) + "\n")


METRICS = Metrics()


class Live:
    """What the run is doing right now, for the dashboard window (dashboard.py, fed through data/progress.json).
    The numbers come from METRICS' events; this only tracks each thread's current page."""

    def __init__(self):
        self.lock = threading.Lock()
        self.lines = deque(maxlen=80)  # the latest log lines
        self.workers = {}  # thread name -> what it's fetching now
        self.phases = {}  # phase name -> when it started
        self.phase, self.jobs_total, self.args, self.store, self.t0, self.ended = None, 0, "", None, time.time(), False
        self.step = None  # the step of the current phase, once the searches are done: dict(text, done, total, since)

    def now(self, url, label="", what="search"):
        with self.lock:
            self.workers[threading.current_thread().name] = dict(label=label or url, url=url, what=what, since=time.time(), busy=True)

    def set_step(self, text=None, done=None, total=None):
        """What the run is doing after the searches (verifying, translating, writing the outputs), with how far it has
        got when it can count: shown in place of the search progress, so the window doesn't look finished or stuck."""
        with self.lock:
            if text is None:
                self.step = None
            else:
                since = self.step["since"] if self.step and self.step["text"] == text else time.time()
                self.step = dict(text=text, done=done, total=total, since=since)

    def idle(self, note="finished"):
        with self.lock:
            self.workers[threading.current_thread().name] = dict(label=note, url="", what="", since=time.time(), busy=False)

    def snapshot(self):
        now = time.time()
        with METRICS.lock:
            ev = list(METRICS.events)
        sites, per_worker = {}, Counter()
        for e in ev:
            if e["kind"] == "fetch":
                s = sites.setdefault(e["source"], dict(pages=0, failed=0, blocked=0, passed=0, verify=0, recent=0, new=0, secs=0.0, via=e["via"]))
                s["pages"] += 1
                s["failed"] += not e["ok"]
                s["passed"] += bool(e.get("blocked")) and e["ok"]
                s["verify"] += e["what"] == "verify"
                s["secs"] += e["secs"]
                s["recent"] += METRICS.t0 + e["t"] > now - 60
                per_worker[e["worker"]] += 1
            elif e["kind"] == "parsed":
                sites.setdefault(e["source"], dict(pages=0, failed=0, blocked=0, passed=0, verify=0, recent=0, new=0, secs=0.0, via=""))["new"] += e["new"]
            elif e["kind"] == "block":
                sites.setdefault(e["source"], dict(pages=0, failed=0, blocked=0, passed=0, verify=0, recent=0, new=0, secs=0.0, via=e["via"]))["blocked"] += 1
        blocks = [dict(time=datetime.fromtimestamp(METRICS.t0 + e["t"]).strftime("%H:%M:%S"), source=e["source"], via=e["via"],
                       how=e["how"], detail=e["detail"], url=e["url"], worker=e["worker"])
                  for e in ev if e["kind"] == "block"][::-1][:60]
        history = []
        try:
            with open(os.path.join(paths.DATA, "runs.jsonl")) as f:
                history = [json.loads(line) for line in f if line.strip()][-30:]
        except (OSError, ValueError):
            pass
        history.append(dict(METRICS.run_summary(self.args), live=True))
        done = sum(e["kind"] == "job" for e in ev)
        eta = None
        if self.phase == "chrome pool" and done >= 3 and self.jobs_total > done:
            eta = (now - self.phases["chrome pool"]) / done * (self.jobs_total - done)
        with self.lock:
            workers = [dict(name=n, pages=per_worker[n], since_s=round(now - w["since"]), **w) for n, w in self.workers.items()]
            step = dict(self.step, since_s=round(now - self.step["since"])) if self.step else None
            step and step.pop("since")
        workers.sort(key=lambda w: (w["name"][0] != "W", len(w["name"]), w["name"]))
        return dict(started=datetime.fromtimestamp(self.t0).strftime("%H:%M:%S"), elapsed_s=round(now - self.t0),
                    phase=self.phase, step=step, stopping=STOP.is_set(), args=self.args, jobs=dict(total=self.jobs_total, done=done),
                    eta_s=round(eta) if eta else None, listings_new=sum(s["new"] for s in sites.values()),
                    on_disk=len(self.store.urls) if self.store else None, workers=workers,
                    sites=[dict(source=k, **v) for k, v in sorted(sites.items())], blocks=blocks, history=history,
                    given_up=sorted(GIVEN_UP), give_up_after=GIVE_UP_AFTER, ended=self.ended, log=list(self.lines))


LIVE = Live()
_BLOCK_LOCK = threading.Lock()
WALLS = Counter()  # site -> blocked pages in a row (a page that parsed resets it)
GIVEN_UP = set()  # sites skipped for the rest of the run: they blocked GIVE_UP_AFTER pages in a row
GIVE_UP_AFTER = 3  # --give-up; 0 = keep trying every page


def page_title(html):
    m = re.search(r"<title[^>]*>(.*?)</title>", html or "", re.S | re.I)
    return re.sub(r"\s+", " ", unescape(m.group(1))).strip() if m else ""


def note_block(source, kind, url, detail="", via="chrome"):
    """Record that a site refused or challenged us, i.e. took us for a bot: a bot-check page in Chrome (kind "wall":
    Properstar's Azure WAF, Cloudflare's "Just a moment", "Access Denied"), an HTTP 401/403/429/503 ("http 403"), a
    results page with no listing data on it ("no data": a captcha or sign-in page, or a new layout), or an API that
    answered with a wall instead of JSON. The event goes to the run's metrics and to data/blocks.jsonl, which the
    dashboard reads to show when, where and how often each site has blocked us, this run and across runs."""
    e = dict(time=datetime.now().isoformat(timespec="seconds"), run=METRICS.run, source=source, via=via, how=kind,
             detail=re.sub(r"\s+", " ", detail or "").strip()[:80], url=url)
    METRICS.add("block", **{k: v for k, v in e.items() if k not in ("time", "run")})
    gave_up = False
    with _BLOCK_LOCK:
        os.makedirs(paths.DATA, exist_ok=True)
        with open(os.path.join(paths.DATA, "blocks.jsonl"), "a") as f:
            f.write(json.dumps(e) + "\n")
        WALLS[source] += 1
        if GIVE_UP_AFTER and WALLS[source] >= GIVE_UP_AFTER and source not in GIVEN_UP:
            GIVEN_UP.add(source)
            gave_up = True
    if gave_up:  # retrying every remaining page would cost ~3 min each and only send the site more refused requests
        METRICS.add("gave_up", source=source, after=WALLS[source])
        log("%s has blocked %d pages in a row: skipping the rest of its pages this run (its listings on disk stay on "
            "the site; the next run tries again; --give-up 0 keeps trying)" % (source, WALLS[source]))


def page_ok(source):
    """A page from this site parsed (or a verify page loaded): its run of blocks is over."""
    with _BLOCK_LOCK:
        WALLS[source] = 0


def given_up(url_or_source):
    return (source_of(url_or_source) if "/" in url_or_source else url_or_source) in GIVEN_UP


def save_progress():
    """Write what the run is doing now to data/progress.json, atomically, for the dashboard window (dashboard.py)."""
    tmp = os.path.join(paths.DATA, "progress.json.tmp")
    os.makedirs(paths.DATA, exist_ok=True)
    with open(tmp, "w") as f:
        json.dump(LIVE.snapshot(), f)
    os.replace(tmp, os.path.join(paths.DATA, "progress.json"))


def write_progress(every=2.0):
    """Keep data/progress.json current in a background thread, and honour the window's Stop button: a file called
    data/stop ends the run the way Ctrl-C does (the pages in progress finish, then the outputs are built)."""
    stop_file = os.path.join(paths.DATA, "stop")
    if os.path.exists(stop_file):  # left over from an earlier run
        os.remove(stop_file)

    def run():
        while True:
            try:
                if os.path.exists(stop_file):
                    os.remove(stop_file)
                    if not STOP.is_set():
                        STOP.set()
                        log("stop requested from the dashboard - finishing the pages in progress, then saving")
                save_progress()
            except Exception as e:
                log("progress file: %s" % str(e)[:100])
            time.sleep(every)

    threading.Thread(target=run, name="progress", daemon=True).start()


def dashboard_python():
    """A Python with a usable Tk (8.6+) for the window: this one, else a Homebrew one. macOS's own Python ships Tk 8.5,
    which hangs on recent macOS; dashboard.py needs only the standard library, so any Python with Tk will do."""
    candidates = [sys.executable] + sorted(glob.glob("/opt/homebrew/bin/python3.1[0-9]"), reverse=True) + ["/usr/local/bin/python3"]
    for py in candidates:
        if not os.path.exists(py):
            continue
        try:
            p = subprocess.run([py, "-c", "import tkinter; print(tkinter.TkVersion)"], capture_output=True, text=True, timeout=20)
            if p.returncode == 0 and float(p.stdout.strip() or 0) >= 8.6:
                return py
        except Exception:
            pass
    return None


def open_dashboard():
    """Open the dashboard window (dashboard.py, a Tk app) as its own process; it reads data/progress.json."""
    py = dashboard_python()
    if not py:
        log("no dashboard window: no Python with Tk 8.6+ found (brew install python-tk@3.12); the run goes on without it")
        return
    try:
        subprocess.Popen([py, "-m", "landfinder.dashboard", paths.DATA], cwd=paths.ROOT,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        log("couldn't open the dashboard window: %s" % str(e)[:100])
