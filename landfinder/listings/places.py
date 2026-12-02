"""Where a listing is: ZIP code centers, towns, provinces and town populations, from the files in geo/ (GeoNames, US Census)."""
import gzip, math, os, re, unicodedata
from collections import Counter

from .. import paths
from ..monitor import log

US_STATE_CODES = set("""AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY
NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR""".split())
ZIP_RX = re.compile(r"\b([A-Z]{2}),?\s+(\d{5})\b")
_ZIPS = {}


def zip_location(text):
    """(lat, lon) of the US ZIP code in an address like 'Deming, NM, 88030', from the Census ZIP code
    centers in geo/us_zip_centroids.csv.gz. LandWatch listings have no coordinates, only addresses."""
    if not _ZIPS:
        try:
            with gzip.open(os.path.join(paths.GEO, "us_zip_centroids.csv.gz"), "rt") as f:
                for line in f:
                    z, lat, lon = line.strip().split(",")
                    if z.isdigit():
                        _ZIPS[z] = (float(lat), float(lon))
        except OSError:
            _ZIPS["-"] = None  # file missing: don't retry for every listing
    for state, z in ZIP_RX.findall(text or ""):
        if state in US_STATE_CODES and z in _ZIPS:
            return _ZIPS[z]
    return None


# where each site keeps the town: LandWatch in its address "[street, ]Deming, NM, 88030[, Luna County]", Kijiji before
# the province or postal code, OLX before the region name ("Vila de Rei, Castelo Branco"), Mercado Libre before the
# state ("Terranova Elite, Apodaca, Nuevo León"), Properstar on its own
US_ADDRESS_RX = re.compile(r"^(?:[^,]+, )*?([^,]+), ([A-Z]{2}), \d{5}(?:, [^,]+)?$")
CA_TOWN_RX = re.compile(r"([^,]+),\s*(?:(AB|BC|MB|NB|NL|NS|NT|NU|ON|PE|QC|SK|YT)\b|[A-Z]\d[A-Z] ?\d[A-Z]\d\b)")
TOWN_PREFIX_RX = re.compile(r"^(?:vil\.|village(?: of)?|town(?: of)?)\s+", re.I)  # Bulgarian "с."/"гр." once translated


def town(rec):
    """(town, state or province code) of one listing. Only LandWatch and Kijiji addresses give the code."""
    src, place, state = rec.get("source"), rec.get("region_en") or rec.get("region") or "", None
    if src == "landwatch":  # the address is the title, or one of the " | " parts of the card text
        parts = ((rec.get("title") or "") + " | " + (rec.get("description") or "")).split(" | ")
        m = next((m for m in (US_ADDRESS_RX.match(p.strip()) for p in parts) if m), None)
        name, state = m.groups() if m else ("", None)
    elif src in ("kijiji", "realtor"):
        m = CA_TOWN_RX.search(place)
        name, state = m.groups() if m else ("", None)
    elif src == "olx":
        name = place.rsplit(", ", 1)[0]
    elif src == "mercadolibre":
        parts = [p.strip() for p in place.split(",") if p.strip()]
        name = parts[-2] if len(parts) > 1 else ""
    else:
        name = place
    name = TOWN_PREFIX_RX.sub("", name.strip())
    if name.isupper():  # "COME BY CHANCE"
        name = re.sub(r"\w[\w']*", lambda m: m.group(0).capitalize(), name.lower())
    return name, state


def nearest_point(grid, pts, lat, lon):
    """The point of pts, (lat, lon, ...) tuples, nearest to (lat, lon). grid holds the same points by 1° cell: the cells
    around the spot come first, widening until no point outside them can be nearer, so the answer is the one measuring
    every point gives. Far from any point it measures them all."""
    k = math.cos(math.radians(lat))  # a degree of longitude shrinks away from the equator
    dist = lambda p: (p[0] - lat) ** 2 + ((p[1] - lon) * k) ** 2
    ci, cj = math.floor(lat), math.floor(lon)
    for reach in (1, 2, 4, 8):
        near = [p for i in range(ci - reach, ci + reach + 1) for j in range(cj - reach, cj + reach + 1)
                for p in grid.get((i, j), ())]
        if near:
            best = min(near, key=dist)
            if dist(best) <= (reach * k) ** 2:  # any point outside these cells is at least reach * k away
                return best
    return min(pts, key=dist)


