"""REALTOR.ca: Canada's MLS, vacant land and houses in every province (real Chrome).

Listings come from the map page's own API, called from inside the page, which carries the site's cookies. Plain
requests to the API get a bot wall.
"""
import json, random, re, time

from ..monitor import METRICS, log, note_block, page_title
from ..scrape.search import band_label, crawl_sliced, search_id
from ..text import ACRE_M2, acres_from_text, num

# The API takes a lat/lon box, so each province is searched by a box around it and kept to the listings the API says
# are in that province (the boxes overlap at the borders).
# slug -> (lat min, lat max, lon min, lon max, province codes)
REALTOR_BOXES = {
    "alberta": (48.9, 60.1, -120.1, -109.9, ("AB",)), "british-columbia": (48.2, 60.1, -139.2, -114.0, ("BC",)),
    "manitoba": (48.9, 60.1, -102.2, -88.9, ("MB",)), "new-brunswick": (44.5, 48.2, -69.2, -63.6, ("NB",)),
    "newfoundland": (46.4, 60.6, -68.0, -52.4, ("NL",)), "nova-scotia": (43.2, 47.2, -66.6, -59.5, ("NS",)),
    "ontario": (41.5, 57.0, -95.3, -74.2, ("ON",)), "prince-edward-island": (45.8, 47.2, -64.6, -61.8, ("PE",)),
    "quebec": (44.8, 62.8, -79.9, -56.9, ("QC",)), "saskatchewan": (48.9, 60.1, -110.2, -101.2, ("SK",)),
    "territories": (59.9, 83.3, -141.2, -60.9, ("YT", "NT", "NU")),
}
CA_PROVINCE_CODES = {
    "alberta": "AB", "british columbia": "BC", "manitoba": "MB", "new brunswick": "NB", "newfoundland & labrador": "NL",
    "newfoundland and labrador": "NL", "nova scotia": "NS", "ontario": "ON", "prince edward island": "PE", "quebec": "QC",
    "québec": "QC", "saskatchewan": "SK", "yukon": "YT", "northwest territories": "NT", "nunavut": "NU",
}
REALTOR_PER_PAGE = 50  # the API's page size; it stops at 600 records per query, so a province gives up to 12 pages
REALTOR_MIN_CAD = 1000  # $1 and $100 placeholders sit below this

REALTOR_HOME = "https://www.realtor.ca/map#view=list"
REALTOR_API = "https://api2.realtor.ca/Listing.svc/PropertySearch_Post"


def realtor_url(prov, p, kind="land", band=None):
    """Not a page anyone can open: the key the store remembers a fetched API page by. band = (lowest, highest) CAD."""
    return "%s?province=%s&kind=%s%s&page=%d" % (REALTOR_API, prov, kind, "&price=%d-%d" % band if band else "", p)


def realtor_params(prov, p, kind="land", band=None):
    lat0, lat1, lon0, lon1, _ = REALTOR_BOXES[prov]
    q = {"LatitudeMin": lat0, "LatitudeMax": lat1, "LongitudeMin": lon0, "LongitudeMax": lon1, "ZoomLevel": 5,
         "TransactionTypeId": 2, "Sort": "1-A", "PriceMin": band[0] if band else REALTOR_MIN_CAD,  # for sale, price low to high
         "Currency": "CAD",
         "RecordsPerPage": REALTOR_PER_PAGE, "CurrentPage": p, "ApplicationId": 1, "CultureId": 1, "Version": "7.0"}
    if band:
        q["PriceMax"] = band[1]
    if kind == "land":
        q["PropertySearchTypeId"] = 6  # vacant land
    else:
        q["PropertySearchTypeId"] = 1  # residential
        q["BuildingTypeId"] = 1  # houses (not condos, mobile homes or lots)
    return {k: str(v) for k, v in q.items()}


def realtor_post(br, prov, p, kind="land", band=None):
    """One page of results from the API, as the parsed JSON, or None when the call failed or came back as a wall."""
    t = time.time()
    if "realtor.ca" not in br.page.url():  # the API answers the site's own pages, with their cookies
        if not br.get(REALTOR_HOME, settle_ms=6000):
            return None
    br.label = "%s %s  %spage %d  (realtor)" % (prov, kind, band_label(band) + " " if band else "", p)
    status, text = None, ""
    try:
        status, text = br.page.call("""async ([url, params]) => {
            const r = await fetch(url, {method: 'POST', body: new URLSearchParams(params), credentials: 'include'});
            return [r.status, await r.text()]; }""", [REALTOR_API, realtor_params(prov, p, kind, band)])
    except Exception as e:
        log("  realtor %s page %d: %s" % (prov, p, str(e)[:100]))
    data = None
    if status == 200 and text.startswith("{"):
        try:
            data = json.loads(text)
        except ValueError:
            data = None
    METRICS.add("fetch", via="chrome", source="realtor", what="search", url=realtor_url(prov, p, kind, band), ok=data is not None,
                attempts=1, blocked=[], errors=int(data is None), status=status, ready_hit=None, secs=round(time.time() - t, 2),
                html_kb=len(text) // 1024, bytes=len(text), requests=1, types={}, nav_s=0, ready_s=0,
                read_s=round(time.time() - t, 2), delay_s=0, wait_s=0)
    if data is None:
        log("  realtor %s page %d: no listing data (HTTP %s, %s)" % (prov, p, status, text[:60].replace("\n", " ")))
        if status:  # the API answered, but not with listings: a wall page or a refusal (None = the call itself failed)
            note_block("realtor", "no data" if status == 200 else "http %d" % status, realtor_url(prov, p, kind, band),
                       page_title(text) or text[:60], "chrome")
        return None
    time.sleep(br.delay + random.random() * br.delay)
    return data


