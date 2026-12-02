"""One row per parcel: reposts and copies are merged, different parcels aren't."""
import csv, json, re

import pytest

from landfinder.listings.duplicates import collapse_similar, same_title
from landfinder.output.report import build_outputs
from conftest import URL, FakeStore


def kept(workdir, recs):
    """The URLs left in results.csv once the outputs are built from recs."""
    build_outputs(FakeStore(recs), english=False)
    with open(workdir / "results.csv", newline="") as f:
        return {r["url"] for r in csv.DictReader(f)}


def test_listings_without_a_real_title_stay_apart(workdir):
    recs = [{"source": "landwatch", "country": "US", "region": "Texas", "title": title, "description": "", "price": 5000,
             "currency": "USD", "acres": 2.0, "url": "https://www.landwatch.com/lot/%d" % i, "scraped_at": "2026-10-01T00:00:00"}
            for i, title in enumerate(("•", "-", ""))]
    assert kept(workdir, recs) == {r["url"] for r in recs}


def test_a_generic_title_in_two_places_is_two_parcels(workdir):
    recs = [{"source": "inmuebles24", "country": "MX", "region": region, "title": "Terreno en venta", "price": 100000,
             "currency": "MXN", "acres": 0.25, "url": "https://example.com/" + region, "scraped_at": "2026-10-01T00:00:00"}
            for region in ("Tulum", "Oaxaca")]
    assert kept(workdir, recs) == {r["url"] for r in recs}


@pytest.mark.parametrize("rec, old, new", [
    ({"source": "kijiji", "country": "CA", "region": "Ontario", "title": "Nice lot near lake", "price": 5000, "currency": "CAD",
      "acres": 2.0}, "2026-10-01T00:00:00", "2026-10-10T00:00:00"),
    ({"source": "landwatch", "country": "US", "region": "NM", "title": "Lot (PID 123) Old Port Road", "price": 50000,
      "currency": "USD", "acres": 5.0}, "2026-11-01T10:00:00", "2026-11-08T10:00:00"),
])
def test_a_repost_stands_for_the_old_ad_it_replaces(workdir, rec, old, new):
    """The old ad was last seen over 3 days before the newest scrape, so if it won the site would show neither."""
    recs = [dict(rec, description="", url="https://example.com/old", scraped_at=old),
            dict(rec, description="", url="https://example.com/new", scraped_at=new),
            dict(rec, description="", url="https://example.com/other", scraped_at=new, title="Different parcel", price=90000)]
    build_outputs(FakeStore(recs), english=False)
    with open(workdir / "site" / "data.json") as f:
        assert {row[URL] for row in json.load(f)["rows"]} == {"https://example.com/new", "https://example.com/other"}


def test_same_title():
    cut = "Lot (PID 70257423) Old Port Medway Road Beach Meadows, Nova Scot"
    full = "(PID 70257423) Old Port Medway Road Beach Meadows, Nova Scotia"
    norm = lambda s: re.sub(r"[^a-z0-9]", "", re.sub(r"^\s*lot\b", "", s.lower()))
    assert same_title(norm(cut), cut, norm(full), full, "kijiji")
    assert same_title(norm(full), full, norm(cut), cut, "kijiji")
    # a short generic title is not a cut-off copy of a longer, different one
    short, other = "$45,000 - Residential Lot for sale", "$45,000 - Residential Lot for sale in St-Joachim"
    assert not same_title(norm(short), short, norm(other), other, "kijiji")
    # the 64-character cut-off is a Kijiji thing only
    assert not same_title(norm(cut), cut, norm(full), full, "properstar")
    assert same_title("abc", "ABC", "abc", "abc", "properstar")


def test_collapse_folds_realtor_and_kijiji_by_mls_number():
    # Kijiji's REALTOR.ca feed writes the lot under the seller's title; REALTOR.ca gives its address. Same MLS number: one parcel.
    kijiji = {"source": "kijiji", "country": "CA", "price_usd": 2143.0, "title": "Affordable building lot in Sydney Mines!",
              "region": "Sydney Mines, NS, B1V3C8", "description": "Great lot, close to amenities. (id:24493) MLS# 202627276",
              "acres": None, "lat": None, "lon": None, "flags": []}
    realtor = {"source": "realtor", "country": "CA", "price_usd": 2143.0, "title": "Lot 276 Yorke Street",
               "region": "Sydney Mines, NS, B1V3C8", "description": "Vacant Land | 0.0534 ac|under 1/2 acre | MLS® 202627276",
               "acres": 0.0534, "lat": 46.23, "lon": -60.21, "flags": []}
    other = {"source": "realtor", "country": "CA", "price_usd": 2143.0, "title": "Lot 277 Yorke Street",
             "region": "Sydney Mines, NS, B1V3C8", "description": "Vacant Land | 0.0534 ac | MLS® 202627277",
             "acres": 0.0534, "lat": 46.24, "lon": -60.22, "flags": []}
    out = collapse_similar([kijiji, realtor, other])
    assert [r["title"] for r in out] == ["Lot 276 Yorke Street", "Lot 277 Yorke Street"]  # the fuller REALTOR.ca record stands for both
    assert out[0]["similar"] == 1 and out[1]["similar"] == 0
