"""Ieichiba (家いちば): Japanese owners selling empty houses (akiya) and land themselves, often for under ¥1M (plain HTTP)."""
import re

from bs4 import BeautifulSoup

from ..monitor import STOP, log, note_block, page_title
from ..scrape.search import try_search
from ..text import ACRE_M2, num

# The listings are grouped in price bands, newest first; we take every live listing up to ¥100M (about $630k).
IEICHIBA_BANDS = ("0-100manyen", "100-200manyen", "200-1000manyen", "1000-10000manyen")

YEN_RX = re.compile(r"(?:([\d,.]+)\s*億)?\s*(?:([\d,.]+)\s*万)?\s*(?:([\d,]+))?\s*円")
JP_LAND_RX = re.compile(r"(?:土地|敷地|(?<![物床築有])面積)[^\d\n]{0,8}([\d,]+(?:\.\d+)?)\s*(㎡|m2|m²|平米|平方メートル|坪)")
# a building on the plot ("住宅地", a residential area, and "別荘を建てたい", to build a holiday home, don't count)
JP_HOUSE_RX = re.compile(r"建物(?:面積)?\s*[：:]?\s*[\d,.]+\s*(?:㎡|m2|m²|坪)|空き家|空家|古家|古屋|中古住宅|家屋|戸建|平屋|古民家|母屋"
                         r"|住宅付|家付|築\d+年|昭和\d+年築|平成\d+年築|築古|住宅です|和風住宅|建てた(?:家|住宅|和)")
JP_BARE_RX = re.compile(r"更地|何も建っておらず|建物はありません|建物なし")  # cleared land, nothing standing


def yen(text):
    """'1,980万円' -> 19800000, '1億2,000万円' -> 120000000, '0円' -> 0; None when there's no price ('応相談')."""
    m = YEN_RX.search(text or "")
    if not m or not any(m.groups()):
        return None
    oku, man, en = (num(g) or 0 for g in m.groups())
    return oku * 1e8 + man * 1e4 + en


def jp_acres(text):
    """Land area from a Japanese description: '土地：1,000.82㎡' or '土地 120坪' (1 tsubo = 3.30579 m²)."""
    m = JP_LAND_RX.search(text or "")
    if not m:
        return None
    v = num(m.group(1))
    return v * (3.30579 if m.group(2) == "坪" else 1) / ACRE_M2 if v else None


def parse_ieichiba(html):
    """Live listings on an Ieichiba page: (listings, how many cards the page had, ended ones included)."""
    soup = BeautifulSoup(html, "lxml")
    cards = soup.select("a.property__list-item")
    out = []
    for c in cards:
        if c.select_one(".property__list-publication-ended-image-main"):
            continue  # sold or withdrawn
        el = c.select_one(".property__list-item-price")
        price = yen(el.get_text(" ", strip=True)) if el else None
        if price is None:
            continue
        get = lambda sel: re.sub(r"\s+", " ", (c.select_one(sel) or BeautifulSoup("", "lxml")).get_text(" ", strip=True))
        title, desc = get(".property__list-item-heading h3"), get(".property__list-item-body").replace("もっと見る", "").strip()
        addr = c.select_one(".property__list-item-address")
        region = re.sub(r"\s+", " ", "".join(addr.find_all(string=True, recursive=False))).strip() if addr else ""
        out.append({
            "source": "ieichiba",
            "country": "JP",
            "region": region,
            "title": title,
            "description": desc[:1500],
            "price": price,
            "currency": "JPY",
            "acres": jp_acres(desc),
            "lat": None, "lon": None,
            "url": "https://www.ieichiba.com" + c["href"].split("#")[0],
            "kind": "houses" if JP_HOUSE_RX.search(title + " " + desc) and not JP_BARE_RX.search(title + " " + desc) else "land",
        })
    return out, len(cards)


def crawl_ieichiba_band(fetch, store, sid, band):
    total_new = 0
    for p in range(1, 101):  # a band has a few hundred listings, 10 a page; it ends with an empty page
        if STOP.is_set():
            break
        url = "https://www.ieichiba.com/tags/%s%s" % (band, "/page/%d" % p if p > 1 else "")
        if url in store.done:
            continue
        html = fetch.get(url)
        if not html:
            store.stop(sid, "fetch failed")
            break
        recs, n = parse_ieichiba(html)
        if not n and p == 1:  # the first page of a band always has cards: this is a block or error page
            log("ieichiba %s: no listings on the first page (blocked?), skipping the band" % band)
            note_block("ieichiba", "no data", url, page_title(html), "http")
            store.stop(sid, "fetch failed")
            break
        total_new += store.page(sid, url, recs)
        if not n:
            store.stop(sid, "end of results")
            break
    return total_new


def crawl_ieichiba(fetch, store, a):
    for i, band in enumerate(IEICHIBA_BANDS, 1):
        sid = "ieichiba " + band
        total_new = try_search(store, sid, lambda: crawl_ieichiba_band(fetch, store, sid, band))
        if STOP.is_set():
            return
        log("ieichiba   [%d/%d] %-28s +%d listings" % (i, len(IEICHIBA_BANDS), band, total_new))
