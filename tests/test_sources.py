"""Per-source parsers, run against trimmed copies of real search pages (tests/fixtures/)."""
import json

import pytest

from landfinder.listings.places import town
from landfinder.scrape.search import MIN_PRICE
from landfinder.sources.homes import HOMES_PREFECTURES, homes_url, parse_homes
from landfinder.sources.ieichiba import jp_acres, yen
from landfinder.sources.kijiji import kijiji_acres, parse_kijiji
from landfinder.sources.landwatch import landwatch_full_description, parse_landwatch
from landfinder.sources.mercadolibre import meli_acres, parse_meli
from landfinder.sources.properstar import parse_properstar, properstar_url
from landfinder.sources.realtor import parse_realtor, realtor_acres
from landfinder.text import ACRE_M2
from conftest import fixture_html


def test_properstar():
    recs, total = parse_properstar(fixture_html("properstar_search.html"), "paraguay")
    assert total == 1249
    assert len(recs) == 3  # the 4th listing hides its price, so it is skipped
    first = recs[0]
    assert first["source"] == "properstar"
    assert first["country"] == "PY"
    assert first["region"] == "Itacurubí del Rosario"
    assert first["title"] == "LAND FOR SALE - ITACURUBI DEL ROSARIO / SAN PEDRO"
    assert (first["price"], first["currency"]) == (3450, "USD")
    assert first["acres"] == pytest.approx(452 / ACRE_M2)
    assert first["lat"] == pytest.approx(-24.533991)
    assert first["url"] == "https://www.properstar.com/listing/120489290"
    assert [(r["price"], r["currency"]) for r in recs[1:]] == [(33000000, "PYG"), (40000000, "PYG")]


def test_properstar_without_state():
    # (None, 0): a bot check or a new layout, which stops the search without marking the page done
    assert parse_properstar("<html><body>Just a moment...</body></html>", "chile") == (None, 0)
    assert parse_properstar("<script>window.__INITIAL_STATE__ = {\"x\": 1};</script>", "chile") == (None, 0)


def test_landwatch():
    recs, _ = parse_landwatch(fixture_html("landwatch_search.html"), "new-mexico")
    assert len(recs) == 4
    assert {r["kind"] for r in recs} == {"land"}
    r = recs[1]
    assert r["source"] == "landwatch"
    assert (r["country"], r["region"]) == ("US", "New Mexico")
    assert (r["price"], r["currency"], r["acres"]) == (749.0, "USD", 0.5)
    assert r["title"] == "La Susida Rd, Deming, NM, 88030, Luna County"
    assert r["url"] == "https://www.landwatch.com/luna-county-new-mexico-undeveloped-land-for-sale/pid/428586497"
    assert recs[0]["price"] == 47.0
    assert "$47/month" in recs[0]["description"]
    assert all(r["url"].startswith("https://www.landwatch.com/") and "/pid/" in r["url"] for r in recs)


def test_landwatch_empty_page():
    # no listing data at all: a bot check or an error page, not the end of the results (recs None, so the crawl
    # marks the page "fetch failed" and a rerun retries it)
    assert parse_landwatch("<html><body>No results</body></html>", "ohio") == (None, None)


def test_landwatch_full_description():
    d = landwatch_full_description(fixture_html("landwatch_detail.html"))
    assert d.startswith("With owner financing available for just $47/month")
    assert "Cash Price: $1,450" in d
    assert ",," not in d and "\r" not in d.replace("\r,", "")  # the ',,' paragraph separators are removed


def test_landwatch_full_description_missing():
    assert landwatch_full_description("<html></html>") is None


def test_kijiji():
    recs, _ = parse_kijiji(fixture_html("kijiji_search.html"), "nova-scotia")
    assert len(recs) == 6
    r = recs[1]
    assert r["source"] == "kijiji"
    assert r["country"] == "CA"
    assert (r["price"], r["currency"]) == (5000.0, "CAD")  # Kijiji amounts are in cents
    assert r["region"] == "Lot 276 Yorke Street, Sydney Mines, NS, B1V3C8"
    assert r["lat"] == pytest.approx(46.23118)
    assert r["url"].startswith("https://www.kijiji.ca/v-land-for-sale/")
    assert [x["acres"] for x in recs[4:]] == [6.0, 6.0]  # read from the 'areainacres' attribute


def test_kijiji_skips_non_fixed_prices():
    html = fixture_html("kijiji_search.html").replace('"type": "FIXED"', '"type": "CONTACT"', 1)
    assert len(parse_kijiji(html, "nova-scotia")[0]) == 5


def test_kijiji_without_next_data():
    assert parse_kijiji("<html><body></body></html>", "ontario") == (None, None)  # blocked page, not an empty one


