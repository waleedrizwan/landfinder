"""Immobiliare.it: land across Italy (real Chrome; results are JSON in __NEXT_DATA__)."""
import json, re

from ..scrape.search import crawl_sliced, html_loader, search_id
from ..text import ACRE_M2, num


def strip_tags(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def eu_number(s):
    """'10.000' or '1.335,5' (European thousands dots / decimal comma) -> float."""
    s = (s or "").strip()
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", s) or "," in s:
        s = s.replace(".", "").replace(",", ".")
    return num(s)


def immobiliare_url(key, p, kind="land", band=None):
    # under €1,000 is almost all "price on request" placeholders and €1 auction lots
    return "https://www.immobiliare.it/vendita-terreni/%s/?criterio=prezzo&ordine=asc&prezzoMinimo=%d%s%s" % (
        key, band[0] if band else 1000, "&prezzoMassimo=%d" % band[1] if band else "", "&pag=%d" % p if p > 1 else "")


def parse_immobiliare(html, key, kind="land"):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(1))["props"]["pageProps"]["dehydratedState"]["queries"][0]["state"]["data"]
        res = data["results"]
    except Exception:
        return None
    out = []
    for r in res:
        e = r.get("realEstate") or {}
        price = (e.get("price") or {}).get("value")
        url = (r.get("seo") or {}).get("url")
        if not price or not url:
            continue
        p = (e.get("properties") or [{}])[0]
        loc = p.get("location") or {}
        sm = re.match(r"\s*([\d.,]+)\s*(m²|m2|ha)", p.get("surface") or "")
        m2 = eu_number(sm.group(1)) * (10000 if sm.group(2) == "ha" else 1) if sm else None
        desc = strip_tags(p.get("description") or p.get("caption") or "")[:1500]
        if e.get("contract") == "auction":
            desc = "Auction. " + desc
        out.append({
            "source": "immobiliare",
            "country": "IT",
            "region": ", ".join(x for x in (loc.get("city"), loc.get("region")) if x),
            "title": e.get("title") or "",
            "description": desc,
            "price": float(price),
            "currency": "EUR",
            "acres": (m2 / ACRE_M2) if m2 else None,
            "lat": loc.get("latitude"), "lon": loc.get("longitude"),
            "url": url,
        })
    return out


def crawl_immobiliare(br, store, key, a, kind="land"):
    return crawl_sliced(store, search_id("immobiliare", key, kind), a, kind, lambda band, p: immobiliare_url(key, p, kind, band),
                        html_loader(br, "immobiliare", key, kind, parse_immobiliare), 25, currency="EUR", floor=1000)
