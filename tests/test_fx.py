"""Exchange rates and conversion to US dollars."""
from types import SimpleNamespace

import pytest
import requests

from landfinder.listings.fx import load_fx, to_usd


def test_to_usd(rates):
    assert to_usd(100, "USD", rates) == 100
    assert to_usd(140, "CAD", rates) == pytest.approx(100)
    assert to_usd(7_500_000, "pyg", rates) == pytest.approx(1000)  # currency code is case-insensitive
    assert to_usd(50, None, rates) == 50  # no currency means USD


def test_to_usd_unknown_or_missing(rates):
    assert to_usd(100, "XYZ", rates) is None
    assert to_usd(None, "USD", rates) is None
    assert to_usd(float("nan"), "USD", rates) is None
    assert to_usd(float("inf"), "USD", rates) is None


def test_a_corrupt_rates_file_is_fetched_again(workdir, monkeypatch):
    # left half-written by a run that was killed
    (workdir / "data" / "fx.json").write_text('{"date": "2020-01-01", "rates": {"USD": 1.0, "EU')
    monkeypatch.setattr(requests, "get", lambda *a, **k: SimpleNamespace(json=lambda: {"rates": {"USD": 1.0, "EUR": 0.9}}))
    assert load_fx()["EUR"] == 0.9
