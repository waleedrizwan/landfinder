"""Browser smoke tests: build the site from fixture listings, load it in headless Chrome, check it renders.
Chrome is driven through browser-use (landfinder/scrape/chrome.py). The page is opened on a fake origin; its requests are caught over
the DevTools protocol (Fetch) and quietly sent to a file server on 127.0.0.1 instead, and everything outside the page
itself (fonts, Leaflet, map tiles) is refused. Skip with: pytest -m "not e2e"."""
import functools, http.server, json, os, threading, time
from datetime import datetime

import pytest

from landfinder.output.report import build_outputs
from landfinder.scrape import chrome
from landfinder.sources.kijiji import parse_kijiji
from landfinder.sources.landwatch import parse_landwatch
from landfinder.sources.properstar import parse_properstar
from conftest import ROOT, FakeStore, fixture_html

pytestmark = pytest.mark.e2e
pytest.importorskip("browser_harness")
ORIGIN = "http://landfinder.test/"
VISIBLE = """(s) => { const e = document.querySelector(s); if (!e) return false;
  const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden'; }"""


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Page:
    """A headless Chrome tab with the few Playwright-style helpers these tests use."""

    def __init__(self, site_dir, viewport):
        if not chrome.find_chrome():
            pytest.skip("no Google Chrome or Chromium found (set LANDFINDER_CHROME to its path)")
        self.c, self.errors = chrome.Chrome(headless=True), []
        handler = functools.partial(Quiet, directory=site_dir)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.local = "http://127.0.0.1:%d/" % self.server.server_port
        self.set_viewport_size(viewport)
        self.c.cdp("Fetch.enable", patterns=[{"urlPattern": "*"}])
        self.c.events()
        self.stop = threading.Event()
        self.pump = threading.Thread(target=self._serve, daemon=True)
        self.pump.start()

    def _serve(self):
        """Answer every request the page makes from site_dir (others fail), and collect uncaught page errors."""
        while not self.stop.is_set():
            try:
                events = self.c.events()
            except Exception:
                return
            for e in events:
                p = e.get("params") or {}
                if e["method"] == "Runtime.exceptionThrown":
                    d = p.get("exceptionDetails") or {}
                    self.errors.append((d.get("exception") or {}).get("description") or d.get("text"))
                elif e["method"] == "Fetch.requestPaused":
                    self._answer(p["requestId"], p["request"]["url"])
            time.sleep(0.02)

    def _answer(self, rid, url):
        """The page's own files come from the file server (the page still sees its own origin); the rest is refused.
        Only the request's address goes through browser-use, which takes commands of at most 64 KB."""
        try:
            if url.startswith(ORIGIN):
                self.c.cdp("Fetch.continueRequest", requestId=rid, url=self.local + url[len(ORIGIN):])
            else:
                self.c.cdp("Fetch.failRequest", requestId=rid, errorReason="BlockedByClient")
        except Exception:
            pass  # the page went away mid-request

    def close(self):
        self.stop.set()
        self.pump.join(5)
        self.c.close()
        self.server.shutdown()

    # ---- the helpers

    def goto(self, url):
        self.c.goto(url)

    def title(self):
        return self.c.title()

    @property
    def url(self):
        return self.c.url()

    def evaluate(self, js):
        return self.c.call(js) if js.lstrip().startswith("()") else self.c.evaluate(js)

    def wait_for_function(self, js, timeout=15000):
        self.c.wait_for(js, timeout / 1000)

    def wait_for_timeout(self, ms):
        time.sleep(ms / 1000)

    def _el(self, sel, js):
        return self.c.call("(s) => { const e = document.querySelector(s); if (!e) throw new Error('no element ' + s); "
                           "return %s; }" % js, sel)

    def inner_text(self, sel):
        return self._el(sel, "e.innerText")

    def all_inner_texts(self, sel):
        return self.c.call("(s) => [...document.querySelectorAll(s)].map(e => e.innerText)", sel)

    def count(self, sel):
        return self.c.call("(s) => document.querySelectorAll(s).length", sel)

    def get_attribute(self, sel, name):
        return self.c.call("(s, n) => document.querySelector(s).getAttribute(n)", sel, name)

    def is_visible(self, sel):
        return self.c.call(VISIBLE, sel)

    def is_hidden(self, sel):
        return not self.is_visible(sel)

    def click(self, sel, text=None):
        """Click the element (the first one under sel holding text, if given)."""
        self.c.call("""(s, t) => { const e = [...document.querySelectorAll(s)].find(e => t === null || e.innerText.includes(t));
            if (!e) throw new Error('no element ' + s); e.scrollIntoView({block: 'center'}); e.click(); }""", sel, text)

    def mouse_click(self, sel):
        """A real mouse click in the middle of the element (unlike click(), this counts as the visitor interacting)."""
        x, y = self.c.call("(s) => { const r = document.querySelector(s).getBoundingClientRect(); "
                           "return [r.x + r.width / 2, r.y + r.height / 2]; }", sel)
        for kind in ("mousePressed", "mouseReleased"):
            self.c.cdp("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)

    def check(self, sel, on=True):
        if self._el(sel, "e.checked") != on:
            self.click(sel)

    def uncheck(self, sel):
        self.check(sel, False)

    def fill(self, sel, value):
        self.c.call("(s, v) => { const e = document.querySelector(s); e.focus(); e.value = v; "
                    "e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); }",
                    sel, value)

    def press(self, key):
        self.c.press(key)

    def set_viewport_size(self, v):
        self.c.set_viewport(v["width"], v["height"])

    def go_back(self):
        self.c.evaluate("history.back()")

    def reload(self):
        self.c.cdp("Page.reload")
        time.sleep(0.2)
        self.c.wait_for("document.readyState !== 'loading'")


@pytest.fixture
def pages():
    """Each page gets its own Chrome, so nothing (the shortlist, the disclaimer) carries over between tests."""
    opened = []
    yield opened
    for p in opened:
        p.close()


def open_page(pages, site_dir, viewport, first_visit=False):
    page = Page(site_dir, viewport)
    pages.append(page)
    if not first_visit:  # a returning visitor: the disclaimer was already accepted
        page.c.add_init_script("try { localStorage.setItem('disclaimer', '1'); } catch (e) {}")
    page.goto(ORIGIN)
    return page, page.errors


@pytest.fixture
def site(workdir):
    recs = parse_properstar(fixture_html("properstar_search.html"), "paraguay")[0]
    recs += parse_landwatch(fixture_html("landwatch_search.html"), "new-mexico")[0]
    recs += parse_kijiji(fixture_html("kijiji_search.html"), "nova-scotia")[0]
    for r in recs:
        r["scraped_at"] = datetime.now().isoformat(timespec="seconds")
    build_outputs(FakeStore(recs), english=False)
    return str(workdir / "site")


def wait_for_data(page):
    """Wait until the list is drawn from data.json."""
    page.wait_for_function("/listings?$/.test(document.getElementById('count').textContent)", timeout=15000)


def first_price(page):
    return page.inner_text("#rows tr:first-child .p")


def test_desktop(pages, site):
    page, errors = open_page(pages, site, {"width": 1440, "height": 900})
    assert page.title() == "Cheapest Land"
    wait_for_data(page)
    total = page.inner_text("#count")
    assert not total.startswith("0 ")
    assert first_price(page) == "$749"
    assert page.inner_text("#rows tr:first-child .where") == "New Mexico, United States, on LandWatch"
    assert page.is_hidden("#more")  # fewer listings than one page

    page.check("#fc input[value='PY']")
    assert page.inner_text("#count") == "3 listings"
    page.uncheck("#fc input[value='PY']")
    assert page.inner_text("#count") == total

    page.fill("#q", "no such place anywhere")
    assert page.inner_text("#count") == "0 listings"
    assert page.is_visible("#empty")
    page.click("#empty button")
    assert page.inner_text("#count") == total

    page.check("#fflag")  # the $47/month LandWatch card is only shown with the flagged listings
    assert first_price(page) == "$47"
    page.uncheck("#fflag")
    assert first_price(page) == "$749"

    # every screen opens on the list; List + map is one click away on wide ones (Leaflet is blocked here, so the map stays empty)
    assert page.get_attribute("#t-list", "aria-selected") == "true"
    assert page.is_hidden("#p-map") and page.is_visible("#t-both")
    page.click("#t-both")
    assert page.is_visible("#p-map") and page.is_visible("#p-list")
    assert errors == []


def test_moving_the_map_narrows_the_list(pages, site):
    """Leaflet is blocked in these tests, so this drives the same code a pan or zoom runs: AREA set from the map."""
    page, errors = open_page(pages, site, {"width": 1440, "height": 900})
    wait_for_data(page)
    total = page.inner_text("#count")
    # a box around New Mexico, as if the visitor had zoomed in there
    page.evaluate("""() => { AREA = {getEast: () => -103, getWest: () => -109.1, getNorth: () => 37, getSouth: () => 31.3,
      contains: ([lat, lng]) => lat >= 31.3 && lat <= 37 && lng >= -109.1 && lng <= -103}; shown = PAGE; update(true); }""")
    assert page.inner_text("#count") != total
    assert "In the map area" in page.inner_text("#chips")
    assert all("New Mexico" in t for t in page.all_inner_texts("#rows .where"))
    page.click("#chips .chip", "In the map area")
    assert page.inner_text("#count") == total
    assert errors == []


def test_list_map_and_both_views(pages, site):
    """The switch above the results picks List, Map (its own page: no sidebar) or, on wide screens, both side by side.
    The pick goes in the address, so the back button returns to the last view."""
    page, errors = open_page(pages, site, {"width": 1024, "height": 768})
    wait_for_data(page)
    assert page.is_hidden("#p-map") and page.is_hidden("#t-both")  # too narrow for side by side
    page.click("#t-map")
    assert page.is_visible("#p-map") and page.is_hidden("#p-list")
    assert page.is_hidden("aside") and page.url.endswith("#map")
    page.set_viewport_size({"width": 1440, "height": 900})  # widened: still the map page, the view that was picked
    assert page.is_hidden("#p-list")
    page.click("#t-both")
    assert page.is_visible("#p-map") and page.is_visible("#p-list") and page.is_visible("aside")
    page.go_back()  # back to the map page
    page.wait_for_function("document.getElementById('p-list').hidden")
    page.click("#t-list")
    assert page.is_hidden("#p-map") and first_price(page) == "$749"
    assert errors == []


def test_phone_map_button(pages, site):
    page, errors = open_page(pages, site, {"width": 390, "height": 844})
    wait_for_data(page)
    assert page.is_hidden(".views") and page.inner_text("#viewpill") == "Show map"
    page.click("#viewpill")
    assert page.is_visible("#p-map") and page.is_hidden("#p-list")
    assert page.inner_text("#viewpill") == "Show list"
    page.click("#viewpill")
    assert first_price(page) == "$749"
    assert errors == []


def test_phone(pages, site):
    page, errors = open_page(pages, site, {"width": 390, "height": 844})
    wait_for_data(page)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    assert first_price(page) == "$749"
    assert page.is_visible("#fbtoggle") and page.is_hidden("#b-price")  # the bar starts folded up
    page.click("#fbtoggle")
    assert page.is_visible("#b-price")
    assert page.is_visible("#fbtn")  # the full filter panel opens from a button in it
    assert errors == []


def test_error_state_when_data_fails(pages, site):
    os.remove(os.path.join(site, "data.json"))
    page, errors = open_page(pages, site, {"width": 1440, "height": 900})
    page.wait_for_function("document.getElementById('count').textContent.includes(\"Couldn't\")", timeout=15000)
    assert errors == []


def real_build_is_current():
    """site/ is rebuilt by every run; one from before the current row format can't match the page."""
    try:
        with open(os.path.join(ROOT, "site", "data.json")) as f:
            rows = json.load(f)["rows"]
    except (OSError, ValueError, KeyError):
        return False
    return bool(rows) and len(rows[0]) == 20


@pytest.mark.skipif(not real_build_is_current(), reason="no site/ build in the current format here")
def test_real_site_build(pages):
    """The site/ folder from the last real run, if there is one."""
    page, errors = open_page(pages, os.path.join(ROOT, "site"), {"width": 1440, "height": 900})
    wait_for_data(page)
    assert first_price(page).strip()
    assert page.count("#rows tr") > 10
    assert page.is_visible("#more")
    assert errors == []


def test_shortlist(pages, site):
    """The heart saves a listing in this browser; Shortlist shows only those, and keeps one that later drops off the site."""
    page, errors = open_page(pages, site, {"width": 1440, "height": 900})
    wait_for_data(page)
    assert page.inner_text("#b-sl") == "Shortlist"
    page.click("#rows tr:first-child .save")
    assert page.get_attribute("#rows tr:first-child .save", "aria-pressed") == "true"
    assert page.inner_text("#b-sl") == "Shortlist (1)"
    page.click("#b-sl")
    assert page.inner_text("#count") == "1 listing" and first_price(page) == "$749"
    assert "Shortlist" in page.inner_text("#chips")
    page.reload()  # kept in the browser
    wait_for_data(page)
    assert page.inner_text("#b-sl") == "Shortlist (1)"
    # as if the listing had dropped off the site: the saved copy still shows, marked
    page.evaluate("""() => { const u = [...SAVED.keys()][0]; ALL = ALL.filter(r => r[8] !== u); BYURL.delete(u); SL_ON = true; refilter(); }""")
    assert page.inner_text("#count") == "1 listing" and first_price(page) == "$749"
    assert "No longer on the site" in page.inner_text("#rows tr:first-child .gone")
    page.click("#rows tr:first-child .save")  # removed: the shortlist is empty
    assert page.inner_text("#count") == "0 listings" and "Your shortlist is empty" in page.inner_text("#emptymsg")
    assert errors == []


def test_disclaimer_shows_once_and_must_be_accepted(pages, site):
    page, errors = open_page(pages, site, {"width": 390, "height": 844}, first_visit=True)
    page.wait_for_function("(%s)('#disclaim')" % VISIBLE)
    assert "Listings may be wrong" in page.inner_text("#disclaim")
    # Chrome lets a page hold a dialog open against Esc only once the visitor has clicked or tapped on it, so this
    # is a visitor who clicked the text first (Playwright, used before, counted every page as already clicked)
    page.mouse_click("#disclaim-h")
    page.press("Escape")  # Esc doesn't skip it
    assert page.is_visible("#disclaim")
    page.click("#disclaim-ok")
    assert not page.is_visible("#disclaim")
    page.reload()
    page.wait_for_timeout(300)
    assert not page.is_visible("#disclaim")  # remembered
    page.evaluate("document.getElementById('show-disclaim').click()")  # the footer link shows it again...
    assert page.is_visible("#disclaim")
    page.press("Escape")  # ...and now Esc closes it
    assert not page.is_visible("#disclaim")
    assert errors == []
