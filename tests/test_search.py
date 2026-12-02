"""A search is spread over price slices up to --reach, an equal share of listings from each, so a state's results aren't
only its cheapest desert parcels; --more takes a place further; and a blocked page is never the end of the results."""
import json, re
from collections import Counter
from types import SimpleNamespace

import pytest
import requests

from landfinder import paths
from landfinder.listings.store import Store
from landfinder.monitor import STOP
from landfinder.scrape import delta
from landfinder.scrape.search import (MORE_DEFAULT, crawl_sliced, parse_more, price_slices, search_id, search_limits, search_pages,
                                      slice_count)
from landfinder.sources import zillow
from landfinder.sources.ieichiba import IEICHIBA_BANDS, crawl_ieichiba
from landfinder.sources.kijiji import crawl_kijiji
from landfinder.sources.landwatch import crawl_landwatch_one, landwatch_url
from landfinder.sources.mercadolibre import crawl_meli
from landfinder.sources.olx import crawl_olx
from landfinder.sources.zillow import crawl_zillow, crawl_zillow_one, zillow_url
from conftest import RATES


class FakeLandWatch:
    """A state with one lot at each price in `prices`. Like the real site: a search holding over 500 results answers
    with a sample of 500 spread over its whole price range, pages past the end are empty, and an empty search is
    padded with listings from outside it."""
    label = ""

    def __init__(self, prices):
        self.prices, self.urls = sorted(prices), []

    def get(self, url, ready=None, **kw):
        self.urls.append(url)
        m = re.search(r"price-(\d+)-(\d+)/", url)
        lo, hi = (int(m.group(1)), int(m.group(2))) if m else (0, 10 ** 12)
        p = int((re.search(r"/page-(\d+)", url) or [0, 1])[1])
        hits = [x for x in self.prices if lo <= x <= hi]
        shown = hits if len(hits) <= 500 else hits[::len(hits) // 500 + 1][:500]
        page = shown[(p - 1) * 25:p * 25] if hits else self.prices[:20]
        cards = "".join('<div data-qa-placard="1"><a href="/kern-county-california-land-for-sale/pid/%d">x</a>'
                        '<span>$%s</span><span>%d acres</span><span>Mojave, CA, 93501</span></div>' % (x, format(x, ","), 5)
                        for x in page)
        return "<html><body><h2>%s Listings</h2>%s</body></html>" % (format(len(hits), ","), cards)


def args(**kw):
    return SimpleNamespace(**dict(dict(listings=250, house_listings=60, pages=30, more={}, reach=200000), **kw))


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "DATA", str(tmp_path))
    s = Store()
    s.rates = dict(RATES)
    return s


def prices_of(store):
    return sorted(r["price"] for r in store.all())


def per_slice(prices, width=10000, n=20):
    return [sum(1 for x in prices if i * width <= x < (i + 1) * width) for i in range(n)]


def test_price_slices():
    assert slice_count(250) == 20 and slice_count(2000) == 20  # never more than 20
    assert slice_count(60) == 5 and slice_count(5) == 1
    assert price_slices(20, 200000)[:2] == [(0, 9999), (10000, 19999)]
    assert price_slices(20, 200000)[-1] == (190000, 199999)
    assert price_slices(5, 200000) == [(0, 39999), (40000, 79999), (80000, 119999), (120000, 159999), (160000, 199999)]


def test_landwatch_url_shapes():
    assert landwatch_url("california") == "https://www.landwatch.com/california-land-for-sale/sort-price-low-high"
    assert landwatch_url("california", "land", (10000, 19999), 3).endswith(
        "/california-land-for-sale/price-10000-19999/sort-price-low-high/page-3")
    assert landwatch_url("texas", "houses", (0, 39999)).endswith(
        "/texas-land-for-sale/homes/price-0-39999/sort-price-low-high")


