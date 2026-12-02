from landfinder.listings.check import finalize
from landfinder.text import acres_from_text


def test_fraction_acre_text():
    assert acres_from_text("1/2 acre lot") == 0.5
    assert acres_from_text("3/4 acre") == 0.75


def test_kijiji_finalize_fractional_acre(rates):
    rec = {"source": "kijiji", "title": "1/2 acre lot near lake", "description": "",
           "price": 50000, "currency": "USD", "acres": 0.5}
    finalize(rec, rates)
    assert rec["acres"] == 0.5
