"""Fetching pages: real Chrome windows (Browser) and plain HTTP requests (Plain)."""
import random, re, threading, time
from collections import Counter

import requests

from ..monitor import LIVE, METRICS, given_up, log, note_block, page_ok, page_title, source_of
from .chrome import Chrome, kill_tree

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")

TILE_SCALE = 0.5  # tiled windows draw pages at half size

# Ads, analytics, maps, sign-in widgets, monitoring, web fonts and LandWatch's own scripts (its listings are in the
# HTML): about 88% of what Chrome downloaded, none of it needed to read the listings (measured with --test, 945 ->
# 110 KB a page). Blocked in Chrome itself, so its cache keeps working. --load-all turns this off.
BLOCK_URLS = ["*%s*" % h for h in (
    "googletagmanager.com", "google-analytics.com", "maps.googleapis.com", "mapsresources-pa.googleapis.com",
    "maps.gstatic.com", "doubleclick.net", "googlesyndication.com", "adtrafficquality.google", "facebook.net",
    "facebook.com/tr", "accounts.google.com", "go-mpulse.net", "id5-sync.com", "criteo.com", "criteo.net",
    "licdn.com", "listhub.net", "mxpnl.com", "msecnd.net", "pingdom.net", "fonts.gstatic.com", "fonts.googleapis.com",
    ".woff2", ".woff", ".ttf", ".otf", "landwatch.com/*.js")]

DRIVERS = set()  # Chrome and browser-use daemon processes of open Browsers; whatever is left at the end of a run gets stopped


