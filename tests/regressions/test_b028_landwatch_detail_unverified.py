import json
import types

from landfinder.listings.store import Store
from landfinder.listings.verify import verify_cheapest
from landfinder.listings import verify


class BlockedBrowser:
    """LandWatch blocks the verify browser: every get() returns None."""
    def __init__(self, *a, **k):
        pass

    def get(self, url, **k):
        return None

    def close(self):
        pass


def test_landwatch_unfetchable_detail_page_stays_unverified(workdir, monkeypatch):
    monkeypatch.setattr(verify, "Browser", BlockedBrowser)
    monkeypatch.setattr(verify, "Plain", lambda **k: None)
    store = Store()
    url = "https://www.landwatch.com/acres-for-sale/pid/28"
    rec = {"source": "landwatch", "country": "US", "region": "Texas", "title": "10 acres",
           "description": "Only $2,700 cash ...", "price": 2700, "currency": "USD", "acres": 10.0,
           "lat": 30.0, "lon": -97.0, "url": url, "scraped_at": "2026-10-01T00:00:00"}
    with open(store.path, "w") as f:
        f.write(json.dumps(rec) + "\n")
    a = types.SimpleNamespace(sources="landwatch", delay=0, workers=1, headless=True, load_all=False)
    verify_cheapest(store, a, n=60, rounds=1)
    latest = [r for r in store.all() if r["url"] == url][-1]
    assert not latest.get("verified_at"), "failed fetch must not stamp verified_at"
