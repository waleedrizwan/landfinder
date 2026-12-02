"""Paging through one search, spread over the prices up to --reach."""
import math

from ..monitor import STOP, log, note_block, page_title
from ..text import csv_list
from .fetch import via_of

MIN_PRICE = 1500  # USD-ish floor for Properstar and Mercado Libre searches; cheaper "prices" there are per-m2 or placeholders

# Places searched deeper than the rest by default (--more): California has ~23,500 lots on LandWatch alone.
MORE_DEFAULT = "california=2000"


def search_id(source, key, kind):
    """'olx poland' for a land search, 'olx poland houses' for the same country's houses."""
    return "%s %s%s" % (source, key, "" if kind == "land" else " " + kind)


def parse_more(spec):
    """'california=2000,texas=1000' -> {"california": 2000, "texas": 1000}: searches to take further than --listings."""
    out = {}
    for part in csv_list(spec, []):
        key, _, n = part.partition("=")
        if not n.strip().isdigit() or not key.strip():
            raise ValueError("--more takes place=listings pairs like california=2000, not %r" % part)
        out[key.strip().lower()] = int(n)
    return out


def search_limits(sid, a, kind="land"):
    """(believable listings wanted, most pages) for one search. A place named in --more gets its own listing count,
    and its house search and page cap grow by the same ratio, on every site that searches that place."""
    want, pages = (a.listings if kind == "land" else a.house_listings), a.pages
    more = (getattr(a, "more", None) or {}).get(sid.split()[1] if " " in sid else "")
    if more and more > a.listings:
        ratio = more / a.listings
        want, pages = math.ceil(want * ratio), math.ceil(pages * ratio)
    return want, pages


def search_pages(store, sid, a, cap=None, kind="land"):
    """Page numbers to fetch for one search, cheapest first, until it has a.listings believable listings
    (a.house_listings for houses; more for a place in --more) or reaches the page cap. The caller stops sooner at
    the end of the results or a failed fetch, and records why."""
    want, pages = search_limits(sid, a, kind)
    if (store.searches.get(sid) or {}).get("stop") == "end of results":
        return  # finished on an earlier run that this one resumes
    for p in range(1, min(pages, cap or pages) + 1):
        if STOP.is_set():
            return
        if store.believable(sid) >= want:
            store.stop(sid, "enough listings")
            return
        yield p
    if not STOP.is_set():
        store.stop(sid, "enough listings" if store.believable(sid) >= want else "page cap")


# Every search is spread over the prices up to --reach instead of taking only the cheapest listings: a market's
# cheapest 250 lots are all desert parcels or village plots at a few thousand dollars, and land at $100,000-$200,000
# is still cheap. The range is cut into equal price slices and each slice gives an equal share of the listings
# wanted, cheapest first within the slice; what a thin slice can't give, the next ones make up. A market with no
# more listings under --reach than the search wants is read straight through instead.
REACH_DEFAULT = 200_000
SLICES_MOST, SLICE_SHARE = 20, 12  # at most 20 slices, and few enough that each one's share is 12 listings or more


