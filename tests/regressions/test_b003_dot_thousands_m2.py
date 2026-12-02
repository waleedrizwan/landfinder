import pytest

from landfinder.text import ACRE_M2, acres_from_text


@pytest.mark.parametrize("text, m2", [
    ("Terreno 1.500 m2 en venta", 1500),
    ("10.000 m2", 10000),
    ("1.250 m²", 1250),
])
def test_dot_thousands_separator_in_square_metres(text, m2):
    assert acres_from_text(text) == pytest.approx(m2 / ACRE_M2)
