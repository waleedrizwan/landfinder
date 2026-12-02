"""Mercado Libre: classifieds in Argentina and Mexico (plain HTTP)."""
import json, re, time

from ..monitor import STOP, log, note_block, page_title
from ..scrape.search import MIN_PRICE, band_label, crawl_sliced, search_id, try_search
from ..text import ACRE_M2, num

# The land-for-sale searches. Mercado Libre's other country sites make visitors sign in first.
MELI_SITES = {
    "argentina": ("https://inmuebles.mercadolibre.com.ar/terrenos-lotes/venta/", "AR", "ARS"),
    "mexico": ("https://inmuebles.mercadolibre.com.mx/terrenos/venta/", "MX", "MXN"),
}
MELI_HOUSE_URLS = {"argentina": "https://inmuebles.mercadolibre.com.ar/casas/venta/",
                   "mexico": "https://inmuebles.mercadolibre.com.mx/casas/venta/"}


def meli_number(n):
    """A Mercado Libre number in either convention: Argentina writes '6.179' (thousands) and '1,5', Mexico
    writes '1,000' and '1.5'. A separator followed by exactly 3 digits groups thousands; otherwise it's a decimal."""
    n = n.strip(".,")
    if "." in n and "," in n:  # '1.250,50' or '1,250.50': the last separator is the decimal one
        dec = "," if n.rfind(",") > n.rfind(".") else "."
        return num(n.replace("." if dec == "," else ",", "").replace(",", "."))
    sep = "." if "." in n else "," if "," in n else None
    if sep and (n.count(sep) > 1 or re.search(r"\%s\d{3}$" % sep, n)):
        return num(n.replace(sep, ""))
    return num(n.replace(",", "."))


def meli_acres(attrs):
    """'6.179 m² totales' or '10 ha totales' -> acres. Built area ('161 m² cubiertos') is skipped."""
    for n, unit, kind in re.findall(r"([\d.,]+)\s*(m²|ha\b)\s*(\w*)", attrs):  # \b: '3 habitaciones' isn't 3 ha
        if kind.lower().startswith(("cubiert", "constru", "útil", "util")):
            continue
        v = meli_number(n)
        if v:
            return v * 2.4710538 if unit == "ha" else v / ACRE_M2
    return None


def meli_living_m2(attrs):
    """'161 m² cubiertos' / '120 m² construidos' -> a home's floor space in m²."""
    for n, kind in re.findall(r"([\d.,]+)\s*m²\s*(\w*)", attrs):
        if kind.lower().startswith(("cubiert", "constru", "útil", "util")):
            return num(n.replace(".", "").replace(",", "."))
    return None


def parse_meli(html, cc, kind="land"):
    """Results embedded in a Mercado Libre search page -> (listings, page count, result count);
    (None, 0, None) if there are none."""
    i = html.find("_n.ctx.r=")
    if i < 0:
        return None, 0, None
    try:
        st = json.JSONDecoder().raw_decode(html, i + 9)[0]["appProps"]["pageProps"]["initialState"]
    except Exception:
        return None, 0, None
    out = []
    for res in st.get("results") or []:
        pc = res.get("polycard") or {}
        url = (pc.get("metadata") or {}).get("url")
        comp = {c.get("type"): c.get(c.get("type")) or {} for c in pc.get("components") or []}
        price = (comp.get("price") or {}).get("current_price") or {}
        if not url or not price.get("value"):
            continue
        title = (comp.get("title") or {}).get("text") or ""
        attrs = " | ".join((comp.get("attributes_list") or {}).get("texts") or [])
        out.append({
            "source": "mercadolibre",
            "country": cc,
            "region": (comp.get("location") or {}).get("text") or "",
            "title": title,
            "description": " | ".join(t for t in (title, attrs) if t),
            "price": price["value"],
            "currency": price.get("currency"),
            "acres": meli_acres(attrs),
            "living_m2": meli_living_m2(attrs) or None,
            "lat": None, "lon": None,
            "url": (url if url.startswith("http") else "https://" + url).split("#")[0],
            "kind": kind,
        })
    total = ((st.get("melidata_track") or {}).get("event_data") or {}).get("total")
    return out, int((st.get("pagination") or {}).get("page_count") or 0), total


def meli_url(base, p, band):
    """Cheapest first within band = (lowest, highest) price in local currency; page n starts at result 48*(n-1)+1."""
    return "%s%s_OrderId_PRICE_PriceRange_%d-%d_NoIndex_True" % (base, "_Desde_%d" % ((p - 1) * 48 + 1) if p > 1 else "",
                                                                band[0], band[1])


def crawl_meli(fetch, store, countries, a, rates, kinds=("land",)):
    jobs = [(k, c) for k in kinds for c in countries]
    for i, (kind, c) in enumerate(jobs, 1):
        base, cc, cur = MELI_SITES[c]
        if kind != "land":
            base = MELI_HOUSE_URLS[c]
        sid = search_id("mercadolibre", c, kind)

        def load(url, band, p):
            fetch.label = "%s %s  %s page %d  (mercadolibre)" % (c, kind, band_label(band), p)
            html = fetch.get(url)
            recs, page_count, total = parse_meli(html or "", cc, kind)
            if recs is None and not STOP.is_set():  # now and then one page comes back as its sign-in page
                time.sleep(15)
                html = fetch.get(url)
                recs, page_count, total = parse_meli(html or "", cc, kind)
            if recs is None:
                log("  mercadolibre %s: no results on the page (blocked, sign-in page or new layout)" % c)
                if html:
                    note_block("mercadolibre", "no data", url, page_title(html), "http")
                return None
            if p >= page_count:
                total = (p - 1) * 48 + len(recs)  # the last page
            return recs, total, len(recs)
        total_new = try_search(store, sid, lambda: crawl_sliced(
            store, sid, a, kind, lambda band, p: meli_url(base, p, band), load, 48,
            currency=cur, floor=int(MIN_PRICE * rates.get(cur, 1))))
        if STOP.is_set():
            return
        log("mercadolibre [%d/%d] %-26s +%d listings" % (i, len(jobs), sid.split(" ", 1)[1], total_new))
