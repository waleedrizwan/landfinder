from landfinder.listings.check import finalize
from landfinder.text import acres_from_text


def test_fractional_acre_kijiji_title(rates):
    rec = {"source": "kijiji", "title": "1/4 acre lot", "description": "", "price": 40000,
           "currency": "CAD", "acres": 0.25}
    finalize(rec, rates)
    assert rec["acres"] == 0.25


def test_fractional_acre_text():
    assert acres_from_text("1/4 acre lot") == 0.25
    assert acres_from_text("3/4 acre") == 0.75
    assert acres_from_text("1 1/2 acres") == 1.5
