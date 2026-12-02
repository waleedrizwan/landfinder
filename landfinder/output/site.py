"""The website: site/index.html, its data files and the legal pages."""
import glob, json, os, shutil
from datetime import datetime, timedelta

from .. import paths
from ..listings.places import provinces, town_populations, towns
from ..listings.store import site_cutoff
from ..listings.translate import FRENCH_RX
from ..monitor import log

FLAG_CODES = [("price too low", "L"), ("payment plan", "P"), ("auction", "A"), ("wanted ad", "W"),
              ("no land area", "N"), ("under $10/acre", "C"), ("lease/rental", "R"), ("placeholder", "X"),
              ("per m2/acre", "U"), ("price may be per m2", "U"), ("far below other", "O"),
              ("mining claim", "M"), ("house listing", "H"), ("too low for Canada", "L"),
              ("share of a property", "S"), ("allotment garden", "S"), ("burial plot", "S"), ("wrong currency", "L"),
              ("building only", "S")]


def site_codes(flags):
    """One letter per kind of warning in a listing's flags text, each letter once."""
    return "".join(dict.fromkeys(c for txt, c in FLAG_CODES if txt in (flags or "")))


TYPE_CODES = {"vacant land": "V", "building lot": "L", "farmland": "F", "forest": "T", "recreational": "R", "waterfront": "W",
              "commercial": "C", "dacha plot": "G", "land with house": "B", "house": "H"}  # labels are in templates/site.html
DEAL_CODES = {"steal": "S", "good deal": "G"}  # deal_scores(); labels are in templates/site.html
TAG_CODES = {"ruin": "R", "castle": "K", "church": "C"}  # special_tags(); labels are in templates/site.html

DESC_SOURCES = {"landwatch", "kijiji", "zillow", "realtor"}  # sites whose descriptions are in English and say more than the title
BLURB_CHARS = 140


def site_blurb(r):
    """The start of the listing's description for the site's list, cut at a word: only from DESC_SOURCES (the other
    sites' descriptions are in other languages, which would cost Claude usage to translate, or just repeat the title),
    and not French Kijiji ads. None when there's nothing to add."""
    if r.get("source") not in DESC_SOURCES:
        return None
    d = " ".join((r.get("description") or "").split())
    title = " ".join((r.get("title") or "").split())
    if not d or d.lower().startswith(title.lower()[:40]) or (r.get("source") == "kijiji" and FRENCH_RX.search(d[:200])):
        return None
    if r.get("source") == "zillow":  # "Lot / Land for sale | 256 days on Zillow | 6,098 sqft": the facts after the first part
        parts = [p.strip() for p in d.split("|")[1:] if p.strip() and "--" not in p]
        return " · ".join("Listed " + p if p.endswith(" ago") else p for p in parts) or None
    if len(d) <= BLURB_CHARS:
        return d
    return d[:BLURB_CHARS].rsplit(" ", 1)[0].rstrip(",.;:-–") + "…"


SITE_PART_BYTES = 12_000_000  # rows per site data file: well under Cloudflare Pages' 25 MiB file limit
SITE_FIRST_BYTES = 2_000_000  # data.json's share: the cheapest listings, small so the page can show them quickly


def write_site_pages(more):
    """Write site/index.html from templates/site.html (naming the extra data files in `more`) and copy the legal pages
    (privacy.html, terms.html, licenses.html, legal.css) from templates/legal/. tools/rebuild_site.py calls this alone."""
    with open(os.path.join(paths.TEMPLATES, "site.html")) as f:
        html = f.read()
    assert "const MORE = [];" in html, "templates/site.html lost the MORE line build_site fills in"
    html = html.replace("const MORE = [];", "const MORE = %s;" % json.dumps(more), 1)
    with open(os.path.join(paths.SITE, "index.html"), "w") as f:
        f.write(html)
    open(os.path.join(paths.SITE, ".nojekyll"), "w").close()
    for path in glob.glob(os.path.join(paths.TEMPLATES, "legal", "*")):
        shutil.copy(path, paths.SITE)