class Browser:
    """Real Google Chrome, driven through browser-use (chrome.py). Several big portals block plain scripts and
    headless browsers, so by default a visible Chrome window opens and is reused for every page."""

    BLOCK_TITLES = ("access denied", "service unavailable", "just a moment", "attention required",
                    "are you a robot", "pardon our interruption", "azure waf", "verification required")

    def __init__(self, headless=False, delay=2.5, slot=None, block=True):
        """slot = (x, y, w, h) to show a small tiled window; None = off-screen and minimized.
        block = skip downloading BLOCK_URLS."""
        self.delay = delay
        self.headless = headless
        self.slot = slot
        self.label = ""
        self.block = block
        self.net = {"bytes": 0, "requests": 0, "types": Counter(), "hosts": Counter()}
        self.pages, self.busy, t = 0, 0.0, time.time()
        self.page = None
        self._launch()
        self.opened, self.launch_s = time.time(), time.time() - t

    def _launch(self):
        headless = self.headless
        args = ["--disable-blink-features=AutomationControlled",
                "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                "--disable-backgrounding-occluded-windows", "--lang=en-US", "--accept-lang=en-US",
                "--blink-settings=imagesEnabled=false"]  # the parsers only read text, so pages load much lighter
        if self.slot:
            x, y, w, h = self.slot
            # small window, content drawn at half scale so sites still get their desktop layout
            args += ["--window-position=%d,%d" % (x, y), "--window-size=%d,%d" % (w, h),
                     "--force-device-scale-factor=%s" % TILE_SCALE]
        else:  # keep the window out of the way: off-screen, then minimized
            args += ["--window-position=-3000,-3000", "--window-size=1366,900"]
        self.page = Chrome(args, headless=headless)
        DRIVERS.update(self.page.pids)
        self._watch_network()
        if not headless and not self.slot:
            self._minimize()

    def _watch_network(self):
        """Count the bytes Chrome downloads (compressed, as they come over the network), by resource type, from the
        DevTools Network events browser-use collects. Iframes from other sites run in their own process and aren't
        counted, and on a very busy page the oldest events can drop out of browser-use's buffer before they're read."""
        self._types = {}
        self.doc_status = None
        try:
            if self.block:
                self.page.cdp("Network.setBlockedURLs", urls=BLOCK_URLS)
            self.page.events()  # drop what the blank start page sent
        except Exception as e:
            log("  can't count Chrome's downloads (%s)" % str(e)[:80])

    def _count_network(self):
        """Add up the Network events since the last call."""
        try:
            events = self.page.events()
        except Exception:
            return
        for e in events:
            p, m = e.get("params") or {}, e.get("method")
            if m == "Network.responseReceived":
                host = re.sub(r"^https?://([^/:]+).*", r"\1", (p.get("response") or {}).get("url") or "")
                self._types[p.get("requestId")] = (p.get("type") or "Other", host)
                if p.get("type") == "Document" and self.doc_status is None:  # the page itself, not an iframe
                    self.doc_status = (p.get("response") or {}).get("status")
            elif m == "Network.loadingFinished":
                n = int(p.get("encodedDataLength") or 0)
                self.net["bytes"] += n
                self.net["requests"] += 1
                kind, host = self._types.pop(p.get("requestId"), ("Other", ""))
                self.net["types"][kind] += n
                self.net["hosts"]["%s %s" % (kind, host)] += n

    def _minimize(self):
        """Minimize the Chrome window to the Dock so it never covers the screen."""
        try:
            wid = self.page.cdp("Browser.getWindowForTarget")["windowId"]
            self.page.cdp("Browser.setWindowBounds", windowId=wid, bounds={"windowState": "minimized"})
        except Exception as e:
            log("  could not minimize Chrome window (%s)" % str(e)[:80])

    def get(self, url, ready=None, settle_ms=3500, what="search"):
        """The page's HTML. ready = a JS function that's true once the page holds what its parser reads: the page
        is then read right away (or after 20 s), instead of after a fixed wait and the whole page loading.
        Records how long each stage took and what it downloaded (what = "search" or "verify")."""
        if given_up(url):
            return None
        t0 = t = time.time()
        LIVE.now(url, self.label, what)
        b0, r0, types0 = self.net["bytes"], self.net["requests"], Counter(self.net["types"])
        secs = dict.fromkeys(("nav", "ready", "read", "delay", "wait"), 0.0)
        html, blocked, errors, ready_hit, stage = None, [], 0, None, "nav"

        def lap(name):  # the time since the last lap went to this stage
            nonlocal t
            now = time.time()
            secs[name] += now - t
            t = now

        for attempt in range(3):
            try:
                self.doc_status, stage = None, "nav"
                self.page.goto(url, timeout=60)
                self._count_network()
                lap("nav")
                stage = "ready"
                if ready:
                    ready_hit = self._wait_for(ready, 20)
                else:
                    settle = time.time() + settle_ms / 1000
                    while time.time() < settle:
                        self._count_network()  # browser-use keeps only the latest events, so read them as they come
                        time.sleep(0.5)
                    self.page.wait_load(20)  # bot checks sometimes reload the page once
                lap("ready")
                stage = "read"
                title = self.page.title().lower()
                # JavaScript bot checks (Azure WAF on Properstar, Cloudflare) usually pass on their own
                # within a few seconds and then load the real page
                for _ in range(8):
                    if not any(b in title for b in self.BLOCK_TITLES):
                        break
                    time.sleep(2.5)
                    title = self.page.title().lower()
                if any(b in title for b in self.BLOCK_TITLES):
                    wait = 20 * (attempt + 1)
                    log("  blocked (%r), waiting %ds then retrying" % (title[:40], wait))
                    blocked.append(title[:40])
                    note_block(source_of(url), "wall", url, title, "chrome")
                    if given_up(url):  # that was the site's last chance this run: don't wait for a retry
                        break
                    time.sleep(wait)
                    lap("wait")
                    continue
                html = self.page.html()
                self._show_label()
                lap("read")
                if what == "verify":
                    page_ok(source_of(url))
                time.sleep(self.delay + random.random() * self.delay)
                lap("delay")
                break
            except Exception as e:
                lap(stage)
                errors += 1
                msg = str(e)
                log("  fetch error %s (attempt %d)" % (msg[:120], attempt + 1))
                if not self._alive():
                    log("  Chrome was closed - reopening it (minimized)")
                    self._quit()
                    try:
                        self._launch()
                    except Exception as e2:
                        log("  relaunch failed: %s" % str(e2)[:120])
                time.sleep(5)
                lap("wait")
        # bytes still arriving after the page was read are counted with the next page
        self._count_network()
        self.pages += 1
        self.busy += time.time() - t0
        METRICS.add("fetch", via="chrome", source=source_of(url), what=what, url=url, ok=html is not None,
                    attempts=attempt + 1, blocked=blocked, errors=errors, status=self.doc_status, ready_hit=ready_hit,
                    secs=round(time.time() - t0, 2), html_kb=len(html) // 1024 if html else 0,
                    bytes=self.net["bytes"] - b0, requests=self.net["requests"] - r0,
                    types=dict(self.net["types"] - types0), **{k + "_s": round(v, 2) for k, v in secs.items()})
        return html

    def _wait_for(self, ready, seconds):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if self.page.call(ready):
                    return True
            except Exception:
                pass  # the page is navigating, e.g. a bot check reloading it
            self._count_network()  # browser-use keeps only the latest events, so read them as they come
            time.sleep(0.25)
        return False

    def _show_label(self):
        """Banner + window title showing what this window is working on."""
        if not (self.slot and self.label):
            return
        try:
            self.page.call("""(t) => {
                let d = document.getElementById('__lf');
                if (!d) { d = document.createElement('div'); d.id = '__lf';
                  d.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:2147483647;' +
                    'background:#14161b;color:#7fffd4;font:bold 30px Menlo,monospace;padding:8px 14px;opacity:.92';
                  document.documentElement.appendChild(d); }
                d.textContent = t; document.title = t; }""", "%s | %s" % (threading.current_thread().name, self.label))
        except Exception:
            pass

    def _alive(self):
        """Chrome and its browser-use daemon still answer."""
        try:
            self.page.cdp("Browser.getVersion", 10)
            return True
        except Exception:
            return False

    def _quit(self):
        """Stop this window's Chrome and daemon (killed if they don't stop within 15 s)."""
        page = self.page
        if page is None:
            return
        try:
            page.close(timeout=15)
        except Exception as e:
            log("  Chrome didn't close cleanly (%s); stopped it" % str(e)[:80])
            for pid in page.pids:
                kill_tree(pid)
        finally:
            DRIVERS.difference_update(page.pids)

    def close(self):
        """Close Chrome and the browser-use daemon that drives it."""
        self._count_network()
        METRICS.add("window", launch_s=round(self.launch_s, 2), open_s=round(time.time() - self.opened, 2),
                    busy_s=round(self.busy, 2), pages=self.pages, bytes=self.net["bytes"],
                    requests=self.net["requests"], types=dict(self.net["types"]), hosts=dict(self.net["hosts"]))
        self._quit()


