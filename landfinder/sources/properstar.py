"""Properstar: land plots, houses and castles in about 150 countries (real Chrome; the site has a bot check)."""
import json, re
from html import unescape

from ..listings.kinds import properstar_castle_title
from ..monitor import log, note_block, page_title
from ..scrape.search import MIN_PRICE, crawl_sliced, html_loader, search_id, search_pages
from ..text import ACRE_M2

# Properstar URL slugs. Unknown/empty countries are skipped automatically.
PROPERSTAR_COUNTRIES = """
albania algeria andorra angola argentina armenia aruba australia austria azerbaijan bahamas bahrain
bangladesh barbados belarus belgium belize benin bolivia bosnia-and-herzegovina botswana brazil bulgaria
burkina-faso cambodia cameroon canada cape-verde chile china colombia costa-rica croatia cuba curacao
cyprus czech-republic denmark dominica dominican-republic ecuador egypt el-salvador estonia ethiopia fiji
finland france gabon georgia germany ghana greece grenada guatemala guyana haiti honduras hungary iceland
india indonesia ireland israel italy ivory-coast jamaica japan jordan kazakhstan kenya kosovo kyrgyzstan
laos latvia lebanon lithuania luxembourg madagascar malawi malaysia maldives mali malta mauritius mexico
moldova monaco mongolia montenegro morocco mozambique namibia nepal netherlands new-zealand nicaragua
nigeria north-macedonia norway oman pakistan panama paraguay peru philippines poland portugal qatar
romania russia rwanda saint-lucia saint-kitts-and-nevis saint-vincent-and-the-grenadines senegal serbia
seychelles sierra-leone singapore slovakia slovenia south-africa south-korea spain sri-lanka suriname
sweden switzerland taiwan tanzania thailand togo trinidad-and-tobago tunisia turkey uganda ukraine
united-arab-emirates united-kingdom united-states uruguay uzbekistan venezuela vietnam zambia zimbabwe
""".split()

AREA_TO_M2 = {"SquareMeter": 1.0, "SquareFoot": 0.09290304, "Hectare": 10000.0,
              "Acre": ACRE_M2, "SquareKilometer": 1e6, "SquareYard": 0.83612736}

# a JS check that a page holds what its parser reads, so Browser.get can read it as soon as it's there
PROPERSTAR_READY = "() => [...document.scripts].some(s => s.textContent.includes('__INITIAL_STATE__'))"


def parse_properstar(html, slug, kind="land"):
    """Listings on a Properstar search page and its result count; (None, 0) if the page has no search data."""
    m = re.search(r"window\.__INITIAL_STATE__\s*=\s*(\{.*?\});?\s*</script>", html, re.S)
    if not m:
        return None, 0
    try:
        res = json.loads(m.group(1))["search"]["results"]
    except Exception:
        return None, 0
    out = []
    for L in res.get("listings") or []:
        price = L.get("price") or {}
        vals = price.get("values") or []
        if not price.get("show") or not vals:
            continue
        pv = next((v for v in vals if v.get("type") == "Original"), vals[0])
        area = L.get("area") or {}
        m2 = living = None
        for v in [area] + (area.get("values") or []):
            unit = ((v.get("unit") or {}).get("id"))
            if unit not in AREA_TO_M2:
                continue
            if v.get("land") and m2 is None:
                m2 = v["land"] * AREA_TO_M2[unit]
            if (v.get("living") or v.get("internal")) and living is None:  # a home's floor space
                living = (v.get("living") or v.get("internal")) * AREA_TO_M2[unit]
        loc = L.get("location") or {}
        title = L.get("automaticTitle") or ""
        en = [t["text"] for t in (L.get("title") or []) if t.get("language") == "en"]
        castle = ((L.get("subType") or {}).get("id")) == "Castle"
        name = (en[0] if en else "") or title
        if castle:
            name = properstar_castle_title(name, living)
        out.append({
            "source": "properstar",
            "country": loc.get("countryISO") or slug,
            "region": loc.get("city") or "",
            "title": name,
            "description": title,
            "price": pv.get("value"),
            "currency": pv.get("currencyId"),
            "acres": (m2 / ACRE_M2) if m2 else None,
            "living_m2": round(living, 1) if living else None,
            "lat": loc.get("latitude"),
            "lon": loc.get("longitude"),
            "url": "https://www.properstar.com/listing/%s" % L.get("id"),
            "kind": kind,
        })
    return out, int(res.get("total") or 0)


def properstar_url(slug, p, kind="land", band=None):
    """band = (lowest, highest) price; Properstar's price filter is in USD whatever currency a listing is in."""
    if kind == "castles":  # Properstar's castle subtype: /buy/castle on its own isn't a real search and lists everything
        url = "https://www.properstar.com/%s/buy/house/castle/price-low-to-high" % slug
        return url + ("?p=%d" % p if p > 1 else "")
    # price.min skips the "EUR 5" listings that are really per-m2 prices or placeholders
    url = "https://www.properstar.com/%s/buy/%s/price-low-to-high?price.min=%d" % (
        slug, "land-plot" if kind == "land" else "house", band[0] if band else MIN_PRICE)
    if band:
        url += "&price.max=%d" % band[1]
    return url + ("&p=%d" % p if p > 1 else "")


def crawl_properstar_one(br, store, slug, a, kind="land"):
    """kind: land, houses, or castles (the castle subtype of houses, so castles beyond the cheapest houses show up).
    Castles are few and dear, so they're read cheapest first as they come; land and houses go by price slice."""
    if kind != "castles":
        return crawl_sliced(store, search_id("properstar", slug, kind), a, kind,
                            lambda band, p: properstar_url(slug, p, kind, band),
                            html_loader(br, "properstar", slug, kind, parse_properstar, PROPERSTAR_READY), 20, floor=MIN_PRICE)
    sid, total_new = search_id("castles", slug, "land"), 0
    for p in search_pages(store, sid, a, kind="houses"):
        url = properstar_url(slug, p, kind)
        if url in store.done:
            continue
        br.label = "%s %s  page %d  (properstar)" % (slug, kind, p)
        html = br.get(url, ready=PROPERSTAR_READY)
        if not html:
            store.stop(sid, "fetch failed")
            break
        recs, total = parse_properstar(html, slug, "houses")
        if recs is None:  # a bot check or a new page layout, not the end of the results
            log("properstar %s page %d: no listing data on the page (blocked?), skipping the rest" % (slug, p))
            note_block("properstar", "no data", url, page_title(html))
            store.stop(sid, "fetch failed")
            break
        total_new += store.page(sid, url, recs, total)
        if not recs or p * 20 >= total:
            store.stop(sid, "end of results")
            break
    return total_new


def properstar_full_listing(html, url):
    """A Properstar listing from its own page: the agency's full description (every language it comes in, so the
    price checks can read it) and whether the listing has ended. None if the page has no listing data."""
    lid = url.rstrip("/").rsplit("/", 1)[-1]
    m = re.search(r"window\.__INITIAL_STATE__\s*=\s*(\{.*?\});?\s*</script>", html or "", re.S)
    try:
        L = json.loads(m.group(1))["entities"]["listing"][lid]
    except Exception:
        return None
    texts = []
    for key in ("title", "descriptionFull", "description"):
        for t in L.get(key) or []:
            s = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", (t or {}).get("text") or ""))).strip()
            if s and s not in texts:
                texts.append(s)
    return {"description": " | ".join(texts), "archived": bool(L.get("isArchived"))}
