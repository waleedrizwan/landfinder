"""The listings and search progress saved in data/."""
import hashlib, json, os, threading
from datetime import datetime, timedelta

from .. import paths
from ..monitor import METRICS, page_ok, source_of
from ..text import safe_url
from .check import finalize
from .flags import PLACEHOLDER_SIZES, PLACEHOLDER_UNDER_USD, believable_flags

VERIFIED_FIELDS = ("description", "acres", "verified_at", "verified_key")  # what verification sets, carried by Store.all()


def card_key(rec):
    """What a listing's search card says, as a short hash: verification is redone when any of it changes."""
    return hashlib.sha1(json.dumps([rec.get(k) for k in ("price", "currency", "title", "description", "acres")],
                                   default=str).encode()).hexdigest()[:16]


class Store:
    """Append-only JSONL of listings + set of finished page URLs, so runs resume.
    A listing seen again on a later run is appended again; the newest line per URL wins, which keeps
    prices current and lets the site drop listings that haven't been seen lately.

    It also keeps a tally per search (one country, state or province on one site) in searches.jsonl: what each
    page added, the site's own result count and why the search stopped. A search stops once it has enough
    believable listings, so a resumed run needs the tally, and the coverage report is built from it."""

    def __init__(self):
        os.makedirs(paths.DATA, exist_ok=True)
        self.path = os.path.join(paths.DATA, "listings.jsonl")
        self.prog_path = os.path.join(paths.DATA, "pages_done.txt")
        self.search_path = os.path.join(paths.DATA, "searches.jsonl")
        self.urls = set()
        if os.path.exists(self.path):
            for line in open(self.path):
                try:
                    self.urls.add(json.loads(line)["url"])
                except Exception:
                    pass
        self.done = set(open(self.prog_path).read().split()) if os.path.exists(self.prog_path) else set()
        self.searches = {}
        if os.path.exists(self.search_path):
            for line in open(self.search_path):
                try:
                    self._tally(json.loads(line))
                except Exception:
                    pass
        self.rates = None  # set by main() before crawling, to judge which listings are believable
        self.lock = threading.Lock()

    def reset(self):
        """--fresh: forget finished pages and search tallies (the listings stay)."""
        self.done, self.searches = set(), {}
        open(self.prog_path, "w").close()
        open(self.search_path, "w").close()

    def _tally(self, e):
        """Apply one searches.jsonl entry (a page's counts, or why the search stopped) to its search's tally."""
        s = self.searches.setdefault(e["search"], {"pages": 0, "listings": 0, "big": 0, "cheap": {},
                                                   "total": None, "reached": None, "stop": None, "cursor": None})
        if "cursor" in e:  # where a price-band search (LandWatch, Zillow) is, so a stopped run resumes there
            s["cursor"] = e["cursor"]
            if e.get("total") is not None:
                s["total"] = e["total"]
            return
        if "stop" in e:
            s["stop"] = e["stop"]
            return
        s["pages"] += 1
        s["listings"] += e["n"]
        s["big"] += e["big"]
        for price, acres, ok in e["cheap"]:
            g = s["cheap"].setdefault(price, [set(), 0])
            g[0].add(acres)
            g[1] += ok
        if e.get("total") is not None:
            s["total"] = e["total"]
        if e.get("mid") is not None:
            s["reached"] = e["mid"]
        s["stop"] = None  # still going

    def believable(self, sid):
        """Listings of a search the site would show: no flags but a missing area, and not one of the
        placeholder prices that the same rule as build_outputs catches within the search."""
        s = self.searches.get(sid)
        if not s:
            return 0
        return s["big"] + sum(ok for sizes, ok in s["cheap"].values() if len(sizes) < PLACEHOLDER_SIZES)

    def page(self, sid, url, recs, total=None):
        """Save one search page: its listings, what it adds to the search's tally, and the page as done.
        total = how many results the site says the search has. Returns how many listings are new."""
        for r in recs:
            r["search"] = sid
        new = self.add(recs)
        METRICS.add("parsed", source=sid.split()[0], search=sid, n=len(recs), new=new)
        page_ok(source_of(url))
        big, cheap, usd = 0, [], []
        for r in recs:
            f = finalize(dict(r), self.rates)
            ok = f["price_usd"] is not None and believable_flags(f["flags"])
            if f["price_usd"] is not None:
                usd.append(f["price_usd"])
            if f.get("price") and (f["price_usd"] or 0) < PLACEHOLDER_UNDER_USD:
                cheap.append([round(f["price"], 2), f.get("acres"), int(ok)])
            else:
                big += ok
        # results come cheapest first, so the middle price of the latest page is how far up the market the search got
        e = {"search": sid, "url": url, "n": len(recs), "big": big, "cheap": cheap, "total": total,
             "mid": round(sorted(usd)[len(usd) // 2], 2) if usd else None}
        with self.lock:
            self._tally(e)
            with open(self.search_path, "a") as f:
                f.write(json.dumps(e) + "\n")
        self.mark(url)
        return new

    def stop(self, sid, why):
        """Record why a search stopped: enough listings, end of results, price reached, page cap or fetch failed."""
        e = {"search": sid, "stop": why}
        with self.lock:
            self._tally(e)
            with open(self.search_path, "a") as f:
                f.write(json.dumps(e) + "\n")

    def note(self, sid, cursor, total=None):
        """Record where a price-band search is (and the site's result count for the whole search, once known)."""
        e = {"search": sid, "cursor": cursor}
        if total is not None:
            e["total"] = total
        with self.lock:
            self._tally(e)
            with open(self.search_path, "a") as f:
                f.write(json.dumps(e) + "\n")

    def add(self, recs, seen=True):
        """Append listings. seen=False keeps their scraped_at: a listing re-read for verification wasn't seen in a
        search, and stamping it now would move the site's 3-day window past everything scraped before it."""
        new = 0
        with self.lock, open(self.path, "a") as f:
            for r in recs:
                if not safe_url(r.get("url")):
                    continue
                if r["url"] not in self.urls:
                    self.urls.add(r["url"])
                    new += 1
                if seen or not r.get("scraped_at"):
                    r["scraped_at"] = datetime.now().isoformat(timespec="seconds")
                f.write(json.dumps(r) + "\n")
        return new

    def mark(self, page_url):
        with self.lock, open(self.prog_path, "a") as f:
            self.done.add(page_url)
            f.write(page_url + "\n")

    def all(self):
        """Latest record per URL, with first_seen = when it was first scraped. A listing whose search card hasn't
        changed since it was last verified keeps what verify_cheapest() found (VERIFIED_FIELDS), and card_description
        holds the card's own description."""
        latest, first, verified = {}, {}, {}
        if os.path.exists(self.path):
            for line in open(self.path):
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                u = r.get("url")
                if not u:
                    continue
                first.setdefault(u, r.get("scraped_at"))
                latest[u] = r
                if r.get("verified_key"):
                    verified[u] = r
        for u, r in latest.items():
            v = verified.get(u)
            if v is not None and v is not r and card_key(r) == v["verified_key"]:
                r = latest[u] = dict(r, card_description=r.get("description"),
                                     **{k: v[k] for k in VERIFIED_FIELDS if k in v})
            r["first_seen"] = first[u]
        return list(latest.values())


def site_cutoff(recs, fresh_days=3):
    """The site shows listings seen within a few days of the newest scrape."""
    stamps = [r.get("scraped_at") for r in recs if r.get("scraped_at")]
    return (datetime.fromisoformat(max(stamps)) - timedelta(days=fresh_days)).isoformat() if stamps else None
