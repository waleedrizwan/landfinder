import pytest
from landfinder.sources.mercadolibre import meli_acres
from landfinder.text import ACRE_M2


def test_bedrooms_not_hectares():
    assert meli_acres("2 habitaciones") is None


def test_real_lot_found_after_bedrooms():
    got = meli_acres("3 hab | 500 m² totales")
    assert got == pytest.approx(500 / ACRE_M2)
