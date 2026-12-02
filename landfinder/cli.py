"""The command line, and the order a run goes in.

  ./run.sh                                       # everything: 250 listings per country/state/province, up to $200,000
  ./run.sh --sources properstar --listings 500   # go deeper on one source
  ./run.sh --countries paraguay,bolivia          # only these countries (Properstar, OLX, Mercado Libre)
  ./run.sh --sources homes --prefectures nagano  # one Japanese prefecture on HOME'S akiya bank
  ./run.sh --report-only                         # rebuild results.csv / report.html from saved data

Output (in the project folder)
  results.csv   every listing, cheapest total price first, with a "flags" column for suspicious prices
  report.html   open in a browser: sortable, filterable table of the same data
  coverage.csv  per country/state/province on each site: results the site reports, what we fetched, why we stopped
  site/         the website
  data/         raw scraped records + progress, so a stopped run resumes where it left off
"""
import argparse, os, shutil, sys, threading
from datetime import datetime, timedelta

from . import monitor, paths
from .listings import check
from .listings.fx import load_fx
from .listings.store import Store, site_cutoff
from .listings.translate import add_english
from .listings.verify import verify_cheapest
from .monitor import LIVE, METRICS, STOP, log, open_dashboard, save_progress, write_progress
from .output.report import build_outputs
from .scrape import delta
from .scrape.chrome import kill_tree
from .scrape.delta import crawl_zillow_trial
from .scrape.fetch import DRIVERS, Plain
from .scrape.pool import EMPTY_DAYS, empty_searches, empty_sid, run_pool
from .scrape.search import MORE_DEFAULT, REACH_DEFAULT, parse_more
from .sources.encuentra24 import ENCUENTRA24_COUNTRIES
from .sources.homes import HOMES_PREFECTURES
from .sources.ieichiba import crawl_ieichiba
from .sources.kijiji import KIJIJI_PROVINCES, crawl_kijiji
from .sources.landwatch import US_STATES
from .sources.mercadolibre import MELI_SITES, crawl_meli
from .sources.olx import OLX_SITES, crawl_olx
from .sources.properstar import PROPERSTAR_COUNTRIES
from .sources.zillow import crawl_zillow
from .text import csv_list, safe_url

ALL_SOURCES = "properstar,castles,landwatch,kijiji,realtor,olx,mercadolibre,ieichiba,homes,zillow,immobiliare,encuentra24"
# each site's houses-for-sale section is searched cheapest first like the land, for ruins, fixer-uppers and old farmhouses
# (a house search stops sooner, at --house-listings, so a full run doesn't take twice as long)
KINDS = ("land", "houses")

# --test: a few minutes' sample of every source, to measure speed, bandwidth and blocks (see the metrics summary)
TEST_DEFAULTS = dict(states="arizona,maine", countries="portugal,mexico", provinces="nova-scotia", pages=2,
                     verify=5, workers=2, hidden=True, fresh=True, no_translate=True)


