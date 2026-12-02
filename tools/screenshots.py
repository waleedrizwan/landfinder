#!/usr/bin/env python3
"""Take screenshots of the site (docs/screenshots/) from the current site/ build, in headless Chrome
(driven through browser-use).
Run it after a scrape (or tools/rebuild_site.py) whenever the site's look changes:
  .venv/bin/python tools/screenshots.py
"""
import functools, http.server, os, sys, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from landfinder.scrape.chrome import Chrome  # noqa: E402

SITE, OUT = os.path.join(ROOT, "site"), os.path.join(ROOT, "docs", "screenshots")
# the disclaimer only shows on a first visit; the shots show the page as a returning visitor sees it
QUIET = "try { localStorage.setItem('disclaimer', '1'); localStorage.setItem('counted', '1'); } catch (e) {}"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=SITE))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, "http://127.0.0.1:%d/" % server.server_port


def open_page(page, url, width, height, scale=1, dark=False, mobile=False):
    page.set_viewport(width, height, scale, mobile)
    page.cdp("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}])
    page.goto(url)
    page.wait_for("!document.getElementById('count').classList.contains('loading')", timeout=60)
    time.sleep(0.8)  # the rows' fade-in


def shoot(page, name):
    page.screenshot(os.path.join(OUT, name))
    print("wrote docs/screenshots/" + name)


def main():
    assert os.path.exists(os.path.join(SITE, "data.json")), "no site/ build: run a scrape or tools/rebuild_site.py first"
    os.makedirs(OUT, exist_ok=True)
    server, url = serve()
    page = Chrome(["--window-size=1440,900"], headless=True)
    try:
        page.add_init_script(QUIET)

        open_page(page, url, 1440, 900)  # the list, cheapest first
        shoot(page, "list.png")

        page.evaluate("document.getElementById('t-map').click()")  # every listing on the map
        time.sleep(3)  # map tiles
        shoot(page, "map.png")

        open_page(page, url, 1440, 900)  # filtered to one continent
        page.evaluate("document.getElementById('b-where').click()")
        page.evaluate("[...document.querySelectorAll('#tfcont label')].find(l => l.textContent.includes('Europe')).click()")
        page.press("Escape")
        page.cdp("Input.dispatchMouseEvent", type="mouseMoved", x=0, y=0)  # no row hover highlight
        page.evaluate("scrollTo(0, 0)")
        time.sleep(0.8)
        shoot(page, "europe.png")

        open_page(page, url, 390, 844, scale=2, dark=True, mobile=True)
        shoot(page, "phone.png")
    finally:
        page.close()
        server.shutdown()


if __name__ == "__main__":
    main()
