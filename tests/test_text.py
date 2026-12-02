"""Numbers and land areas read out of text."""
import pytest

from landfinder.text import ACRE_M2, acres_from_text, num


@pytest.mark.parametrize("raw, expected", [
    ("1,250", 1250.0), (" 3.5 ", 3.5), (42, 42.0), ("abc", None), (None, None), ("", None),
    ("nan", None), ("inf", None), ("1e400", None), (float("nan"), None),  # NaN in data.json would break the whole site
])
def test_num(raw, expected):
    assert num(raw) == expected


@pytest.mark.parametrize("text, acres", [
    ("320 acres of ranch land", 320.0),
    ("Beautiful 1.5 acre lot", 1.5),
    (".75 acres", 0.75),
    ("12.5 ha near the river", 12.5 * 2.4710538),
    ("2 hectares", 2 * 2.4710538),
    ("9,000 sq ft corner lot", 9000 / 43560.0),
    ("632 m² plot", 632 / ACRE_M2),
    ("Terrain de 800 m2", 800 / ACRE_M2),
    # decimal comma: "5,62 ha" is 5.62 hectares, and a French/Spanish "1,140" is 1.14
    ("5,62 ha", 5.62 * 2.4710538),
    ("Terrain à vendre de 1,140 hectare", 1.14 * 2.4710538),
    # but an English thousands separator stays a thousands separator
    ("1,140 hectares of farmland", 1140 * 2.4710538),
    # and "1,000 acres" is a thousand even next to a French or Spanish word, or one that looks like it ("LA")
    ("Terre à vendre, 1,000 acres", 1000),
    ("Land 2,500 acres near Baton Rouge, LA", 2500),
    ("Ranch near La Junta, CO - 2,500 acres", 2500),
    ("Rolling terrain, 1,500 acres ranch", 1500),
    ("1,250 acres terrain", 1250),
    # fractions
    ("1/4 acre lot", 0.25), ("1/2 acre lot", 0.5), ("3/4 acre", 0.75), ("1 1/2 acres", 1.5), ("2 1/2 acres", 2.5),
])
def test_acres_from_text(text, acres):
    assert acres_from_text(text) == pytest.approx(acres)


@pytest.mark.parametrize("text, m2", [  # a dot groups thousands in m²: no plot is 1.25 m²
    ("1.250 m²", 1250), ("10.000 m2", 10000), ("12.500 m2", 12500),
    ("Terreno 1.250 m²", 1250), ("Terreno de 1.250 m²", 1250), ("Terreno de 1.250 m² com água", 1250),
    ("Terreno 1.500 m2 en venta", 1500), ("parcela 20.000 m2 en venta", 20000), ("12.000 m2 terreno", 12000),
    ("Terreno edificabile 3.500 m2", 3500), ("Terreno 12.500 m2 à vendre", 12500), ("Terrain 1.250,00 m²", 1250),
])
def test_dot_thousands_in_square_metres(text, m2):
    assert acres_from_text(text) == pytest.approx(m2 / ACRE_M2)


@pytest.mark.parametrize("text", [None, "", "Lot for sale, great views", "0 acres"])
def test_acres_from_text_none(text):
    assert acres_from_text(text) is None
