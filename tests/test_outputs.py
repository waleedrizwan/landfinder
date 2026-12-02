"""build_outputs: the cross-listing checks, de-duplication, results.csv, report.html and the static site."""
import csv, glob, json, os
from datetime import datetime, timedelta

import pytest

from landfinder import paths
from landfinder.listings.check import finalize
from landfinder.output import site
from landfinder.output.report import COLS, build_outputs
from landfinder.output.site import BLURB_CHARS, build_site, site_blurb
from landfinder.sources.kijiji import parse_kijiji
from landfinder.sources.landwatch import parse_landwatch
from landfinder.sources.properstar import parse_properstar
from conftest import CC, CUR, FLAGS, OWN_PRICE, PRICE, TAGS, TOWN, TYPE, URL, FakeStore, fixture_html

NOW = datetime(2026, 10, 22, 6, 30)


def stamp(days_ago=0):
    return (NOW - timedelta(days=days_ago)).isoformat(timespec="seconds")


def fixture_records():
    recs = parse_properstar(fixture_html("properstar_search.html"), "paraguay")[0]
    recs += parse_landwatch(fixture_html("landwatch_search.html"), "new-mexico")[0]
    recs += parse_kijiji(fixture_html("kijiji_search.html"), "nova-scotia")[0]
    return recs


def swiss_records():
    """20 normal Swiss plots at ~$395/m2, plus one 'total' price that is really a per-m2 price."""
    recs = [{"source": "properstar", "country": "CH", "region": "Valais", "title": "Building plot %d" % i,
             "description": "", "price": 400000 + i * 1000, "currency": "USD", "acres": 0.25,
             "url": "https://www.properstar.com/listing/ch%d" % i} for i in range(20)]
    recs.append({"source": "properstar", "country": "CH", "region": "Zermatt", "title": "Plot with a view",
                 "description": "", "price": 650, "currency": "USD", "acres": 0.5,
                 "url": "https://www.properstar.com/listing/ch-per-m2"})
    return recs


def placeholder_records():
    """One exact low price on five different-size plots: a placeholder, not five bargains."""
    return [{"source": "properstar", "country": "BG", "region": "Varna", "title": "Plot %d" % i, "description": "",
             "price": 3000, "currency": "EUR", "acres": 0.1 * (i + 1),
             "url": "https://www.properstar.com/listing/bg%d" % i} for i in range(5)]


@pytest.fixture
def built(workdir):
    recs = fixture_records() + swiss_records() + placeholder_records()
    recs.append({"source": "kijiji", "country": "CA", "region": "Halifax", "title": "Wanted: 10 acres near Halifax",
                 "description": "", "price": 50000, "currency": "CAD", "acres": None,
                 "url": "https://www.kijiji.ca/v-land-for-sale/wanted"})
    recs.append({"source": "landwatch", "country": "US", "region": "Texas", "title": "Old listing",
                 "description": "", "price": 500, "currency": "USD", "acres": 5.0,
                 "url": "https://www.landwatch.com/old/pid/1", "scraped_at": stamp(days_ago=10)})
    for r in recs:
        r.setdefault("scraped_at", stamp())
    build_outputs(FakeStore(recs), english=False)
    with open(workdir / "site" / "data.json") as f:
        data = json.load(f)
    with open(workdir / "site" / "index.html") as f:
        page = f.read()
    with open(workdir / "results.csv") as f:
        rows = list(csv.DictReader(f))
    return {"dir": workdir, "data": data, "page": page, "csv": rows,
            "by_url": {r[URL]: r for r in data["rows"]}, "csv_by_url": {r["url"]: r for r in rows}}


def test_writes_all_outputs(built):
    d = built["dir"]
    for name in ("results.csv", "report.html", "coverage.csv", "site/index.html", "site/data.json", "site/.nojekyll"):
        assert (d / name).exists(), name
    assert not (d / "report.page").exists()


def test_results_csv_is_cheapest_total_first(built):
    prices = [float(r["price_usd"]) for r in built["csv"] if r["price_usd"]]
    assert prices == sorted(prices)
    assert list(built["csv"][0]) == COLS


def test_reposted_parcel_is_kept_once(built):
    pid = [r for r in built["csv"] if "70257423" in (r["title"] or "")]
    assert len(pid) == 1


