"""coverage.csv: how much of each market the searches covered."""
import csv, os
from collections import Counter

from .. import paths
from ..listings.flags import believable_flags
from ..monitor import log

COVERAGE_COLS = ["source", "search", "site_total", "fetched", "fetched_pct", "on_site", "pages", "reached_usd", "stopped"]
SOURCE_ORDER = ["properstar", "castles", "landwatch", "zillow", "kijiji", "realtor", "olx", "mercadolibre", "ieichiba", "homes",
                "immobiliare", "encuentra24"]


def write_coverage(store, recs, cutoff):
    """coverage.csv, one row per search (a country, state or province on one site): the results the site reports
    (above our price floor where the search has one), how many we fetched, how many believable ones the site shows,
    the price the cheapest-first crawl got up to and why it stopped. The log gets a summary per source, plus the
    countries that rely on a single source or have few listings: the places to look for sources we're missing."""
    shown = [r for r in recs if (r.get("scraped_at") or "") >= (cutoff or "")
             and r["price_usd"] and believable_flags(r["flags"])]
    on_site = Counter(r.get("search") for r in shown)
    rows = []
    for sid, s in store.searches.items():
        src, key = sid.split(" ", 1)
        rows.append({"source": src, "search": key, "site_total": s["total"], "fetched": s["listings"],
                     "fetched_pct": round(100.0 * s["listings"] / s["total"], 1) if s["total"] else None,
                     "on_site": on_site[sid], "pages": s["pages"],
                     "reached_usd": None if s["reached"] is None else round(s["reached"]),
                     "stopped": s["stop"] or "interrupted"})
    rank = {s: i for i, s in enumerate(SOURCE_ORDER)}
    rows.sort(key=lambda r: (rank.get(r["source"], len(rank)), r["search"]))
    with open(os.path.join(paths.ROOT, "coverage.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COVERAGE_COLS)
        w.writeheader()
        w.writerows(rows)
    if not rows:
        log("coverage: no search tallies yet (they're kept from the next scrape on)")
    else:
        log("coverage: %d searches -> coverage.csv" % len(rows))
    for src in sorted({r["source"] for r in rows}, key=lambda s: rank.get(s, len(rank))):
        mine = [r for r in rows if r["source"] == src]
        known = [r for r in mine if r["site_total"]]
        fetched, total = sum(r["fetched"] for r in known), sum(r["site_total"] for r in known)
        log("  %-12s %3d searches: %s | fetched %s of the %s listings the site reports (%.1f%%)" % (
            src, len(mine), ", ".join("%d %s" % (n, why) for why, n in Counter(r["stopped"] for r in mine).most_common()),
            "{:,}".format(fetched), "{:,}".format(total), 100.0 * fetched / total if total else 0))
    for why, label in (("page cap", "hit the page cap first"), ("fetch failed", "fetch failed")):
        hit = ["%s %s (%d believable)" % (r["source"], r["search"], r["on_site"]) for r in rows if r["stopped"] == why]
        if hit:
            log("  %s: %s%s" % (label, ", ".join(hit[:15]), " and %d more" % (len(hit) - 15) if len(hit) > 15 else ""))
    by_cc = {}
    for r in shown:
        c = r.get("country") or ""
        by_cc.setdefault(c.upper() if len(c) == 2 else c, Counter())[r.get("source")] += 1
    thin = sorted((sum(n.values()), c) for c, n in by_cc.items() if sum(n.values()) < 10)
    log("  site: %d countries, %d from a single source, %d with under 10 believable listings%s" % (
        len(by_cc), sum(1 for n in by_cc.values() if len(n) == 1), len(thin),
        " (%s%s)" % (", ".join("%s %d" % (c, n) for n, c in thin[:15]), "..." if len(thin) > 15 else "") if thin else ""))
