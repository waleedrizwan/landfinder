"""The outputs of a run: results.csv and report.html, then the website and coverage.csv."""
import csv, json, os
from datetime import datetime

from .. import paths
from ..listings.check import finalize
from ..listings.deals import deal_scores
from ..listings.duplicates import collapse_similar
from ..listings.flags import CHEAP_IS_REAL, PLACEHOLDER_SIZES, PLACEHOLDER_UNDER_USD
from ..listings.fx import load_fx
from ..listings.store import site_cutoff
from ..listings.translate import add_english
from ..monitor import LIVE, log
from ..text import ACRE_M2, safe_url
from .coverage import write_coverage
from .site import build_site

COLS = ["price_usd", "usd_per_acre", "acres", "type", "tags", "country", "region", "title", "price", "currency",
        "source", "flags", "url", "lat", "lon", "scraped_at", "similar", "deal", "deal_usd"]


def build_outputs(store, english=True):
    rates = load_fx()
    LIVE.set_step("reading the saved listings")
    recs = [r for r in store.all() if safe_url(r.get("url"))]  # older data may hold links in other schemes
    cutoff = site_cutoff(recs)
    if english and cutoff:  # before finalize, so the price checks also read the English titles
        add_english([r for r in recs if (r.get("scraped_at") or "") >= cutoff])
    LIVE.set_step("checking prices and merging duplicates")
    recs = [finalize(r, rates) for r in recs]
    # one exact price on many different-size plots -> a placeholder or a per-m2 price, not a real total
    same = {}
    for r in recs:
        if r.get("price") and (r.get("price_usd") or 0) < PLACEHOLDER_UNDER_USD:
            same.setdefault((r.get("source"), r.get("country"), round(r["price"], 2)), set()).add(r.get("acres"))
    for r in recs:
        k = (r.get("source"), r.get("country"), round(r.get("price") or 0, 2))
        if k in same and len(same[k]) >= PLACEHOLDER_SIZES and r.get("source") not in CHEAP_IS_REAL:
            r["flags"] = "; ".join(x for x in (r["flags"], "placeholder price - same price on many different-size plots") if x)
    # a "total" price that would only buy ~20 m2 at that country's typical price per m2 is a per-m2 price
    m2p = {}
    for r in recs:
        if r["price_usd"] and r.get("acres") and not r["flags"] and r.get("kind") != "houses":  # land prices only
            m2p.setdefault(r.get("country"), []).append(r["price_usd"] / (r["acres"] * ACRE_M2))
    med_m2 = {c: sorted(v)[len(v) // 2] for c, v in m2p.items() if len(v) >= 20}
    for r in recs:
        m = med_m2.get(r.get("country"))
        if m and r["price_usd"] and r["price_usd"] < 20 * m and r.get("source") not in CHEAP_IS_REAL:
            r["flags"] = "; ".join(x for x in (r["flags"], "price may be per m2 (would buy under 20 m2 at local prices)") if x)
    # far below everything else in the same country -> usually a wrong area or a per-m2 price
    by = {}
    for r in recs:
        if r["usd_per_acre"] and not r["flags"]:
            by.setdefault(r.get("country"), []).append(r["usd_per_acre"])
    med = {c: sorted(v)[len(v) // 2] for c, v in by.items() if len(v) >= 20}
    for r in recs:
        m = med.get(r.get("country"))
        if m and r["usd_per_acre"] and r["usd_per_acre"] < m / 250 and r.get("source") not in CHEAP_IS_REAL:
            r["flags"] = "; ".join(x for x in (r["flags"], "far below other listings in this country") if x)
    recs.sort(key=lambda r: r.get("scraped_at") or "", reverse=True)  # newest first among equal prices, so a
    recs.sort(key=lambda r: (r["price_usd"] is None, r["price_usd"] or 0))  # repost keeps its live URL; cheapest first
    recs = collapse_similar(recs)
    deal_scores(recs)  # after merging duplicates, so a parcel posted five times isn't five comparables
    LIVE.set_step("writing results.csv, report.html and the site")
    csv_path = os.path.join(paths.ROOT, "results.csv")
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        for r in recs:
            row = dict(r)
            for k in ("usd_per_acre", "price_usd", "deal_usd"):
                if row.get(k) is not None:
                    row[k] = round(row[k], 2)
            w.writerow(row)
    slim = [{k: r.get(k) for k in COLS if k not in ("lat", "lon", "scraped_at")} for r in recs]
    tpl = open(os.path.join(paths.TEMPLATES, "report.html")).read()
    # escape <, > and & so a scraped title containing "</script>" can't end the data script and inject HTML
    data = json.dumps(slim).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    html = tpl.replace("/*DATA*/[]", data).replace(
        "{{GENERATED}}", datetime.now().strftime("%Y-%m-%d %H:%M"))
    open(os.path.join(paths.ROOT, "report.html"), "w").write(html)
    build_site(recs, rates)
    write_coverage(store, recs, cutoff)
    LIVE.set_step(None)
    clean = [r for r in recs if r["price_usd"] and r["flags"] in ("", "no land area listed")]  # land the site shows
    log("wrote %d listings (%d with a believable price) -> results.csv, report.html" % (len(recs), len(clean)))
    for r in clean[:15]:
        log("  $%9.0f  %9s ac  %-3s %-22s %s" % (
            r["price_usd"], "%.2f" % r["acres"] if r["acres"] else "?", r["country"], (r["region"] or "")[:22], r["url"]))
