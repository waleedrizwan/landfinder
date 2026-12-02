from landfinder.sources.mercadolibre import meli_acres


def test_bedrooms_before_lot_not_read_as_hectares():
    assert meli_acres("3 habitaciones | 2 baños") is None