def realtor_acres(land):
    """Land.SizeTotal: '60 x 100 FT|under 1/2 acre' (the lot's dimensions), '10 - 49.99 acres' (the lower bound),
    '56101298 sqft|Unknown', '970.6 m2'. None when the listing gives no size."""
    for seg in [x.strip() for x in ((land or {}).get("SizeTotal") or "").split("|")]:
        m = re.match(r"([\d.,]+)\s*x\s*([\d.,]+)\s*(ft|feet|m)\b", seg, re.I)
        if m:
            w, l = num(m.group(1)), num(m.group(2))
            if w and l:
                return w * l / (43560.0 if m.group(3).lower().startswith("f") else ACRE_M2)
        m = re.match(r"([\d.,]+)\s*-\s*[\d.,]+\s*(.*)", seg)
        if m:
            seg = m.group(1) + " " + m.group(2)
        v = acres_from_text(re.sub(r"^(?:under|over|about)\s+", "", seg, flags=re.I))  # "under 1/2 acre" is the site's own size band
        if v:
            return v
    return None


def parse_realtor(data, prov, kind="land"):
    """Listings in one API page, and how many the API says the province box has."""
    if not isinstance(data, dict) or "Results" not in data:
        return None, None
    total = (data.get("Paging") or {}).get("TotalRecords")
    codes = REALTOR_BOXES[prov][4]
    out = []
    for r in data.get("Results") or []:
        prop = r.get("Property") or {}
        price = num(str(prop.get("PriceUnformattedValue") or ""))
        if not price or not r.get("RelativeDetailsURL"):  # the search asks for sales only; a lease shows no sale price
            continue
        code = CA_PROVINCE_CODES.get((r.get("ProvinceName") or "").strip().lower())
        if code not in codes:  # the box reaches into a neighbouring province
            continue
        addr = prop.get("Address") or {}
        parts = [x.strip() for x in (addr.get("AddressText") or "").split("|")]
        street, place = (parts[0], parts[-1]) if len(parts) > 1 else ("", parts[0])
        # "Sault Ste. Marie, Ontario P6B0B6" -> "Sault Ste. Marie, ON, P6B0B6", the shape Kijiji's REALTOR.ca ads have
        m = re.match(r"(.*?),\s*([A-Za-z &.]+?)\s*([A-Z]\d[A-Z] ?\d[A-Z]\d)?$", place)
        town_name = m.group(1).strip() if m else place
        region = ", ".join(x for x in (town_name, code, (m.group(3) or "").replace(" ", "") if m else "") if x)
        land = r.get("Land") or {}
        desc = " | ".join(x for x in (r.get("PublicRemarks"), prop.get("Type"), land.get("SizeTotal"), land.get("AccessType"),
                                      (r.get("Building") or {}).get("Type"), "MLS® %s" % r["MlsNumber"] if r.get("MlsNumber") else "") if x)
        out.append({
            "source": "realtor",
            "country": "CA",
            "region": region,
            "title": street or "%s, %s" % (prop.get("Type") or "Property", town_name),
            "description": desc,
            "price": price,
            "currency": "CAD",
            "acres": realtor_acres(land),
            "lat": num(str(addr.get("Latitude") or "")), "lon": num(str(addr.get("Longitude") or "")),
            "url": "https://www.realtor.ca" + r["RelativeDetailsURL"],
            "kind": kind,
        })
    return out, total


def crawl_realtor(br, store, prov, a, kind="land"):
    def load(url, band, p):
        data = realtor_post(br, prov, p, kind, band)
        if data is None:
            return None
        recs, total = parse_realtor(data, prov, kind)
        if recs is None:
            return None
        # recs may be empty with results on the page: a page of listings all over the province's border
        return recs, total, len(data.get("Results") or [])
    # the API caps a query at 600 records (12 pages of 50), and on 2026-11-09 it refused a browser's calls after about
    # six of them, so a province gets 4 wide slices instead of 20: 5 calls with the first look at the whole range
    return crawl_sliced(store, search_id("realtor", prov, kind), a, kind, lambda band, p: realtor_url(prov, p, kind, band),
                        load, REALTOR_PER_PAGE, max_pages=12, currency="CAD", floor=REALTOR_MIN_CAD, most_slices=4)