def test_per_m2_price_is_flagged_and_hidden_on_site(built):
    r = built["csv_by_url"]["https://www.properstar.com/listing/ch-per-m2"]
    assert "price may be per m2 (would buy under 20 m2" in r["flags"]
    assert "U" in built["by_url"]["https://www.properstar.com/listing/ch-per-m2"][FLAGS]


def test_same_price_on_many_plots_is_a_placeholder(built):
    for i in range(5):
        r = built["csv_by_url"]["https://www.properstar.com/listing/bg%d" % i]
        assert "same price on many different-size plots" in r["flags"]
        assert "X" in built["by_url"][r["url"]][FLAGS]


def test_site_rows(built):
    data = built["data"]
    urls = set(built["by_url"])
    assert "https://www.kijiji.ca/v-land-for-sale/wanted" not in urls  # wanted ads are dropped
    assert "https://www.landwatch.com/old/pid/1" not in urls  # not seen in the last 3 days
    assert "https://www.landwatch.com/old/pid/1" in built["csv_by_url"]  # ...but still in results.csv
    assert data["countries"] == len({r[CC] for r in data["rows"]}) == 5
    for r in data["rows"]:
        assert len(r) == 23  # ... province, similar-listings count, description excerpt, deal, its typical price and comparables
        assert r[PRICE] is not None
    py = built["by_url"]["https://www.properstar.com/listing/114526942"]
    assert py[PRICE] == 4400 and (py[OWN_PRICE], py[CUR]) == (33000000, "PYG")
    assert data["rates"]["PYG"] == 7500.0  # for the site's Currency list


def test_cheapest_believable_listing(built):
    clean = sorted((r for r in built["data"]["rows"] if r[FLAGS] in ("", "N")), key=lambda r: r[PRICE])
    assert clean[0][PRICE] == 749 and "pid/428586497" in clean[0][URL]
    assert built["by_url"][clean[0][URL]][TOWN] == "Deming, NM"
    flagged = {r[PRICE] for r in built["data"]["rows"] if r[FLAGS] not in ("", "N")}
    assert {47, 650} <= flagged  # the monthly payment and the per-m2 price never rank as clean


def test_index_html_is_the_template(built):
    with open(os.path.join(paths.TEMPLATES, "site.html")) as f:
        assert built["page"] == f.read()


def test_report_html_has_the_data(built):
    report = (built["dir"] / "report.html").read_text()
    assert "/*DATA*/[]" not in report and "{{GENERATED}}" not in report
    assert "pid/428586497" in report


def castle_records():
    """Two French castles (from Properstar's castle search) among 20 ordinary French plots."""
    recs = [{"source": "properstar", "country": "FR", "region": "Bourgogne", "title": "Plot %d" % i, "description": "",
             "price": 20000 + i * 500, "currency": "USD", "acres": 0.5, "kind": "land",
             "url": "https://www.properstar.com/listing/fr%d" % i} for i in range(20)]
    for i, price in enumerate((150000, 105000)):
        recs.append({"source": "properstar", "country": "FR", "region": "Ravières", "kind": "houses",
                     "title": "Castle: Home for sale in Ravières, France", "description": "", "price": price,
                     "currency": "USD", "acres": 0.1, "living_m2": 600,
                     "url": "https://www.properstar.com/listing/castle%d" % i})
    for r in recs:
        r["scraped_at"] = stamp()
    return recs


def test_castles_are_tagged_and_dont_skew_the_land_checks(workdir):
    build_outputs(FakeStore(castle_records()), english=False)
    rows = json.loads((workdir / "site" / "data.json").read_text())["rows"]
    castles = sorted((r for r in rows if "castle" in r[URL]), key=lambda r: r[PRICE])
    assert [r[PRICE] for r in castles] == [105000, 150000]
    assert all(r[TAGS] == "K" and r[TYPE] == "H" and r[FLAGS] == "H" for r in castles)  # shown under Castles / House
    assert all(r[FLAGS] == "" for r in rows if "castle" not in r[URL])  # a building's price/m2 doesn't flag the plots