def main():
    ap = argparse.ArgumentParser(prog="./run.sh", description="Find the cheapest land listings worldwide.")
    ap.add_argument("--sources", default=ALL_SOURCES, help="comma-separated, default: " + ALL_SOURCES)
    ap.add_argument("--listings", type=int, default=250,
                    help="believable listings to collect per country/state/province on each site before moving on")
    ap.add_argument("--house-listings", type=int, default=60,
                    help="believable listings to collect from each site's houses-for-sale section per country/state/province")
    ap.add_argument("--no-houses", action="store_true", help="only search the land-for-sale sections")
    ap.add_argument("--pages", type=int, default=30,
                    help="most pages per country/state/province (20-48 listings each), however few are believable")
    ap.add_argument("--more", default=MORE_DEFAULT, metavar="PLACE=N",
                    help="places to search deeper than --listings, as state/country/province=listings, comma-separated "
                         "(default: %s; '' for none). Their house searches and page cap grow by the same ratio" % MORE_DEFAULT)
    ap.add_argument("--reach", type=int, default=REACH_DEFAULT, metavar="USD",
                    help="spread each search evenly over the prices up to this, instead of taking only the cheapest "
                         "listings (default: %d)" % REACH_DEFAULT)
    ap.add_argument("--countries", help="country slugs for Properstar, OLX and Mercado Libre, comma-separated (default: all)")
    ap.add_argument("--states", help="US state slugs for LandWatch and Zillow, e.g. new-mexico,arizona (default: all)")
    ap.add_argument("--central-america", help="Encuentra24 countries, e.g. CR,PA (default: %s)" % ",".join(ENCUENTRA24_COUNTRIES))
    ap.add_argument("--prefectures", help="Japanese prefectures for HOME'S akiya bank, e.g. nagano,shimane (default: all)")
    ap.add_argument("--provinces", help="provinces for Kijiji and REALTOR.ca, e.g. nova-scotia,saskatchewan (default: all)")
    ap.add_argument("--workers", type=int, default=8, help="Chrome windows scraping in parallel (about 1.1 GB of memory each)")
    ap.add_argument("--tile", choices=["right", "full"], default="right",
                    help="tile the windows over the right half (default) or the whole display")
    ap.add_argument("--display", default="main",
                    help="where the windows go: main (default), external, or a display number (0 = main)")
    ap.add_argument("--hidden", action="store_true", help="no visible windows: one per worker, minimized to the Dock")
    ap.add_argument("--headless", action="store_true", help="fully headless Chrome (more likely to get blocked)")
    ap.add_argument("--delay", type=float, default=2.5, help="base seconds between page loads")
    ap.add_argument("--give-up", type=int, default=3, metavar="N",
                    help="skip the rest of a site's pages this run once it has blocked N pages in a row (0 = keep trying)")
    ap.add_argument("--no-dashboard", action="store_true",
                    help="don't open the progress window (the run still writes data/progress.json for it)")
    ap.add_argument("--fresh", action="store_true", help="re-scrape pages already done")
    ap.add_argument("--load-all", action="store_true",
                    help="let Chrome download ads, analytics, maps and fonts too (they're blocked by default)")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--verify", type=int, default=60,
                    help="after scraping, open this many of the cheapest listings to re-check their price (0 = off)")
    ap.add_argument("--verify-only", action="store_true", help="only run the verification step, then rebuild outputs")
    ap.add_argument("--no-translate", action="store_true",
                    help="don't translate new non-English titles for the site (uses the claude CLI)")
    ap.add_argument("--delta-trial", action="store_true",
                    help="also read each LandWatch, Properstar and Zillow land search newest first, and log how many pages "
                         "that took and how many of the full scrape's new listings it found (logs/delta-trial.jsonl)")
    ap.add_argument("--test", action="store_true",
                    help="small sample run for measuring: 2 states, 2 countries, 1 province, 2 pages each, 5 verified, "
                         "2 hidden windows (any of these can still be set). Uses data-test/ and leaves the site alone")
    a = ap.parse_args()
    if a.test:
        ap.set_defaults(**TEST_DEFAULTS)  # explicit options still win
        a = ap.parse_args()
        test_dir = os.path.join(paths.ROOT, "data-test")
        shutil.rmtree(test_dir, ignore_errors=True)
        os.makedirs(test_dir)
        if os.path.exists(os.path.join(paths.DATA, "fx.json")):
            shutil.copy(os.path.join(paths.DATA, "fx.json"), test_dir)
        paths.DATA = test_dir
        log("test run: %s, pages=%d, verify=%d, workers=%d (data in data-test/)" % (
            a.sources, a.pages, a.verify, a.workers))

    try:
        a.more = parse_more(a.more)
    except ValueError as e:
        ap.error(str(e))
    monitor.GIVE_UP_AFTER = a.give_up
    check.FINALIZE_MEMO = {}  # each listing is checked once a run, however often the scrape, verify and outputs ask
    store = Store()
    if not a.report_only:
        LIVE.store, LIVE.args = store, " ".join(sys.argv[1:]) or "(defaults)"
        write_progress()
        if not a.no_dashboard:
            open_dashboard()
    if a.fresh:
        store.reset()
    if a.verify_only:
        verify_cheapest(store, a, a.verify)
    elif not a.report_only:
        sources = csv_list(a.sources, [])
        countries = csv_list(a.countries, PROPERSTAR_COUNTRIES)
        states = csv_list(a.states, US_STATES)
        provs = {p: KIJIJI_PROVINCES[p] for p in csv_list(a.provinces, list(KIJIJI_PROVINCES))}
        unknown = set(sources) - set(ALL_SOURCES.split(","))
        if unknown:
            ap.error("unknown source(s): %s (choose from %s)" % (",".join(sorted(unknown)), ALL_SOURCES))
        e24 = [c.upper() for c in csv_list(a.central_america, list(ENCUENTRA24_COUNTRIES))]
        prefs = [next((h for h in HOMES_PREFECTURES if h.endswith("/" + x)), x)  # "nagano" is enough
                 for x in csv_list(a.prefectures, HOMES_PREFECTURES)]
        log("starting: sources=%s, %d believable listings per search, at most %d pages (%d already-scraped listings on disk)" % (
            ",".join(sources), a.listings, a.pages, len(store.urls)))
        if a.more:
            log("searching deeper: %s" % ", ".join("%s %d listings" % kv for kv in sorted(a.more.items())))
        br = None
        try:
            rates = store.rates = load_fx()
            wanted = lambda sites: [c for c in sites if not a.countries or c in countries]
            kinds = ("land",) if a.no_houses else KINDS
            plain = []  # sites that answer plain HTTP requests: one thread each, running alongside the Chrome windows
            if "kijiji" in sources:
                plain.append((crawl_kijiji, (provs, a, kinds)))
            if "olx" in sources:
                plain.append((crawl_olx, (wanted(OLX_SITES), a, rates, kinds)))
            if "mercadolibre" in sources:
                plain.append((crawl_meli, (wanted(MELI_SITES), a, rates, kinds)))
            if "ieichiba" in sources and (not a.countries or "japan" in countries):
                plain.append((crawl_ieichiba, (a,)))
            if a.delta_trial:
                delta.TRIAL = delta.DeltaTrial(store, a)
            if "zillow" in sources:
                plain.append((crawl_zillow_trial if a.delta_trial else crawl_zillow, (states, a)))
            def timed(fn):
                def run(*args):
                    with METRICS.phase(fn.__name__.replace("crawl_", "http ")):
                        fn(*args)
                    LIVE.idle()
                return run

            threads = [threading.Thread(target=timed(fn), args=(Plain(delay=max(1.0, a.delay / 2)), store) + args,
                                        name="P%d" % (i + 1), daemon=True) for i, (fn, args) in enumerate(plain)]
            for t in threads:
                t.start()
            # on each site the land searches come before the house searches
            japan = not a.countries or "japan" in countries
            per_source = {
                "landwatch": [(st, k) for k in kinds for st in states],
                "realtor": [(pv, k) for k in kinds for pv in provs],
                "properstar": [(c, k) for k in kinds for c in countries],
                "castles": [(c, "houses") for c in countries],
                "immobiliare": [("italia", "land")] if not a.countries or "italy" in countries else [],
                "encuentra24": [(cc, "land") for cc in e24],
                "homes": [(pf, k) for k in kinds for pf in prefs] if japan else [],
            }
            # Properstar searches that found nothing lately wait a week (unless --countries names them): each costs a page
            since = (datetime.now() - timedelta(days=EMPTY_DAYS)).strftime("%Y-%m-%d")
            quiet = set() if a.countries else {sid for sid, day in empty_searches().items() if day > since}
            lists = [[(src, key, k) for key, k in keys if empty_sid(src, key, k) not in quiet or src not in ("properstar", "castles")]
                     for src, keys in per_source.items() if src in sources]
            if quiet:
                log("%d Properstar searches skipped: nothing for sale at their last check this week" % len(
                    [1 for src, keys in per_source.items() if src in ("properstar", "castles") and src in sources
                     for key, k in keys if empty_sid(src, key, k) in quiet]))
            if a.delta_trial:  # the newest-first reads take turns with the other searches
                lists.insert(0, [("delta-properstar", c, "land") for c in countries
                                 if "properstar" in sources and empty_sid("properstar", c, "land") not in quiet])
                lists.insert(0, [("delta-landwatch", st, "land") for st in states if "landwatch" in sources])
            jobs = []
            for i in range(max([len(l) for l in lists] or [0])):  # interleave so no single site gets every window at once
                for l in lists:
                    jobs += l[i:i + 1]
            if jobs:
                log("%d browser jobs across %d Chrome windows" % (len(jobs), min(a.workers, len(jobs))))
                with METRICS.phase("chrome pool"):
                    run_pool(jobs, store, a)

            def wait(ts):
                while any(t.is_alive() for t in ts):
                    for t in ts:
                        t.join(0.5)
            # verify and the translations don't wait for Zillow, the slowest site: its listings aren't verified and its
            # titles are English addresses, so both run while its thread finishes
            wait([t for (fn, _), t in zip(plain, threads) if fn not in (crawl_zillow, crawl_zillow_trial)])
            if a.verify and not STOP.is_set():
                with METRICS.phase("verify"):
                    verify_cheapest(store, a, a.verify)
            if not (a.test or a.no_translate or STOP.is_set()):
                with METRICS.phase("translate"):  # fills data/translations.json, so build_outputs finds them done
                    recs = [r for r in store.all() if safe_url(r.get("url"))]  # what build_outputs() will translate
                    cutoff = site_cutoff(recs)
                    if cutoff:
                        add_english([r for r in recs if (r.get("scraped_at") or "") >= cutoff])
            wait(threads)
            if delta.TRIAL and not STOP.is_set():
                delta.TRIAL.report()
        except KeyboardInterrupt:
            STOP.set()
            log("stopped by user - progress is saved; rerun the same command to resume")
        finally:
            if br:
                br.close()
    for d in list(DRIVERS):  # a Chrome window still open here (its thread crashed or was stopped): close it
        kill_tree(d)
        log("closed a Chrome window left open")
    if a.test:
        log("test run: results, report and site left as they were")
    else:
        with METRICS.phase("outputs"):
            build_outputs(store, english=not a.no_translate)
    if any(e["kind"] == "fetch" for e in METRICS.events):
        METRICS.report(LIVE.args)
    if not a.report_only:
        LIVE.ended = True
        save_progress()