def test_landwatch_state_is_covered_up_to_the_reach_not_just_its_cheapest(store):
    site = FakeLandWatch(range(1000, 1_000_000, 20))  # 500 lots in every $10,000, far past the reach
    crawl_landwatch_one(site, store, "california", args())
    got = prices_of(store)
    assert all(n >= 12 for n in per_slice(got)), per_slice(got)  # every $10,000 slice up to $200,000 has its share
    assert max(got) < 200000 and len(got) >= 250
    s = store.searches["landwatch california"]
    assert s["stop"] == "enough listings"
    assert s["total"] == sum(1 for x in site.prices if x < 200000)  # what the site has up to the reach


def test_landwatch_more_listings_for_a_boosted_state(store):
    site = FakeLandWatch(range(1000, 1_000_000, 20))
    crawl_landwatch_one(site, store, "california", args(more={"california": 2000}))
    got = prices_of(store)
    assert len(got) >= 2000 and all(n >= 100 for n in per_slice(got)), per_slice(got)


def test_landwatch_thin_slices_pass_their_share_up(store):
    site = FakeLandWatch(list(range(150000, 200000, 50)))  # nothing under $150,000
    crawl_landwatch_one(site, store, "ohio", args())
    got = prices_of(store)
    assert len(got) >= 250 and min(got) >= 150000
    assert len({r["url"] for r in store.all()}) == len(got)  # nothing kept from an empty slice's padding


def test_landwatch_state_with_few_lots_stops_at_the_reach(store):
    site = FakeLandWatch([3000, 9000, 150000, 4000000])
    crawl_landwatch_one(site, store, "rhode-island", args())
    assert prices_of(store) == [3000, 9000, 150000]
    assert store.searches["landwatch rhode-island"]["stop"] == "price reached"
    assert len(site.urls) == 1  # so few that the whole range is one page: no slices


def test_landwatch_houses_use_fewer_wider_slices(store):
    site = FakeLandWatch(range(1000, 1_000_000, 20))
    crawl_landwatch_one(site, store, "ohio", args(), kind="houses")
    got = prices_of(store)
    assert all("/homes/" in u for u in site.urls) and len(site.urls) <= 13
    assert all(n >= 12 for n in per_slice(got, 40000, 5))


def test_landwatch_reach_option(store):
    site = FakeLandWatch(range(1000, 1_000_000, 20))
    crawl_landwatch_one(site, store, "ohio", args(reach=400000))
    got = prices_of(store)
    assert all(n >= 12 for n in per_slice(got, 20000, 20)) and max(got) > 380000


def test_landwatch_resumes_where_it_stopped(store):
    site = FakeLandWatch(range(1000, 1_000_000, 20))
    real_get, calls = site.get, []

    def get(url, **kw):
        calls.append(url)
        if len(calls) == 8:
            STOP.set()  # the user stops the run
        return real_get(url, **kw)
    site.get = get
    try:
        crawl_landwatch_one(site, store, "california", args())
    finally:
        STOP.clear()
    assert store.searches["landwatch california"]["stop"] is None
    site.get, first = real_get, list(site.urls)
    store2 = Store()  # a new run, reading what the stopped one saved
    store2.rates = dict(RATES)
    crawl_landwatch_one(site, store2, "california", args())
    assert not set(site.urls[len(first):]) & set(first)  # no page is fetched twice, not even the count
    assert all(n >= 12 for n in per_slice(sorted(r["price"] for r in store2.all())))


class FakeZillow:
    """One lot at each price in `prices`; pages of 41, cheapest first, the last page repeated past the end."""
    label = ""

    def __init__(self, prices):
        self.prices, self.calls = sorted(prices), []

    def get(self, url):
        q = requests.utils.unquote(url)
        lo = int(re.search(r'"min":(\d+)', q).group(1))
        hi = int((re.search(r'"max":(\d+)', q) or [0, 10 ** 12])[1])
        p = int((re.search(r'"currentPage":(\d+)', q) or [0, 1])[1])
        self.calls.append((lo, hi, p))
        hits = [x for x in self.prices if lo <= x <= hi]
        page = hits[(p - 1) * 41:p * 41] or hits[-41:]
        return '{"totalResultCount":%d} %s' % (len(hits), " ".join(map(str, page)))


