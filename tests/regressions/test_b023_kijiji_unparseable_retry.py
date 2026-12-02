import types

from landfinder.listings.store import Store
from landfinder.scrape.search import search_id
from landfinder.sources.kijiji import crawl_kijiji


class LayoutChangedFetch:
    """HTTP 200 with a __NEXT_DATA__ script but no __APOLLO_STATE__ (Kijiji layout change)."""
    label = ""

    def get(self, url):
        return ('<html><script id="__NEXT_DATA__" type="application/json">'
                '{"props": {"pageProps": {}}}</script></html>')


def test_kijiji_unparseable_page_is_retried_on_rerun(workdir):
    a = types.SimpleNamespace(pages=5, listings=100, house_listings=100)
    store = Store()
    store.rates = {"USD": 1.0, "CAD": 1.4}
    crawl_kijiji(LayoutChangedFetch(), store, {"ontario": "k0l9004"}, a)
    sid = search_id("kijiji", "ontario", "land")
    assert store.searches[sid]["stop"] == "fetch failed"
    assert store.done == set()
    # a rerun must not treat the search as finished
    store2 = Store()
    assert (store2.searches.get(sid) or {}).get("stop") != "end of results"
    assert store2.done == set()