def slice_count(want):
    return max(1, min(SLICES_MOST, want // SLICE_SHARE))


def price_slices(n, reach):
    """[(lowest, highest price in USD), ...]: n equal slices covering 0..reach."""
    return [(reach * i // n, reach * (i + 1) // n - 1) for i in range(n)]


def slice_target(store, sid, want, i, n):
    """Believable listings the search should have once slice i of n is done: the slice's own share on top of what
    the search has (a page holds more than a share, and that surplus mustn't let the next slices be skipped), or
    more when earlier slices fell short."""
    return max(store.believable(sid) + math.ceil(want / n), math.ceil(want * (i + 1) / n))


def crawl_sliced(store, sid, a, kind, url_for, load, per_page, max_pages=20, currency="USD", floor=0,
                 most_slices=SLICES_MOST):
    """One search, spread over the price slices up to --reach.
    url_for(band, p) = the URL of page p of the listings priced within band = (lowest, highest), in the site's
    currency, cheapest first. load(url, band, p) fetches and parses it: (listings, the site's result count for the
    band or None, how many results the page held before any were filtered out), or None when the fetch failed or the
    page wasn't a results page (load reports that itself). floor = the site's lowest price worth searching, in its
    currency; most_slices = fewer, wider slices for a site that allows few requests. A stopped run resumes at the
    slice it was on."""
    want, cap = search_limits(sid, a, kind)
    reach = getattr(a, "reach", REACH_DEFAULT)
    rate = 1 if currency == "USD" else ((getattr(store, "rates", None) or {}).get(currency) or 1)
    tally = store.searches.get(sid) or {}
    if tally.get("stop") == "end of results":
        return 0  # finished on an earlier run that this one resumes
    total_new, fetched, cur = 0, 0, tally.get("cursor")
    if cur and cur[0] >= cur[1]:
        return 0  # every slice was done on an earlier run
    if not cur:  # first, the whole range: how many listings it holds decides between slices and reading it through
        whole = (floor, max(floor, int(reach * rate) - 1))
        url = url_for(whole, 1)
        res = load(url, whole, 1)
        fetched += 1
        if res is None:
            store.stop(sid, "fetch failed")
            return 0
        recs, total, raw = res
        cur = [0, 1 if total is not None and total <= want else min(most_slices, slice_count(want))]
        if cur[1] == 1 and url not in store.done:
            if recs:
                total_new += store.page(sid, url, recs)
            if total <= per_page or not raw:  # and that one page was all of it
                cur[0] = 1
        store.note(sid, cur, total)
    start, n = cur
    slices = price_slices(n, reach)
    # the page cap is shared out between the slices (two pages each at least), so a site where few listings on a
    # page are believable can't spend it all on the cheap slices and never reach the dear ones. A cap too small to
    # share (--test's two pages) is simply the most pages the search fetches
    quick = cap < n
    allowance = max(2, cap // n)
    capped = False
    for i in range(start, n):
        band = (max(int(slices[i][0] * rate), floor), int((slices[i][1] + 1) * rate) - 1)
        target, seen = (want if n == 1 else slice_target(store, sid, want, i, n)), set()
        for p in range(1, max_pages + 1) if band[1] >= band[0] else ():
            if STOP.is_set():
                return total_new
            if store.believable(sid) >= target:
                break
            if n == 1 or quick:
                if fetched >= cap:
                    store.stop(sid, "page cap")
                    return total_new
            elif p > allowance:
                capped = True  # this slice has had its pages: on to the next
                break
            url = url_for(band, p)
            if url in store.done:
                continue
            res = load(url, band, p)
            fetched += 1
            if res is None:
                store.stop(sid, "fetch failed")
                return total_new
            recs, total, raw = res
            urls = {r["url"] for r in recs}
            if not raw or (recs and urls <= seen):  # empty, or the site repeats its last page past the end
                store.mark(url)
                break
            seen |= urls
            total_new += store.page(sid, url, recs)  # recs may be empty: a page of results that were all filtered out
            if total is not None and p * per_page >= total:
                break
        store.note(sid, [i + 1, n])
    store.stop(sid, "enough listings" if store.believable(sid) >= want else "page cap" if capped else "price reached")
    return total_new


def band_label(band):
    return "%s-%s" % (format(band[0], ","), format(band[1] + 1, ","))


def html_loader(fetch, src, key, kind, parse, ready=None):
    """load() for crawl_sliced on a site whose results are parsed from the page's HTML: parse(html, key, kind) gives
    the listings, or (listings, result count); None instead of the listings = not a results page."""
    def load(url, band, p):
        fetch.label = "%s %s  %s page %d  (%s)" % (key, kind, band_label(band), p, src)
        html = fetch.get(url, ready=ready) if ready else fetch.get(url)
        if not html:
            return None
        got = parse(html, key, kind)
        recs, total = got if isinstance(got, tuple) else (got, None)
        if recs is None:
            log("%s %s %s page %d: no listing data on the page (blocked?), skipping the rest" % (src, key, band_label(band), p))
            note_block(src, "no data", url, page_title(html), via_of(fetch))
            return None
        return recs, total, len(recs)
    return load


def try_search(store, sid, crawl):
    """crawl(), one search of a site that has a thread to itself: how many new listings it found. A page that breaks its
    parser ends that search, not the site's others (run_pool() does the same for the Chrome sites), and a rerun retries it."""
    try:
        return crawl()
    except Exception as e:
        log("%s failed: %s" % (sid, str(e)[:120]))
        store.stop(sid, "fetch failed")
        return 0


def crawl_search(fetch, store, src, key, a, url_for, parse, kind="land"):
    """Page through one cheapest-first search. url_for(key, p, kind) gives the page URL; parse(html, key, kind)
    returns a list of records, or None when the page isn't a results page at all (a bot check or an error page):
    that page is left unmarked so a rerun retries it."""
    sid, total_new, seen = search_id(src, key, kind), 0, set()
    for p in search_pages(store, sid, a, kind=kind):
        url = url_for(key, p, kind)
        if url in store.done:
            continue
        fetch.label = "%s %s  page %d  (%s)" % (key, kind, p, src)
        html = fetch.get(url)
        if not html:
            store.stop(sid, "fetch failed")
            break
        recs = parse(html, key, kind)
        if recs is None:
            log("%s %s page %d: no results data on the page (blocked?), skipping the rest" % (src, key, p))
            note_block(src, "no data", url, page_title(html), via_of(fetch))
            store.stop(sid, "fetch failed")
            break
        urls = {r["url"] for r in recs if r.get("url")}
        if not recs or urls <= seen:  # empty, or the site repeats its last page past the end
            store.mark(url)
            store.stop(sid, "end of results")
            break
        seen |= urls
        total_new += store.page(sid, url, recs)
    return total_new
