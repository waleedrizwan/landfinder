"""Kijiji: land and houses in every Canadian province (plain HTTP; results are JSON in __NEXT_DATA__)."""
import json, re
from html import unescape

from bs4 import BeautifulSoup

from ..monitor import STOP, log
from ..scrape.search import crawl_sliced, html_loader, search_id, try_search
from ..text import acres_from_text, num

KIJIJI_PROVINCES = {
    "alberta": "l9003", "british-columbia": "l9007", "manitoba": "l9006", "new-brunswick": "l9005",
    "newfoundland": "l9008", "nova-scotia": "l9002", "ontario": "l9004", "prince-edward-island": "l9011",
    "quebec": "l9001", "saskatchewan": "l9009", "territories": "l9010",
}


def kijiji_acres(v):
    """Land area of one Kijiji ad: its "Size (acres)" field, else what the title or description says.
    Search pages keep the field in canonicalValues, an ad's own page in values."""
    acres = None
    for at in ((v.get("attributes") or {}).get("all") or []):
        vals = at.get("canonicalValues") or at.get("values")
        if at.get("canonicalName") == "areainacres" and vals:
            acres = num(vals[0])
    return acres or acres_from_text(v.get("title")) or acres_from_text(v.get("description"))


def parse_kijiji(html, prov, kind="land"):
    """Listings on a Kijiji search page, and the province's result count."""
    soup = BeautifulSoup(html, "lxml")
    nd = soup.find("script", id="__NEXT_DATA__")
    if not nd:
        return None, None  # not a search page (a block page served with 200): the caller retries later
    try:
        apollo = json.loads(nd.string)["props"]["pageProps"]["__APOLLO_STATE__"]
    except Exception:
        return None, None
    total = next((v["pagination"].get("totalCount") for k, v in (apollo.get("ROOT_QUERY") or {}).items()
                  if k.startswith("searchResultsPageByUrl") and isinstance((v or {}).get("pagination"), dict)), None)
    out = []
    for k, v in apollo.items():
        if not (isinstance(v, dict) and "price" in v and "title" in v and v.get("url")):
            continue
        pr = v.get("price") or {}
        amt = pr.get("amount")
        if pr.get("type") != "FIXED" or not amt:
            continue
        acres = kijiji_acres(v)
        loc = v.get("location") or {}
        coords = loc.get("coordinates") or {}
        out.append({
            "source": "kijiji",
            "country": "CA",
            "region": loc.get("address") or prov.replace("-", " ").title(),
            "title": v.get("title"),
            "description": v.get("description"),
            "price": amt / 100.0,
            "currency": "CAD",
            "acres": acres,
            "lat": coords.get("latitude"), "lon": coords.get("longitude"),
            "url": v["url"],
            "kind": kind,
        })
    return out, total


def kijiji_url(prov, loc, p, kind="land", band=None):
    cat = "b-land-for-sale/%s/%sc641" if kind == "land" else "b-house-for-sale/%s/%sc35"
    url = "https://www.kijiji.ca/" + cat % (prov, "" if p == 1 else "page-%d/" % p) + "%s?sort=priceAsc" % loc
    return url + ("&price=%d__%d" % band if band else "")


def crawl_kijiji(fetch, store, provinces, a, kinds=("land",)):
    jobs = [(k, prov, loc) for k in kinds for prov, loc in provinces.items()]
    for pi, (kind, prov, loc) in enumerate(jobs, 1):
        sid = search_id("kijiji", prov, kind)
        total_new = try_search(store, sid, lambda: crawl_sliced(
            store, sid, a, kind, lambda band, p: kijiji_url(prov, loc, p, kind, band),
            html_loader(fetch, "kijiji", prov, kind, parse_kijiji), 40, currency="CAD"))
        if STOP.is_set():
            return
        log("kijiji     [%d/%d] %-28s +%d listings" % (pi, len(jobs), sid.split(" ", 1)[1], total_new))


def kijiji_full_ad(html, url):
    """The ad from its own Kijiji page, with the whole description as plain text. None if the ad is gone
    (Kijiji then shows a search page instead, with ?adRemoved=<id>)."""
    ad_id = url.rstrip("/").rsplit("/", 1)[-1]
    nd = BeautifulSoup(html, "lxml").find("script", id="__NEXT_DATA__")
    try:
        apollo = json.loads(nd.string)["props"]["pageProps"]["__APOLLO_STATE__"]
    except Exception:
        return None
    for v in apollo.values():
        if isinstance(v, dict) and str(v.get("id")) == ad_id and v.get("description"):
            text = unescape(re.sub(r"<[^>]+>", " ", v["description"]))  # REALTOR.ca ads end in links and a logo
            return dict(v, description=re.sub(r"\s+", " ", text).strip())
    return None