def towns(recs):
    """Town of each listing, for the site's City filter. In the US and Canada, where town names repeat from state to
    state, it reads "Deming, NM"; listings whose address has no state (Properstar, a few Kijiji ads) take the state
    of the nearest listing that has one. Spellings that differ only in case become the most common one."""
    found = [town(r) for r in recs]
    known, grids = {}, {}
    for r, (name, st) in zip(recs, found):
        if st and r.get("lat") is not None:
            known.setdefault(r["country"].upper(), set()).add((r["lat"], r["lon"], st))
    for cc, pts in known.items():  # the same points by 1° cell, so a listing's nearest one is found without measuring them all
        for p in pts:
            grids.setdefault(cc, {}).setdefault((math.floor(p[0]), math.floor(p[1])), []).append(p)
    names = []
    for r, (name, st) in zip(recs, found):
        cc = (r.get("country") or "").upper()
        if name and not st and cc in known and r.get("lat") is not None:
            st = nearest_point(grids[cc], known[cc], r["lat"], r["lon"])[2]
        names.append("%s, %s" % (name, st) if name and st else name)
    keys = [((r.get("country") or "").upper(), n.lower()) for r, n in zip(recs, names)]
    spelling = {}
    for (key, n), _ in Counter(zip(keys, names)).most_common():
        spelling.setdefault(key, n)
    return [spelling[key] for key in keys]


def place_key(name):
    """'São Brás de Alportel' -> 'sao bras de alportel', for matching town names across spellings."""
    name = unicodedata.normalize("NFKD", name.lower())
    return " ".join(re.sub(r"[^\w]+", " ", "".join(ch for ch in name if not unicodedata.combining(ch))).split())


def provinces(recs):
    """State, province or region of each listing, for the site's Province/state list. LandWatch's region is the US
    state. Others take the province of the nearest place with 1,000+ people in the same country
    (geo/admin1_points.tsv.gz, built from GeoNames by tools/build_admin1.py); listings without a location take the
    last part of their address ("Nasu, Tochigi"), spelled as GeoNames spells it when the names match."""
    grid, spell = {}, {}  # (country, lat cell, lon cell) -> [(lat, lon, province)]; (country, key) -> province
    want = {(r.get("country") or "").upper() for r in recs}
    try:
        with gzip.open(os.path.join(paths.GEO, "admin1_points.tsv.gz"), "rt", encoding="utf-8") as f:
            for line in f:
                cc, lat, lon, prov = line.rstrip("\n").split("\t")
                if cc in want:
                    lat, lon = float(lat), float(lon)
                    grid.setdefault((cc, math.floor(lat), math.floor(lon)), []).append((lat, lon, prov))
                    spell[cc, place_key(prov)] = prov
    except OSError:
        log("geo/admin1_points.tsv.gz is missing: provinces come from addresses only")

    def nearest(cc, lat, lon):
        k = math.cos(math.radians(lat))
        for reach in (1, 2, 4):  # the cells around the listing, then further out where places are sparse
            pts = [p for i in range(-reach, reach + 1) for j in range(-reach, reach + 1)
                   for p in grid.get((cc, math.floor(lat) + i, math.floor(lon) + j), ())]
            if pts:
                return min(pts, key=lambda p: (p[0] - lat) ** 2 + ((p[1] - lon) * k) ** 2)[2]
        return ""

    out = []
    for r in recs:
        cc = (r.get("country") or "").upper()
        place = (r.get("region_en") or r.get("region") or "").strip()
        prov = ""
        if r.get("source") == "landwatch":
            prov = place
        elif r.get("lat") is not None and r.get("lon") is not None:
            prov = nearest(cc, r["lat"], r["lon"])
        if not prov and r.get("source") in ("olx", "ieichiba", "mercadolibre") and ", " in place:
            last = place.rsplit(",", 1)[1].strip()
            if cc == "AR" and re.match(r"bs\.? ?as\b|buenos aires\b", last, re.I):  # "Bs.As. G.B.A. Norte"
                last = "Buenos Aires"
            key = place_key(re.sub(r"\b(region|oblast|province|prefecture|county)\b", "", last, flags=re.I))
            prov = spell.get((cc, key)) or spell.get((cc, place_key(last))) or last
        out.append(prov[:60])
    return out


def town_populations(places):
    """{country: {town: population}} for the City list, which shows the biggest towns first. Towns ("Deming, NM" in
    the US and Canada) are looked up in geo/town_population.tsv.gz, built from GeoNames by tools/build_town_population.py:
    every place with 1,000+ people, under all its names. A place's own name beats an old or foreign one ("Sredets" is
    a small town, not Sofia), and a name shared by several places takes the biggest one."""
    want = {}
    for cc, label in places:
        name, _, state = label.rpartition(", ") if cc in ("US", "CA") else (label, "", "")
        want.setdefault((cc, state, place_key(name)), []).append(label)
    best = {}  # (country, town) -> (matched its own name, population)
    try:
        with gzip.open(os.path.join(paths.GEO, "town_population.tsv.gz"), "rt", encoding="utf-8") as f:
            for line in f:
                cc, state, pop, names = line.rstrip("\n").split("\t")
                names = names.split("|")
                own = {place_key(x) for x in names[:2]}  # its name and ASCII name; the rest are alternate names
                for n in own | {place_key(x) for x in names[2:]}:
                    for label in want.get((cc, state, n), ()):
                        best[cc, label] = max(best.get((cc, label), (False, 0)), (n in own, int(pop)))
    except OSError:
        log("geo/town_population.tsv.gz is missing: the City list stays A to Z")
    out = {}
    for (cc, label), (_, pop) in best.items():
        out.setdefault(cc, {})[label] = pop
    return out
