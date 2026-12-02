"""LandWatch: land and homes in all 50 US states (real Chrome)."""
import json, re

from bs4 import BeautifulSoup

from ..scrape.search import crawl_sliced, html_loader, search_id
from ..text import num

US_STATES = """
alabama alaska arizona arkansas california colorado connecticut delaware florida georgia hawaii idaho
illinois indiana iowa kansas kentucky louisiana maine maryland massachusetts michigan minnesota
mississippi missouri montana nebraska nevada new-hampshire new-jersey new-mexico new-york
north-carolina north-dakota ohio oklahoma oregon pennsylvania rhode-island south-carolina south-dakota
tennessee texas utah vermont virginia washington west-virginia wisconsin wyoming
""".split()

# JS checks that a page holds what its parser reads, so Browser.get can read it as soon as it's there
LANDWATCH_READY = "() => !!document.querySelector('div[data-qa-placard]')"
LANDWATCH_AD_READY = ("() => [...document.scripts].some(s => s.type === 'application/ld+json'"
                      " && s.textContent.includes('RealEstateListing'))")


def landwatch_card(rest):
    """(address, floor area in m2) from a LandWatch card's text after its acreage: land cards go straight to the
    address, home cards put "3 beds | • | 2 baths | • | 1,650 sqft" first."""
    parts = [x.strip() for x in rest.split(" | ")]
    spec = re.compile(r"^(?:[\d.,]+\s*(?:beds?|baths?|sq\.? ?ft|sqft)\b|[•·|]*$)", re.I)
    addr = next((x for x in parts if not spec.match(x)), "")
    sqft = next((num(m.group(1)) for m in (re.match(r"^([\d,]+)\s*(?:sq\.? ?ft|sqft)\b", x, re.I) for x in parts[:8]) if m), None)
    if not any(re.match(r"^[\d.,]+\s*(?:beds?|baths?)\b", x, re.I) for x in parts[:8]):
        sqft = None  # a land card: the figure is the lot again ("9.51 acres | 414,255 sqft")
    return addr, (round(sqft * 0.092903, 1) if sqft and sqft <= 20000 else None)  # bigger: the lot or the whole building


def parse_landwatch(html, state, kind="land"):
    """Listings on a LandWatch search page, and the state's listing count ("79,070 Listings")."""
    soup = BeautifulSoup(html, "lxml")
    out = []
    for card in soup.select("div[data-qa-placard]"):
        a = card.find("a", href=re.compile(r"/pid/\d+"))
        if not a:
            continue
        text = card.get_text(" | ", strip=True)
        pm = re.search(r"\$([\d,]+)", text)
        am = re.search(r"([\d.,]+)\s*acres?", text)
        desc_el = card.find("script", type="application/ld+json")
        desc = ""
        if desc_el:
            try:
                desc = json.loads(desc_el.string or "").get("description", "")
            except Exception:
                pass
        addr, living = landwatch_card(text[am.end():]) if am else ("", None)
        if len(text) > len(desc):
            desc = (desc + " | " + text) if desc else text
        out.append({
            "source": "landwatch",
            "country": "US",
            "region": state.replace("-", " ").title(),
            "title": addr,
            "description": desc,
            "price": num(pm.group(1)) if pm else None,
            "currency": "USD",
            "acres": num(am.group(1)) if am else None,
            "lat": None, "lon": None,
            "url": "https://www.landwatch.com" + a["href"].split("#")[0],
            "kind": kind,
            "living_m2": living,
        })
    m = re.search(r">\s*([\d,]+)\s+Listings?\s*<", html)
    if not out and not m:
        return None, None  # neither listings nor a result count: not a search page (an error page served with 200)
    return out, (int(num(m.group(1))) if m else None)


# LandWatch pages through at most 500 results of any search (20 pages of 25); a search with more answers with a
# sample thinned across its whole price range (which suits a slice: its share is spread over the slice), and pages
# past the 20th repeat. Past a search's last result the page is padded with "similar" listings from outside it.
LANDWATCH_MAX, LANDWATCH_PER_PAGE = 500, 25


def landwatch_url(st, kind="land", band=None, p=1):
    """A state's search page, cheapest first. band = (lowest, highest) price in USD."""
    url = "https://www.landwatch.com/%s-land-for-sale/%s" % (st, "" if kind == "land" else "homes/")
    if band:
        url += "price-%d-%d/" % band
    url += "sort-price-low-high"
    return url + ("/page-%d" % p if p > 1 else "")


def crawl_landwatch_one(br, store, st, a, kind="land"):
    parse = html_loader(br, "landwatch", st, kind, parse_landwatch, LANDWATCH_READY)

    def load(url, band, p):
        res = parse(url, band, p)
        if res is None:
            return None
        recs, total, _ = res
        if total is None:  # no result count on the page: go by whether it's full
            total = LANDWATCH_MAX if len(recs) >= LANDWATCH_PER_PAGE else (p - 1) * LANDWATCH_PER_PAGE + len(recs)
        recs = recs[:max(0, min(total, LANDWATCH_MAX) - (p - 1) * LANDWATCH_PER_PAGE)]  # without the padding
        return recs, total, len(recs)
    return crawl_sliced(store, search_id("landwatch", st, kind), a, kind, lambda band, p: landwatch_url(st, kind, band, p),
                        load, LANDWATCH_PER_PAGE)


def landwatch_full_description(html):
    soup = BeautifulSoup(html, "lxml")
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(sc.string or "")
        except Exception:
            continue
        t = d.get("@type")
        if (t == "RealEstateListing" or (isinstance(t, list) and "RealEstateListing" in t)) and d.get("description"):
            return re.sub(r"\s*,,\s*|\s*,\s*,\s*", " ", d["description"]).strip()
    return None
