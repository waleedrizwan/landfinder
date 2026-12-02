import pytest
from landfinder.sources.ieichiba import jp_acres
from landfinder.text import ACRE_M2


def test_building_area_before_land_area_not_used_as_lot():
    acres = jp_acres("建物面積 80㎡ 土地面積 200㎡")
    assert acres == pytest.approx(200 / ACRE_M2, rel=1e-3)


def test_building_area_only_gives_no_lot():
    assert jp_acres("建物面積 80㎡ 築30年") is None
    assert jp_acres("延床面積 95㎡") is None
