"""--delta-trial measures whether a daily newest-first pass could stand in for the full scrape on most days.

Before the full scrape, each LandWatch, Properstar and Zillow land search is read newest first, only as far as listings
that were already up at the last run, and logs/delta-<run>.jsonl records what each one took. After the scrape, the new
listings the full pass found are checked against the ones the newest-first pass found, and logs/delta-trial.jsonl gets
a line per site. The full scrape itself runs as usual; the newest-first listings are saved too, but not counted towards
any search's tally.
"""
import json, os, re, threading
from collections import Counter
from datetime import datetime

from .. import paths
from ..monitor import METRICS, STOP, given_up, log, source_of
from ..sources.landwatch import LANDWATCH_READY, parse_landwatch
from ..sources.properstar import PROPERSTAR_READY, parse_properstar
from ..sources.zillow import ZILLOW_MIN_USD, crawl_zillow, zillow_page, zillow_url
from .pool import BROWSER_CRAWLERS
from .search import MIN_PRICE, REACH_DEFAULT, html_loader, search_id, try_search

DELTA_PAGES = 8  # most newest-first pages a search reads; a search that reaches it had more new listings than that
TRIAL = None  # the DeltaTrial of a --delta-trial run


def listing_number(url):
    """LandWatch's and Properstar's listing numbers, which grow with each new listing: /pid/428813623, /listing/121903523."""
    m = re.search(r"/(?:pid|listing)/(\d+)(?:$|[/?#])", url or "")
    return int(m.group(1)) if m else None


class DeltaTrial:
    def __init__(self, store, a):
        self.store, self.reach = store, getattr(a, "reach", REACH_DEFAULT)
        self.run = os.path.basename(METRICS.path)[len("metrics-"):-len(".jsonl")]
        self.start = datetime.now().isoformat(timespec="seconds")
        self.path = os.path.join(paths.LOGS, "delta-%s.jsonl" % self.run)
        self.lock, self.rows = threading.Lock(), []
        # new = a listing number above the highest one stored (LandWatch, Properstar), or a Zillow listing put up
        # after its state's last scrape
        self.top, self.last = {}, {}
        for u in store.urls:
            n = listing_number(u)
            if n:
                self.top[source_of(u)] = max(self.top.get(source_of(u), 0), n)
        for r in store.all():
            if r.get("source") == "zillow" and r.get("search"):
                self.last[r["search"]] = max(self.last.get(r["search"], ""), r.get("scraped_at") or "")

    def is_new(self, rec):
        src = rec.get("source")
        if src == "zillow":
            last = self.last.get(rec.get("search") or "")
            return bool(last and rec.get("listed_at") and rec["listed_at"] > last[:16])
        n, top = listing_number(rec.get("url")), self.top.get(src)
        return bool(n and top and n > top)

    def search(self, src, key, url_for, load):
        """One search newest first, page by page, until a page holds nothing new or DELTA_PAGES is reached."""
        sid, pages, seen, new, capped = search_id(src, key, "land"), 0, 0, 0, False
        for p in range(1, DELTA_PAGES + 1):
            if STOP.is_set() or given_up(src):
                break
            res = load(url_for(p), (0, self.reach - 1), p)
            if res is None:
                break
            recs, _, raw = res
            pages += 1
            for r in recs:
                r["search"], r["delta"] = sid, self.run
            fresh = sum(self.is_new(r) for r in recs)
            seen, new = seen + len(recs), new + fresh
            self.store.add(recs)
            capped = bool(fresh) and p == DELTA_PAGES
            if not fresh or not raw:
                break
        row = {"source": src, "search": sid, "pages": pages, "seen": seen, "new": new, "capped": capped}
        with self.lock:
            self.rows.append(row)
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "a") as f:
                f.write(json.dumps(row) + "\n")
        return new

    def report(self):
        """Per site: what the newest-first pass took, and how many of the new listings the full pass found it had too."""
        found, full = {}, {}  # source -> URLs
        with open(self.store.path) as f:
            for line in f:
                r = json.loads(line)
                if (r.get("scraped_at") or "") < self.start or not r.get("search"):
                    continue
                if r.get("delta") == self.run:
                    found.setdefault(r["source"], set()).add(r["url"])
                elif "delta" not in r and self.is_new(r):
                    full.setdefault(r["source"], set()).add(r["url"])
        pages_all = Counter(e["source"] for e in METRICS.events if e["kind"] == "fetch" and e.get("what") == "search")
        out = []
        for src in sorted({row["source"] for row in self.rows}):
            rows = [row for row in self.rows if row["source"] == src]
            per = sorted(row["pages"] for row in rows)
            got, new = found.get(src, set()), full.get(src, set())
            e = {"run": self.run, "source": src, "searches": len(rows), "pages": sum(per), "pages_median": per[len(per) // 2],
                 "pages_max": per[-1], "capped": sum(row["capped"] for row in rows), "new_newest_first": sum(row["new"] for row in rows),
                 "full_pages": pages_all[src] - sum(per), "new_full_pass": len(new), "both": len(new & got),
                 "recall": round(len(new & got) / len(new), 3) if new else None}
            out.append(e)
            log("delta trial, %s: %d searches newest first took %d pages (median %d, most %d, %d hit the cap) and found %d new "
                "listings; the full pass took %d pages and found %d new, %s of them also found newest first" % (
                    src, e["searches"], e["pages"], e["pages_median"], e["pages_max"], e["capped"], e["new_newest_first"],
                    e["full_pages"], e["new_full_pass"], "%d (%.0f%%)" % (e["both"], 100 * e["recall"]) if new else "none"))
        with open(os.path.join(paths.LOGS, "delta-trial.jsonl"), "a") as f:
            for e in out:
                f.write(json.dumps(e) + "\n")


def delta_landwatch(br, store, st, a):
    url = lambda p: "https://www.landwatch.com/%s-land-for-sale/price-0-%d/sort-newest%s" % (
        st, TRIAL.reach - 1, "/page-%d" % p if p > 1 else "")
    return TRIAL.search("landwatch", st, url, html_loader(br, "landwatch", st, "land", parse_landwatch, LANDWATCH_READY))


def delta_properstar(br, store, slug, a):
    url = lambda p: "https://www.properstar.com/%s/buy/land-plot/most-recent?price.min=%d&price.max=%d%s" % (
        slug, MIN_PRICE, TRIAL.reach - 1, "&p=%d" % p if p > 1 else "")
    return TRIAL.search("properstar", slug, url, html_loader(br, "properstar", slug, "land", parse_properstar, PROPERSTAR_READY))


def crawl_zillow_trial(fetch, store, states, a):
    """--delta-trial: every state newest first, then the usual Zillow scrape."""
    for st in states:
        if STOP.is_set():
            return
        try_search(store, search_id("zillow", st, "land"), lambda: TRIAL.search(
            "zillow", st, lambda p: zillow_url(st, p, floor=ZILLOW_MIN_USD, ceil=TRIAL.reach - 1, sort="days"),
            html_loader(fetch, "zillow", st, "land", zillow_page)))
    crawl_zillow(fetch, store, states, a)


BROWSER_CRAWLERS.update({
    "delta-landwatch": lambda br, store, key, a, kind: delta_landwatch(br, store, key, a),
    "delta-properstar": lambda br, store, key, a, kind: delta_properstar(br, store, key, a),
})
