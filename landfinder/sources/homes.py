"""HOME'S akiya bank: land and empty houses in all 47 Japanese prefectures (real Chrome, at the normal slow pace)."""
import re

from bs4 import BeautifulSoup

from ..scrape.search import crawl_search
from ..text import ACRE_M2, num
from .ieichiba import yen

# LIFULL HOME'S akiya bank (homes.co.jp/akiyabank): municipal empty-house banks, one search per prefecture
HOMES_PREFECTURES = """
tohoku/hokkaido tohoku/aomori tohoku/iwate tohoku/miyagi tohoku/akita tohoku/yamagata tohoku/fukushima
kanto/tokyo kanto/kanagawa kanto/saitama kanto/chiba kanto/ibaraki kanto/tochigi kanto/gunma
hokuriku/niigata hokuriku/toyama hokuriku/ishikawa hokuriku/fukui hokuriku/yamanashi hokuriku/nagano
tokai/aichi tokai/gifu tokai/shizuoka tokai/mie kinki/osaka kinki/hyogo kinki/kyoto kinki/shiga kinki/nara
kinki/wakayama chugoku/tottori chugoku/shimane chugoku/okayama chugoku/hiroshima chugoku/yamaguchi
chugoku/tokushima chugoku/kagawa chugoku/ehime chugoku/kochi kyushu/fukuoka kyushu/saga kyushu/nagasaki
kyushu/kumamoto kyushu/oita kyushu/miyazaki kyushu/kagoshima kyushu/okinawa""".split()
HOMES_CATEGORIES = {"land": "102", "houses": "101"}  # for sale only; the 30x categories are rentals


def homes_url(pref, p, kind="land"):
    """pref = "region/prefecture", kind = land or houses. Cheapest first; GET parameters work as well as the form."""
    return "https://www.homes.co.jp/akiyabank/%s/?sort=price_asc&categories%%5B%%5D=%s%s" % (
        pref, HOMES_CATEGORIES[kind], "&page=%d" % p if p > 1 else "")


def homes_m2(text):
    m = re.match(r"\s*([\d,.]+)\s*(m²|m2|㎡|坪)", text or "")
    if not m:
        return None
    v = num(m.group(1))
    return v * 3.305785 if (v and m.group(2) == "坪") else v


def parse_homes(html, pref, kind="land"):
    soup = BeautifulSoup(html, "html.parser")
    boxes = soup.select(".sec-resultList .mod-result-bukkenBox")
    if not boxes:
        title = soup.title.get_text() if soup.title else ""
        return [] if "空き家バンク" in title else None  # a real page with no results, or a block page
    out = []
    for b in boxes:
        a = b.select_one('a[href*="/akiyabank/b-"]')
        if not a:
            continue
        spec = {dt.get_text(strip=True).lstrip("・"): dd.get_text(" ", strip=True)
                for dt, dd in zip(b.select(".specText dt"), b.select(".specText dd"))}
        price = yen(spec.get("価格"))
        if price is None:
            continue
        cat = b.select_one(".categoryTag")
        addr = b.select_one(".bukkenTitle .address")
        point = b.select_one(".pointText p")
        m2 = homes_m2(spec.get("土地面積"))
        name = addr.get_text(" ", strip=True) if addr else ""
        out.append({
            "source": "homes",
            "country": "JP",
            "region": spec.get("所在地", ""),
            "title": ("House: " if kind == "houses" else "Land: ") + (name or spec.get("所在地", "")),
            "description": " | ".join(x for x in ((cat.get_text(strip=True) if cat else ""),
                                                  (point.get_text(" ", strip=True).replace("Point", "", 1).strip()
                                                   if point else "")) if x),
            "price": price,
            "currency": "JPY",
            "acres": (m2 / ACRE_M2) if m2 else None,
            "lat": None, "lon": None,
            "url": a["href"].split("?")[0],
            "kind": kind,
        })
    return out


def crawl_homes(br, store, pref, a, kind="land"):
    return crawl_search(br, store, "homes", pref, a, homes_url, parse_homes, kind)