def build_site(recs, rates):
    """Write site/index.html + site/data.json: every listing seen in the last few days of runs, plus the
    exchange rates its US dollar prices were converted with, for the site's Currency list."""
    os.makedirs(paths.SITE, exist_ok=True)
    cutoff = site_cutoff(recs)
    if not cutoff:
        return
    newest = datetime.fromisoformat(max(r["scraped_at"] for r in recs if r.get("scraped_at")))  # before the filter: it may keep nothing
    recs = [r for r in recs if (r.get("scraped_at") or "") >= cutoff and r.get("price_usd") is not None]
    rows, countries = [], set()
    for r, place, prov in zip(recs, towns(recs), provinces(recs)):
        codes = site_codes(r.get("flags"))
        if "W" in codes:
            continue
        rnd = lambda v, d: None if v is None else round(v, d)
        cc = (r.get("country") or "").upper() if len(r.get("country") or "") == 2 else (r.get("country") or "")
        countries.add(cc)
        rows.append([rnd(r.get("usd_per_acre"), 2), rnd(r["price_usd"], 0), rnd(r.get("acres"), 3), cc,
                     (r.get("region_en") or r.get("region") or "")[:60], (r.get("title_en") or r.get("title") or "")[:110],
                     r.get("source"), codes, r["url"], rnd(r.get("lat"), 4), rnd(r.get("lon"), 4),
                     r["title"][:110] if r.get("title_en") else None,  # the original title, when translated
                     TYPE_CODES.get(r.get("type"), "V"), place,
                     rnd(r.get("price"), 2), (r.get("currency") or "USD").upper(),  # the price in its own currency
                     "".join(TAG_CODES[t] for t in (r.get("tags") or "").split(",") if t), prov,
                     r.get("similar") or 0,  # how many near-identical listings this row stands for (collapse_similar)
                     site_blurb(r),
                     # deal_scores(): "S" steal or "G" good deal, the typical price of land this size nearby and how
                     # many listings that came from (only on tagged rows, to keep the data small)
                     DEAL_CODES.get(r.get("deal"), ""), rnd(r.get("deal_usd"), -2) if r.get("deal") else None,
                     r.get("deal_n") if r.get("deal") else None])
    if newest < datetime.now() - timedelta(days=1):
        log("site: WARNING - the newest listing was scraped %s; the site is being rebuilt from old data" % newest.strftime("%Y-%m-%d %H:%M"))
    data = {"generated": newest.astimezone().isoformat(timespec="seconds"),  # shown as "Updated ..." on the site
            "countries": len(countries), "rows": rows, "rates": rates,
            "populations": town_populations({(row[3], row[13]) for row in rows if row[13]})}
    # cheapest first, and data.json gets only the first SITE_FIRST_BYTES of them, so the page can show those while
    # the rest download. They go to data-2.json, data-3.json... (each under SITE_PART_BYTES: Cloudflare Pages refuses
    # a file over 25 MiB), which data.json lists under "more" and index.html names so it fetches them alongside data.json
    rows.sort(key=lambda row: row[1])
    parts, size = [[]], 0
    for row in rows:
        n = len(json.dumps(row, separators=(",", ":"), allow_nan=False)) + 1
        if size + n > (SITE_FIRST_BYTES if len(parts) == 1 else SITE_PART_BYTES) and parts[-1]:
            parts.append([])
            size = 0
        parts[-1].append(row)
        size += n
    for old in glob.glob(os.path.join(paths.SITE, "data-*.json")):
        os.remove(old)
    more = ["data-%d.json" % (i + 2) for i in range(len(parts) - 1)]
    for name, part in zip(more, parts[1:]):
        with open(os.path.join(paths.SITE, name), "w") as f:
            json.dump({"rows": part}, f, separators=(",", ":"), allow_nan=False)
    data["rows"] = parts[0]
    if more:
        data["more"] = more
    with open(os.path.join(paths.SITE, "data.json"), "w") as f:
        json.dump(data, f, separators=(",", ":"), allow_nan=False)
    write_site_pages(more)
    log("site: %d listings from %d countries -> site/" % (len(rows), len(countries)))