class Plain:
    def __init__(self, delay=1.5):
        self.delay = delay
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})

    def get(self, url, what="search"):
        if given_up(url):
            return None
        t0, html, statuses, nbytes = time.time(), None, [], 0
        LIVE.now(url, "", what)
        secs = dict.fromkeys(("nav", "delay", "wait"), 0.0)
        for attempt in range(3):
            t = time.time()
            try:
                r = self.s.get(url, timeout=30)
                secs["nav"] += time.time() - t
                statuses.append(r.status_code)
                nbytes += int(r.headers.get("Content-Length") or len(r.content))  # compressed size when the site sends it
                if r.status_code == 200:
                    t = time.time()
                    time.sleep(self.delay + random.random() * self.delay)
                    secs["delay"] += time.time() - t
                    html = r.text
                    if what == "verify":
                        page_ok(source_of(url))
                    break
                log("  HTTP %d (attempt %d)" % (r.status_code, attempt + 1))
                if r.status_code in (401, 403, 429, 503):  # refused, rate-limited or a bot wall
                    note_block(source_of(url), "http %d" % r.status_code, url, page_title(r.text), "http")
                if r.status_code == 404 or given_up(url):
                    break
            except Exception as e:
                secs["nav"] += time.time() - t
                log("  fetch error %s" % str(e)[:120])
            t = time.time()
            time.sleep(10 * (attempt + 1))
            secs["wait"] += time.time() - t
        METRICS.add("fetch", via="http", source=source_of(url), what=what, url=url, ok=html is not None,
                    attempts=attempt + 1, statuses=statuses, secs=round(time.time() - t0, 2), bytes=nbytes,
                    **{k + "_s": round(v, 2) for k, v in secs.items()})
        return html


def via_of(fetch):
    return "chrome" if isinstance(fetch, Browser) else "http"