def test_kijiji_acres_from_the_description():
    ad = dict(title="Terreno", description="Terreno de 12.000 m2 en venta", attributes={})
    assert kijiji_acres(ad) == pytest.approx(12000 / ACRE_M2)


def castle_page(listings, total):
    state = {"search": {"results": {"total": total, "listings": listings}}}
    return "<script>window.__INITIAL_STATE__ = %s;</script>" % json.dumps(state)


def castle_listing(i, title_en=None, auto="Home for sale in Ravières, France", sub="Castle", living=500):
    return {"id": i, "subType": {"id": sub, "name": sub}, "automaticTitle": auto,
            "title": [{"language": "en", "text": title_en}] if title_en else [],
            "price": {"show": True, "values": [{"type": "Original", "value": 105000, "currencyId": "EUR"}]},
            "area": {"land": 400, "living": living, "unit": {"id": "SquareMeter"}},
            "location": {"countryISO": "FR", "city": "Ravières"}}


def test_properstar_castles():
    recs, total = parse_properstar(castle_page([
        castle_listing(1),                                         # generic title -> labelled
        castle_listing(2, title_en="Château with moat and park"),  # already says so -> left alone
        castle_listing(3, sub="Villa", auto="Home for sale in Nice, France"),
        castle_listing(4, auto="House 58 m² in Château-d'Oléron", living=58),  # too small to believe the subtype
    ], 705), "france", "houses")
    assert total == 705
    assert [r["kind"] for r in recs] == ["houses"] * 4
    assert recs[0]["title"] == "Castle: Home for sale in Ravières, France"
    assert recs[1]["title"] == "Château with moat and park"
    assert recs[2]["title"] == "Home for sale in Nice, France"
    assert recs[3]["title"] == "House 58 m² in Château-d'Oléron"
    assert recs[0]["acres"] == pytest.approx(400 / ACRE_M2)


def test_properstar_urls():
    assert properstar_url("france", 1, "castles") == \
        "https://www.properstar.com/france/buy/house/castle/price-low-to-high"
    assert properstar_url("france", 3, "castles").endswith("/buy/house/castle/price-low-to-high?p=3")
    assert properstar_url("paraguay", 2) == \
        "https://www.properstar.com/paraguay/buy/land-plot/price-low-to-high?price.min=%d&p=2" % MIN_PRICE
    assert properstar_url("paraguay", 1, "houses") == \
        "https://www.properstar.com/paraguay/buy/house/price-low-to-high?price.min=%d" % MIN_PRICE


def test_homes_land():
    recs = parse_homes(fixture_html("homes_search.html"), "hokuriku/nagano", "land")
    assert len(recs) == 2  # 応相談 (price on request) is skipped
    r = recs[0]
    assert (r["source"], r["country"], r["currency"], r["kind"]) == ("homes", "JP", "JPY", "land")
    assert r["price"] == 2_000_000
    assert r["acres"] == pytest.approx(138.13 / ACRE_M2)
    assert r["title"] == "Land: 本町通り"
    assert r["region"] == "長野県 木曽郡上松町"
    assert "JR上松駅" in r["description"] and "Point" not in r["description"]
    assert r["url"] == "https://www.homes.co.jp/akiyabank/b-38871/"
    assert recs[1]["price"] == 12_005_000
    assert recs[1]["acres"] == pytest.approx(300 * 3.305785 / ACRE_M2)  # tsubo
    assert recs[1]["url"] == "https://www.homes.co.jp/akiyabank/b-30666/"


def test_homes_house_kind_and_empty_or_blocked_pages():
    assert {r["kind"] for r in parse_homes(fixture_html("homes_search.html"), "kyushu/oita", "houses")} == {"houses"}
    assert parse_homes("<title>【ホームズ】空き家バンク</title><p>0件</p>", "tohoku/akita") == []
    assert parse_homes("<title>Access Denied</title>", "tohoku/akita") is None


@pytest.mark.parametrize("text, value", [
    ("200万円", 2_000_000), (" 200.52万円 ", 2_005_200), ("1億2,000万円", 120_000_000), ("35,000円", 35_000),
    ("0円", 0), ("応相談", None), ("", None), (None, None),
])
def test_yen(text, value):
    assert yen(text) == value


@pytest.mark.parametrize("text, m2", [
    ("建物面積 80㎡ 土地面積 200㎡", 200), ("建物面積：80㎡ 土地面積：200㎡", 200), ("建物面積 80㎡ 土地面積 500㎡", 500),  # the land, not the building
    ("建物面積 80㎡ 築30年", None), ("延床面積 80㎡ 築30年", None), ("延床面積 95㎡", None),  # only a building
])
def test_jp_acres(text, m2):
    assert jp_acres(text) == (pytest.approx(m2 / ACRE_M2) if m2 else None)


