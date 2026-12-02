"""OLX: classifieds in Poland, Ukraine, Romania, Portugal, Bulgaria, Kazakhstan and Uzbekistan (its JSON search API)."""
import json, re
from html import unescape

from ..monitor import STOP, log
from ..scrape.search import band_label, crawl_sliced, search_id, try_search
from ..text import ACRE_M2, num

# country -> (site, land-for-sale category id, ISO country, currency of the site's price filter, USD floor).
# Below the floor nearly every "price" is per m², per sotka (100 m²) or a placeholder. It's lower where real
# village plots sell for a few hundred dollars, higher where sellers often quote a price per unit.
OLX_SITES = {
    "poland": ("www.olx.pl", 24, "PL", "PLN", 1500), "ukraine": ("www.olx.ua", 1608, "UA", "UAH", 1000),
    "romania": ("www.olx.ro", 709, "RO", "EUR", 1000), "portugal": ("www.olx.pt", 410, "PT", "EUR", 500),
    "bulgaria": ("www.olx.bg", 529, "BG", "EUR", 500), "kazakhstan": ("www.olx.kz", 10, "KZ", "KZT", 500),
    "uzbekistan": ("www.olx.uz", 10, "UZ", "UZS", 1500),
}

# each site's houses-for-sale category
OLX_HOUSE_CATS = {"poland": 18, "ukraine": 1602, "romania": 911, "portugal": 4779, "bulgaria": 531, "kazakhstan": 2983,
                  "uzbekistan": 18}
OLX_LOT_KEYS = ("land_area", "ploshaduchastka", "yspace", "plot")  # a house ad's lot size; "m" there is the floor area


def olx_area_m2(params, keys=("m", "area_de_terreno_m2", "space", "land_area")):
    """Land area from OLX listing params: m², or sotkas (100 m²) on the ex-Soviet sites."""
    for k in keys:
        v = params.get(k) or {}
        n = num(v.get("key"))
        if n:
            return n * 100 if re.search(r"сот|sot", (v.get("label") or "").lower()) else n
    return None


def parse_olx(data, cc, kind="land"):
    out = []
    for o in data.get("data") or []:
        params = {p.get("key"): p.get("value") or {} for p in o.get("params") or []}
        pr = params.get("price") or {}
        if pr.get("type") not in ("price", "arranged") or not pr.get("value") or not o.get("url"):
            continue  # skips "free", "exchange" and price-on-request ads
        m2 = olx_area_m2(params) if kind == "land" else olx_area_m2(params, OLX_LOT_KEYS)
        living = None if kind == "land" else num((params.get("m") or {}).get("key"))  # a house ad's "m" is its floor space
        loc = o.get("location") or {}
        geo = o.get("map") or {}
        desc = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", o.get("description") or ""))).strip()
        out.append({
            "source": "olx",
            "country": cc,
            "region": ", ".join(n for n in ((loc.get(k) or {}).get("name") for k in ("city", "region")) if n),
            "title": o.get("title"),
            "description": desc[:1500],
            "price": pr["value"],
            "currency": "USD" if pr.get("currency") == "UYE" else pr.get("currency"),  # UYE: Uzbek "conventional units" = US dollars
            "acres": (m2 / ACRE_M2) if m2 else None,
            "living_m2": living or None,
            "lat": geo.get("lat"), "lon": geo.get("lon"),
            "url": o["url"],
            "kind": kind,
        })
    return out


def olx_url(site, cat, p, band):
    """band = (lowest, highest) price in the currency of the site's price filter."""
    return ("https://%s/api/v1/offers/?offset=%d&limit=40&category_id=%d&sort_by=filter_float_price:asc"
            "&filter_float_price:from=%d&filter_float_price:to=%d" % (site, (p - 1) * 40, cat, band[0], band[1]))


def crawl_olx(fetch, store, countries, a, rates, kinds=("land",)):
    jobs = [(k, c) for k in kinds for c in countries]
    for i, (kind, c) in enumerate(jobs, 1):
        site, cat, cc, cur, usd_floor = OLX_SITES[c]
        if kind != "land":  # under $1,000 a "house" is nearly always a rental, a share or a garden shed
            cat, usd_floor = OLX_HOUSE_CATS[c], max(usd_floor, 1000)
        sid = search_id("olx", c, kind)

        def load(url, band, p):
            fetch.label = "%s %s  %s page %d  (olx)" % (c, kind, band_label(band), p)
            try:
                data = json.loads(fetch.get(url) or "")
            except ValueError:
                return None
            recs = parse_olx(data, cc, kind)
            total = (data.get("metadata") or {}).get("visible_total_count")
            if not (data.get("links") or {}).get("next"):
                total = (p - 1) * 40 + len(recs)  # the last page
            return recs, total, len(recs)
        # the API stops at 1,000 results: 25 pages of 40
        total_new = try_search(store, sid, lambda: crawl_sliced(
            store, sid, a, kind, lambda band, p: olx_url(site, cat, p, band), load, 40,
            max_pages=25, currency=cur, floor=int(usd_floor * rates.get(cur, 1))))
        if STOP.is_set():
            return
        log("olx        [%d/%d] %-28s +%d listings" % (i, len(jobs), sid.split(" ", 1)[1], total_new))
