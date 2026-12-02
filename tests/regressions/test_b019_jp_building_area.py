import pytest

from landfinder.sources.ieichiba import jp_acres
from landfinder.text import ACRE_M2


def test_jp_acres_building_area_before_land_area():
    # the land area (200 m2), not the building's floor area (80 m2)
    acres = jp_acres("建物面積：80㎡ 土地面積：200㎡")
    assert acres == pytest.approx(200 / ACRE_M2, rel=1e-3)
