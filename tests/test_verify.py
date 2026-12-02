"""Re-checking the cheapest listings against their own pages."""
import json
from types import SimpleNamespace

import pytest

from landfinder.listings import verify
from landfinder.listings.store import Store


@pytest.mark.parametrize("description, price", [("Nice lot", 5000), ("Only $2,700 cash ...", 2700)])
def test_a_landwatch_page_that_wont_load_changes_nothing(workdir, monkeypatch, description, price):
    """The ad is gone, blocked or timed out. Saving it would stamp it as seen now, which keeps a dead listing on the site,
    and as verified, so a blocked one would never be tried again."""
    asked = []

    class DeadBrowser:
        def __init__(self, *a, **k):
            pass

        def get(self, url, **k):
            asked.append(url)

        def close(self):
            pass

    monkeypatch.setattr(verify, "Browser", DeadBrowser)
    monkeypatch.setattr(verify, "Plain", lambda **k: None)
    store = Store()
    rec = {"source": "landwatch", "country": "US", "region": "Texas", "title": "10 acres", "description": description,
           "price": price, "currency": "USD", "acres": 10.0, "lat": 30.0, "lon": -97.0,
           "url": "https://www.landwatch.com/acres-for-sale/pid/1", "scraped_at": "2026-10-01T00:00:00"}  # from an earlier run
    with open(store.path, "w") as f:
        f.write(json.dumps(rec) + "\n")
    a = SimpleNamespace(sources="landwatch", delay=0, workers=1, headless=True, load_all=False)
    verify.verify_cheapest(store, a, n=60, rounds=1)
    assert asked == [rec["url"]]
    latest = store.all()[0]
    assert latest["scraped_at"] == rec["scraped_at"] and not latest.get("verified_at")