def test_site_data_is_split_into_files_cloudflare_accepts(workdir, rates, monkeypatch):
    """Cloudflare Pages refuses a file over 25 MiB: past a size, rows go to data-2.json... listed in data.json.
    data.json holds the cheapest, and index.html names the other files so the page fetches them alongside it."""
    monkeypatch.setattr(site, "SITE_PART_BYTES", 2000)
    monkeypatch.setattr(site, "SITE_FIRST_BYTES", 1000)
    recs = [finalize({"source": "landwatch", "country": "US", "region": "Deming, NM", "title": "Lot %d" % i,
                      "description": "", "price": 5000 + i, "currency": "USD", "acres": 1.0, "lat": 32.2, "lon": -107.7,
                      "url": "https://www.landwatch.com/x/pid/%d" % i, "scraped_at": "2026-11-10T10:00:00"}, rates)
            for i in range(60)]
    folder = str(workdir / "site")
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "data-9.json"), "w").write("{}")  # left over from a bigger run
    build_site(recs, rates)
    d = json.load(open(os.path.join(folder, "data.json")))
    assert d["more"] and not os.path.exists(os.path.join(folder, "data-9.json"))
    rows = d["rows"] + [r for name in d["more"] for r in json.load(open(os.path.join(folder, name)))["rows"]]
    assert sorted(r[5] for r in rows) == sorted("Lot %d" % i for i in range(60))
    assert all(os.path.getsize(f) < 4000 for f in glob.glob(os.path.join(folder, "data*.json")))
    assert [r[1] for r in rows] == sorted(r[1] for r in rows)  # cheapest first, across the files
    assert len(json.dumps(d["rows"])) < 1500 < len(json.dumps(json.load(open(os.path.join(folder, d["more"][0])))["rows"]))
    assert "const MORE = %s;" % json.dumps(d["more"]) in open(os.path.join(folder, "index.html")).read()
    monkeypatch.setattr(site, "SITE_PART_BYTES", 12_000_000)
    monkeypatch.setattr(site, "SITE_FIRST_BYTES", 12_000_000)
    build_site(recs, rates)  # small enough for one file: no "more", no extra files
    assert "more" not in json.load(open(os.path.join(folder, "data.json")))
    assert not glob.glob(os.path.join(folder, "data-*.json"))
    assert "const MORE = [];" in open(os.path.join(folder, "index.html")).read()


def test_site_blurb():
    """The list shows the start of English descriptions, cut at a word; nothing from other languages or repeats of the title."""
    long = "Discover the perfect opportunity to create your own haven in the heart of Luna County, New Mexico. " * 3
    b = site_blurb({"source": "landwatch", "title": "La Susida Rd", "description": long})
    assert b.endswith("…") and len(b) <= BLURB_CHARS + 1 and b.startswith("Discover the perfect")
    assert site_blurb({"source": "olx", "title": "Działka", "description": "Sprzedam działkę"}) is None
    assert site_blurb({"source": "kijiji", "title": "Terrain", "description": "Terrain à vendre près du lac"}) is None
    assert site_blurb({"source": "landwatch", "title": "Big lot in Deming", "description": "Big lot in Deming, NM"}) is None
    assert site_blurb({"source": "zillow", "title": "0 Main St", "description": "Lot / Land for sale | 256 days on Zillow | -- sqft"}) == "256 days on Zillow"
    assert site_blurb({"source": "zillow", "title": "0 Main St", "description": "Lot / Land for sale | 12 hours ago | 1 acres lot"}) == "Listed 12 hours ago · 1 acres lot"


@pytest.mark.parametrize("title, more", [
    ("</script><img src=x onerror=alert(1)>", {"scraped_at": "2026-10-01T00:00:00"}),
    ("</script><script>alert(1)</script>", {"scraped_at": "2099-01-01T00:00:00"}),
    ("Lot </script><script>alert(document.cookie)</script>", {}),
])
def test_a_title_cannot_break_out_of_the_reports_script(workdir, title, more):
    """report.html keeps its listings in a <script>: a scraped "</script>" used to end it and put the rest in the page."""
    rec = dict({"source": "kijiji", "country": "CA", "region": "Halifax", "title": title, "description": "", "price": 50000,
                "currency": "CAD", "acres": 2.0, "url": "https://www.kijiji.ca/v-land-for-sale/1"}, **more)
    build_outputs(FakeStore([rec]), english=False)
    page = (workdir / "report.html").read_text()
    with open(os.path.join(paths.TEMPLATES, "report.html")) as f:
        assert page.lower().count("</script>") == f.read().lower().count("</script>")
    assert "<img src=x" not in page and "<script>alert" not in page
    script = page[page.index("const D="):].split("</script>", 1)[0]
    assert "alert(" in script and "let key=" in script  # the title is in the data, and the page's own code still follows it
