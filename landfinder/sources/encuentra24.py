"""Encuentra24: lots and land in Central America (real Chrome; Cloudflare blocks plain requests)."""
import re

from bs4 import BeautifulSoup

from ..scrape.search import crawl_sliced, html_loader, search_id
from ..text import ACRE_M2, num

# the country sites, in English
ENCUENTRA24_COUNTRIES = {"CR": "costa-rica-en", "PA": "panama-en", "NI": "nicaragua-en", "HN": "honduras-en",
                         "GT": "guatemala-en", "SV": "el-salvador-en"}
E24_CURRENCY = [("C$", "NIO"), ("₡", "CRC"), ("US$", "USD"), ("$", "USD"), ("Q", "GTQ"), ("L", "HNL")]


def encuentra24_url(cc, p, kind="land", band=None):
    """band = (lowest, highest) price in USD."""
    return "https://www.encuentra24.com/%s/real-estate-for-sale-lots-land%s?%ssort=f_price&dir=asc" % (
        ENCUENTRA24_COUNTRIES[cc], ".%d" % p if p > 1 else "", "q=f_price.%d-%d%%7Cf_currency.USD&" % band if band else "")


def parse_encuentra24(html, cc, kind="land"):
    soup = BeautifulSoup(html, "lxml")
    tiles = soup.select("div.d3-ad-tile")
    if not tiles and not soup.select_one(".d3-category-list__wrapper"):
        return None
    out = []
    for t in tiles:
        a = t.find("a", href=re.compile(r"/real-estate-for-sale-lots-land/[^/?]+/\d+$"))
        pr = t.select_one(".d3-ad-tile__price")
        txt = pr.get_text(" ", strip=True) if pr else ""
        pm = re.search(r"([\d][\d,]*(?:\.\d+)?)", txt)
        if not a or not pm:
            continue
        cur = next((c for sym, c in E24_CURRENCY if txt.lstrip().startswith(sym)), "USD")
        area = None
        for d in t.select(".d3-ad-tile__details-item"):
            dm = re.search(r"([\d][\d,]*(?:\.\d+)?)\s*m\s*2", d.get_text(" ", strip=True))
            if dm:
                area = num(dm.group(1)) / ACRE_M2
                break
        get = lambda sel: (t.select_one(sel).get_text(" ", strip=True) if t.select_one(sel) else "")
        out.append({
            "source": "encuentra24",
            "country": cc,
            "region": get(".d3-ad-tile__location"),
            "title": get(".d3-ad-tile__title"),
            "description": get(".d3-ad-tile__short-description")[:1500],
            "price": num(pm.group(1)),
            "currency": cur,
            "acres": area,
            "lat": None, "lon": None,
            "url": "https://www.encuentra24.com" + a["href"],
        })
    return out


def crawl_encuentra24(br, store, key, a, kind="land"):
    return crawl_sliced(store, search_id("encuentra24", key, kind), a, kind, lambda band, p: encuentra24_url(key, p, kind, band),
                        html_loader(br, "encuentra24", key, kind, parse_encuentra24), 30)
