"""Zillow: lots and land in every US state (plain HTTP; results are JSON in __NEXT_DATA__)."""
import json, re
from datetime import datetime, timedelta

import requests

from ..monitor import STOP, log
from ..scrape.search import crawl_sliced, html_loader, search_id, try_search
from ..text import acres_from_text
from .landwatch import US_STATES

# Zillow's search URLs use the state's postal code
US_STATE_ABBR = dict(zip(US_STATES, """
AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR
PA RI SC SD TN TX UT VT VA WA WV WI WY""".split()))

ZILLOW_MIN_USD = 1000  # $1 and $100 placeholders sit below this
ZILLOW_PER_PAGE, ZILLOW_PAGES = 41, 20  # Zillow answers HTTP 400 past page 24 of a search (about 1,000 results)


def zillow_url(state, p, kind="land", floor=ZILLOW_MIN_USD, ceil=None, sort="pricea"):
    """sort: "pricea" cheapest first, "days" newest first."""
    fs = {k: {"value": False} for k in ("sf", "tow", "mf", "con", "apa", "manu", "apco")}  # land only
    fs.update({"sort": {"value": sort}, "price": dict({"min": floor}, **({"max": ceil} if ceil else {}))})
    sq = {"pagination": {"currentPage": p} if p > 1 else {}, "isMapVisible": False, "isListVisible": True,
          "filterState": fs}
    return "https://www.zillow.com/%s/land/%s?searchQueryState=%s" % (
        US_STATE_ABBR[state].lower(), "%d_p/" % p if p > 1 else "",
        requests.utils.quote(json.dumps(sq, separators=(",", ":")), safe=""))


def parse_zillow(html, state, kind="land"):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return None
    try:
        res = json.loads(m.group(1))["props"]["pageProps"]["searchPageState"]["cat1"]["searchResults"]["listResults"]
    except Exception:
        return None
    if not isinstance(res, list):  # null: not a results page, so it's left for a rerun
        return None
    out = []
    for L in res:
        info = (L.get("hdpData") or {}).get("homeInfo") or {}
        if info.get("homeType", "LOT") != "LOT" or not L.get("unformattedPrice") or not L.get("detailUrl"):
            continue
        ll = L.get("latLong") or {}
        url = L["detailUrl"]
        on_zillow = L.get("timeOnZillow") or info.get("timeOnZillow")  # milliseconds since it was listed
        out.append({
            "source": "zillow",
            "country": "US",
            "region": ", ".join(x for x in (L.get("addressCity"), L.get("addressState")) if x) or state.replace("-", " ").title(),
            "title": L.get("address") or "",
            "description": " | ".join(x for x in (L.get("statusText"), L.get("flexFieldText"), L.get("lotAreaString")) if x),
            "price": float(L["unformattedPrice"]),
            "currency": "USD",
            "acres": acres_from_text(L.get("lotAreaString")),
            "lat": ll.get("latitude"), "lon": ll.get("longitude"),
            "url": url if url.startswith("http") else "https://www.zillow.com" + url,
            "listed_at": (datetime.now() - timedelta(milliseconds=on_zillow)).isoformat(timespec="minutes")
            if isinstance(on_zillow, (int, float)) else None,
        })
    return out


def zillow_page(html, state, kind="land"):
    """(listings, how many results Zillow says the search has)."""
    m = re.search(r'"totalResultCount":(\d+)', html)
    return parse_zillow(html, state, kind), (int(m.group(1)) if m else None)


def crawl_zillow_one(fetch, store, st, a):
    return crawl_sliced(store, search_id("zillow", st, "land"), a, "land",
                        lambda band, p: zillow_url(st, p, floor=band[0], ceil=band[1]),
                        html_loader(fetch, "zillow", st, "land", zillow_page), ZILLOW_PER_PAGE,
                        max_pages=ZILLOW_PAGES, floor=ZILLOW_MIN_USD)


def crawl_zillow(fetch, store, states, a):
    for i, st in enumerate(states, 1):
        if STOP.is_set():
            break
        n = try_search(store, search_id("zillow", st, "land"), lambda: crawl_zillow_one(fetch, store, st, a))
        log("zillow     [%d/%d] %-28s +%d listings" % (i, len(states), st, n))