@pytest.fixture
def zillow_parse(monkeypatch):
    def parse(html, state, kind="land"):
        return [{"source": "zillow", "country": "US", "region": "CA", "title": "lot", "description": "", "currency": "USD",
                 "price": float(x), "acres": 1.0, "lat": None, "lon": None,
                 "url": "https://www.zillow.com/homedetails/%s" % x} for x in html.split("} ")[1].split()]
    monkeypatch.setattr(zillow, "parse_zillow", parse)


def test_zillow_url_price_range():
    q = requests.utils.unquote(zillow_url("california", 2, floor=10000, ceil=19999))
    assert '"price":{"min":10000,"max":19999}' in q and "/ca/land/2_p/" in q
    assert '"price":{"min":1000}' in requests.utils.unquote(zillow_url("california", 1))


def test_zillow_state_is_covered_up_to_the_reach(store, zillow_parse):
    site = FakeZillow(range(500, 1_000_000, 20))
    crawl_zillow_one(site, store, "california", args())
    got = prices_of(store)
    assert all(n >= 12 for n in per_slice(got)), per_slice(got)
    assert min(got) >= 1000 and max(got) < 200000  # nothing under Zillow's $1,000 placeholder floor
    assert store.searches["zillow california"]["stop"] == "enough listings"
    assert len(site.calls) == 21  # a look at the whole range, then one page of 41 gives each slice its share


def test_zillow_boosted_state_takes_several_pages_a_slice(store, zillow_parse):
    site = FakeZillow(range(500, 1_000_000, 20))
    crawl_zillow_one(site, store, "california", args(more={"california": 2000}))
    assert all(n >= 100 for n in per_slice(prices_of(store)))


def test_zillow_state_with_few_lots_stops_at_the_reach(store, zillow_parse):
    site = FakeZillow([3000, 9000, 150000, 4000000])
    crawl_zillow_one(site, store, "rhode-island", args())
    assert prices_of(store) == [3000, 9000, 150000]
    assert store.searches["zillow rhode-island"]["stop"] == "price reached"
    assert len(site.calls) == 1  # so few that the whole range is one page: no slices
    crawl_zillow_one(site, store, "rhode-island", args())
    assert len(site.calls) == 1  # and a rerun has nothing left to do


def test_small_market_is_read_straight_through_cheapest_first(store):
    site = FakeLandWatch(range(1000, 181000, 1000))  # 180 lots under the reach: fewer than the 250 wanted
    crawl_landwatch_one(site, store, "vermont", args())
    assert prices_of(store) == list(range(1000, 181000, 1000))
    assert len(site.urls) == 8 and all("price-0-199999" in u for u in site.urls)  # 180 lots, 25 a page
    assert store.searches["landwatch vermont"]["stop"] == "price reached"


def test_slices_are_in_the_sites_currency(store):
    """A site whose price filter is in Canadian dollars gets its slices converted (1.4 CAD per USD in the test rates)."""
    bands = []

    def load(url, band, p):
        bands.append(band)
        return [{"source": "kijiji", "country": "CA", "region": "NS", "title": "lot", "description": "5 acres",
                 "price": float(band[0] + k), "currency": "CAD", "acres": 5.0, "lat": None, "lon": None,
                 "url": "https://www.kijiji.ca/v/%d-%d" % (band[0], k)} for k in range(40)], 5000, 40
    crawl_sliced(store, "kijiji nova-scotia", args(), "land", lambda band, p: "https://x/%d-%d/%d" % (band + (p,)),
                 load, 40, currency="CAD", floor=1400)
    assert bands[0] == (1400, 279999)  # the whole range: the floor up to $200,000
    bands = list(dict.fromkeys(bands[1:]))
    assert bands[0] == (1400, 13999) and bands[1] == (14000, 27999) and bands[-1] == (266000, 279999)
    assert len(bands) == 20


