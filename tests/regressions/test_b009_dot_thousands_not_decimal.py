import pytest

from landfinder.text import ACRE_M2, acres_from_text


@pytest.mark.parametrize("text, m2", [
    ("Terreno 1.250 m²", 1250),
    ("12.500 m2", 12500),
])
def test_dot_thousands_m2_is_not_read_as_decimal(text, m2):
    # '1.250 m²' is 1,250 m² (about 0.309 acres), not 1.25 m² (0.0003 acres)
    assert acres_from_text(text) == pytest.approx(m2 / ACRE_M2)