@pytest.mark.parametrize("attrs, acres", [
    ("3 hab | 500 m² totales", 500 / ACRE_M2), ("3 habitaciones | 500 m² totales", 500 / ACRE_M2),
    ("161 m² cubiertos | 3 habitaciones | 1.000 m² totales", 1000 / ACRE_M2),
    ("1.5 ha totales", 1.5 * 2.4710538), ("0.25 ha totales", 0.25 * 2.4710538),  # Mexico writes a decimal point
    # bedrooms aren't hectares, and the built area isn't the lot
    ("2 hab", None), ("2 habitaciones", None), ("3 hab. | 2 baños", None), ("3 habitaciones | 2 baños", None),
    ("161 m² cubiertos | 3 habitaciones", None), ("161 m² cubiertos | 2 hab | 4 hall", None),
])
def test_meli_acres(attrs, acres):
    assert meli_acres(attrs) == (pytest.approx(acres) if acres else None)


def test_meli_house_without_a_lot_size():
    res = {"polycard": {"metadata": {"url": "articulo.mercadolibre.com.ar/MLA-1"}, "components": [
        {"type": "price", "price": {"current_price": {"value": 100000, "currency": "USD"}}},
        {"type": "title", "title": {"text": "Casa"}},
        {"type": "attributes_list", "attributes_list": {"texts": ["161 m² cubiertos", "3 habitaciones"]}}]}}
    st = {"results": [res], "pagination": {"page_count": 1}}
    page = "_n.ctx.r=" + json.dumps({"appProps": {"pageProps": {"initialState": st}}})
    assert parse_meli(page, "ar", kind="houses")[0][0]["acres"] is None


def test_homes_url():
    assert homes_url("hokuriku/nagano", 1) == \
        "https://www.homes.co.jp/akiyabank/hokuriku/nagano/?sort=price_asc&categories%5B%5D=102"
    assert homes_url("kyushu/oita", 3, "houses").endswith("/kyushu/oita/?sort=price_asc&categories%5B%5D=101&page=3")
    assert len(HOMES_PREFECTURES) == 47


def realtor_fixture():
    return json.loads(fixture_html("realtor_search.json"))


def test_realtor():
    recs, total = parse_realtor(realtor_fixture(), "quebec")
    assert total == 12828  # how many vacant-land listings the API counts in the Ontario+Quebec box
    assert len(recs) == 4  # the two Ontario lots are outside Quebec, even though the box reaches them
    r = recs[0]
    assert r["source"] == "realtor"
    assert r["country"] == "CA"
    assert (r["price"], r["currency"]) == (3000.0, "CAD")
    assert r["title"] == "Ch. Rodgers"
    assert r["region"] == "Gore, QC, J0V1K0"  # town, province code, postal code: the shape Kijiji's REALTOR.ca ads have
    assert town(r) == ("Gore", "QC")
    assert r["lat"] == pytest.approx(45.75017206)
    assert r["url"] == "https://www.realtor.ca/real-estate/29070840/ch-rodgers-gore-lac-mackay-sector"[:len(r["url"])]
    assert r["url"].startswith("https://www.realtor.ca/real-estate/29070840/")
    assert "MLS® 26872738" in r["description"]
    assert r["acres"] == pytest.approx(56101298 / 43560.0)  # "56101298 sqft|Unknown"
    assert recs[1]["acres"] == pytest.approx(970.6 / ACRE_M2)  # "970.6 m2"


def test_realtor_ontario_side_of_the_box():
    recs, _ = parse_realtor(realtor_fixture(), "ontario")
    assert [r["price"] for r in recs] == [1500.0, 5000.0]
    assert recs[0]["acres"] == 10.0  # "10 - 49.99 acres": the lower bound
    assert recs[1]["acres"] == pytest.approx(60 * 100 / 43560.0)  # "60 x 100 FT|under 1/2 acre": the lot's dimensions
    assert recs[1]["region"] == "Manitouwadge, ON, P0T2C0"


def test_realtor_not_a_results_page():
    assert parse_realtor({"ErrorCode": {"Id": 500}}, "ontario") == (None, None)
    assert parse_realtor(None, "ontario") == (None, None)


def test_realtor_acres():
    assert realtor_acres({"SizeTotal": "30 x 40 M"}) == pytest.approx(1200 / ACRE_M2)
    assert realtor_acres({"SizeTotal": "under 1/2 acre"}) == 0.5
    assert realtor_acres({"SizeTotal": "Unknown"}) is None
    assert realtor_acres({}) is None