def test_page_cap_is_shared_out_so_the_dear_slices_are_reached(store):
    """A site where hardly any listing on a page is believable: the cheap slices can't use up every page."""
    bands = []

    def load(url, band, p):
        bands.append(band)
        # no land area and a price repeated on every listing of the page: one believable listing a page at most
        return [{"source": "olx", "country": "PL", "region": "PL", "title": "lot %d" % k, "description": "",
                 "price": None if k else float(band[0] + p), "currency": "USD", "acres": 5.0, "lat": None, "lon": None,
                 "url": "https://x/%d-%d-%d" % (band[0], p, k)} for k in range(40)], 100000, 40
    crawl_sliced(store, "olx poland", args(), "land", lambda band, p: "https://x/%d-%d/%d" % (band + (p,)), load, 40)
    per_band = Counter(bands[1:])
    assert len(per_band) == 20 and set(per_band.values()) == {2}  # 30 pages -> two for each of the 20 slices
    assert store.searches["olx poland"]["stop"] == "page cap"


# ---- --more: places searched deeper than --listings (California by default)

def test_parse_more():
    assert parse_more("california=2000, Texas=1000") == {"california": 2000, "texas": 1000}
    assert parse_more("") == {}
    assert parse_more(MORE_DEFAULT)["california"] >= 1000
    with pytest.raises(ValueError):
        parse_more("california")


def test_limits_scale_for_a_boosted_place_on_every_site():
    a = args(more={"california": 2000})
    assert search_limits("landwatch california", a) == (2000, 240)
    assert search_limits("zillow california", a) == (2000, 240)
    assert search_limits("landwatch california houses", a, "houses") == (480, 240)


def test_other_places_keep_the_defaults():
    a = args(more={"california": 2000})
    assert search_limits("landwatch texas", a) == (250, 30)
    assert search_limits("landwatch texas houses", a, "houses") == (60, 30)
    assert search_limits("landwatch california", args(more={})) == (250, 30)
    assert search_limits("landwatch california", SimpleNamespace(listings=250, house_listings=60, pages=30)) == (250, 30)


def test_a_boost_below_the_default_changes_nothing():
    assert search_limits("landwatch california", args(more={"california": 100})) == (250, 30)


def test_search_pages_goes_past_the_normal_page_cap(store):
    a = args(more={"california": 2000})
    assert len(list(search_pages(store, "landwatch california", a))) == 240
    assert len(list(search_pages(store, "landwatch nevada", a))) == 30


# ---- a page with no listing data is a block or a new layout, not the end of the results: it stays unmarked, so a rerun retries it

OLD_ARGS = SimpleNamespace(pages=5, listings=100, house_listings=100)  # without --reach or --more


@pytest.mark.parametrize("page", [
    "<html><body>Please verify you are human</body></html>",  # a bot check, served with HTTP 200
    '<html><script id="__NEXT_DATA__" type="application/json">{"props": {"pageProps": {}}}</script></html>',  # a new layout
])
def test_kijiji_page_without_listings_is_retried(store, page):
    crawl_kijiji(SimpleNamespace(get=lambda url: page), store, {"ontario": "k0l9004"}, OLD_ARGS)
    for s in (store, Store()):  # the rerun reads what the first run saved
        assert s.done == set() and s.searches[search_id("kijiji", "ontario", "land")]["stop"] == "fetch failed"


def test_zillow_page_without_a_results_list_is_retried_and_the_next_states_go_on(store):
    page = ('<script id="__NEXT_DATA__" type="application/json">{"props": {"pageProps": {"searchPageState": {"cat1": '
            '{"searchResults": {"listResults": null}}}}}}</script>')
    crawl_zillow(SimpleNamespace(get=lambda url: page), store, ["ohio", "texas"], OLD_ARGS)
    assert store.done == set() and [store.searches["zillow " + st]["stop"] for st in ("ohio", "texas")] == ["fetch failed"] * 2


def test_landwatch_bot_check_is_retried(store):
    page = "<html><head><title>Just a moment</title></head><body><p>Verifying you are human</p></body></html>"
    crawl_landwatch_one(SimpleNamespace(get=lambda url, **kw: page), store, "texas", OLD_ARGS)
    assert store.done == set() and store.searches["landwatch texas"]["stop"] == "fetch failed"


# ---- the sites fetched over plain HTTP run in one thread each: a page that breaks the parser ends that search, not the site's others

def next_data(data):
    return '<script id="__NEXT_DATA__" type="application/json">%s</script>' % json.dumps(data)


