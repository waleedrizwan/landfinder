"""What the tests share: fixed exchange rates, saved pages, and folders to write to that aren't the real ones."""
import json, os
from datetime import datetime

import pytest

from landfinder import paths
from landfinder.listings import places
from landfinder.monitor import GIVEN_UP, LIVE, METRICS, STOP, WALLS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")

# Fixed exchange rates (units per USD, like open.er-api.com) so tests never touch the network.
RATES = {"USD": 1.0, "CAD": 1.4, "EUR": 0.9, "PYG": 7500.0, "PLN": 4.0, "JPY": 150.0}

# the fields of a row in site/data.json (see the comment at the top of the script in templates/site.html)
(PER_ACRE, PRICE, ACRES, CC, REGION, TITLE, SRC, FLAGS, URL, LAT, LON, ORIG, TYPE, TOWN, OWN_PRICE, CUR, TAGS, PROV, SIMILAR, BLURB,
 DEAL, DEAL_USD, DEAL_N) = range(23)


def fixture_html(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return f.read()


@pytest.fixture
def rates():
    return dict(RATES)


@pytest.fixture(scope="session", autouse=True)
def scratch_project(tmp_path_factory):
    """Nothing a test does may write to the real data/, logs/ or site/: not even a thread that outlives its test, so
    this is never undone."""
    folder = tmp_path_factory.mktemp("project")
    paths.ROOT = str(folder)
    paths.DATA, paths.LOGS, paths.SITE = (str(folder / name) for name in ("data", "logs", "site"))


@pytest.fixture(autouse=True)
def fresh_run(scratch_project):
    """Each test is a new run: nothing fetched, blocked, logged or stopped yet."""
    METRICS.__init__()
    LIVE.__init__()
    STOP.clear()
    WALLS.clear()
    GIVEN_UP.clear()


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """A project folder of the test's own: exchange rates in, results.csv / report.html / site/ out. It has no geo/ (the
    town list takes a second to read), so listings get no ZIP code locations, provinces or town populations."""
    monkeypatch.setattr(paths, "ROOT", str(tmp_path))
    for name in ("DATA", "LOGS", "SITE", "GEO"):
        monkeypatch.setattr(paths, name, str(tmp_path / name.lower()))
    monkeypatch.setattr(places, "_ZIPS", {})
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "fx.json").write_text(json.dumps({"date": datetime.now().strftime("%Y-%m-%d"), "rates": RATES}))
    return tmp_path


class FakeStore:
    """Stands in for the Store: just hands back the records it was given."""

    def __init__(self, recs):
        self.recs = recs
        self.searches = {}  # no per-search tallies: coverage.csv is written with no rows

    def all(self):
        return [dict(r) for r in self.recs]
