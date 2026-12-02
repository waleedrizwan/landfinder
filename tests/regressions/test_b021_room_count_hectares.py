from landfinder.sources.mercadolibre import meli_acres
from landfinder.text import ACRE_M2


def test_room_count_not_read_as_hectares():
    assert meli_acres("161 m² cubiertos | 3 habitaciones") is None
    assert meli_acres("2 hab") is None


def test_total_area_still_wins_over_rooms():
    got = meli_acres("161 m² cubiertos | 3 habitaciones | 1.000 m² totales")
    assert abs(got - 1000 / ACRE_M2) < 1e-6