def kijiji_page(state):
    return next_data({"props": {"pageProps": {"__APOLLO_STATE__": state}}})


def zillow_results(results):
    return next_data({"props": {"pageProps": {"searchPageState": {"cat1": {"searchResults": {"listResults": results}}}}}}) + '"totalResultCount":1'


def meli_page(state):
    return "_n.ctx.r=" + json.dumps({"appProps": {"pageProps": {"initialState": state}}})


@pytest.mark.parametrize("crawl, searches, odd, good", [
    pytest.param(lambda f, s: crawl_kijiji(f, s, {"ontario": "l9004", "quebec": "l9001"}, args()), ["kijiji ontario", "kijiji quebec"],
                 kijiji_page(None),
                 kijiji_page({"ROOT_QUERY": {"searchResultsPageByUrl(1)": {"pagination": {"totalCount": 1}}},
                              "Listing:1": {"title": "5 acres", "url": "https://www.kijiji.ca/v/1", "price": {"type": "FIXED", "amount": 900000}}}),
                 id="kijiji"),
    pytest.param(lambda f, s: crawl_olx(f, s, ["poland", "romania"], args(), RATES), ["olx poland", "olx romania"],
                 "null",
                 json.dumps({"data": [{"url": "https://www.olx.pl/d/1", "title": "Plot", "params": [
                     {"key": "price", "value": {"type": "price", "value": 9000, "currency": "EUR"}}]}]}),
                 id="olx"),
    pytest.param(lambda f, s: crawl_meli(f, s, ["argentina", "mexico"], args(), RATES), ["mercadolibre argentina", "mercadolibre mexico"],
                 meli_page(None),
                 meli_page({"pagination": {"page_count": 1}, "results": [{"polycard": {
                     "metadata": {"url": "articulo.mercadolibre.com.ar/MLA-1"},
                     "components": [{"type": "price", "price": {"current_price": {"value": 9000, "currency": "USD"}}}]}}]}),
                 id="mercadolibre"),
    pytest.param(lambda f, s: crawl_zillow(f, s, ["ohio", "texas"], args()), ["zillow ohio", "zillow texas"],
                 zillow_results([None]),
                 zillow_results([{"unformattedPrice": 9000, "detailUrl": "/homedetails/1", "lotAreaString": "5 acres"}]),
                 id="zillow"),
    pytest.param(lambda f, s: crawl_ieichiba(f, s, args()), ["ieichiba " + band for band in IEICHIBA_BANDS],
                 '<a class="property__list-item"><p class="property__list-item-price">10万円</p></a>',  # a card without a link
                 '<a class="property__list-item" href="/project/P1"><p class="property__list-item-price">10万円</p></a>',
                 id="ieichiba"),
])
def test_a_page_that_breaks_the_parser_ends_only_its_own_search(store, crawl, searches, odd, good):
    pages = iter([odd])  # the first page asked for; then good ones (Ieichiba's searches end with an empty second page)
    crawl(SimpleNamespace(get=lambda url: next(pages, None) or ("<p></p>" if "/page/2" in url else good)), store)
    first, *rest = searches
    assert store.searches[first]["stop"] == "fetch failed" and store.searches[first]["listings"] == 0
    assert [store.searches[sid]["listings"] for sid in rest] == [1] * len(rest)


def test_the_newest_first_trial_also_goes_on_after_such_a_page(store, monkeypatch):
    monkeypatch.setattr(delta, "TRIAL", delta.DeltaTrial(store, args()))
    pages = iter([zillow_results([None])])
    good = zillow_results([{"unformattedPrice": 9000, "detailUrl": "/homedetails/1", "lotAreaString": "5 acres"}])
    delta.crawl_zillow_trial(SimpleNamespace(get=lambda url: next(pages, good)), store, ["ohio", "texas"], args())
    assert [row["search"] for row in delta.TRIAL.rows] == ["zillow texas"]  # Ohio's trial read failed...
    assert [store.searches["zillow " + st]["listings"] for st in ("ohio", "texas")] == [1, 1]  # ...and its real scrape still ran
