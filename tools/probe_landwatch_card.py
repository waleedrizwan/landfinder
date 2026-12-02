import re, time
from bs4 import BeautifulSoup
import os, sys; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from chrome import Chrome
url = "https://www.landwatch.com/michigan-land-for-sale/sort-price-low-high"
pg = Chrome(["--disable-blink-features=AutomationControlled", "--lang=en-US", "--window-position=-3000,-3000",
             "--window-size=1366,900"])
try:
    pg.goto(url); time.sleep(5)
    soup = BeautifulSoup(pg.html(), "lxml")
    cards = soup.select("div[data-qa-placard]")
    print("cards", len(cards))
    for c in cards[:8]:
        a = c.find("a", href=re.compile(r"/pid/\d+"))
        print("----", a["href"][-30:] if a else None)
        print(c.get_text(" | ", strip=True)[:300])
        for s in c.find_all("script", type="application/ld+json"):
            print("LD:", (s.string or "")[:600])
finally:
    pg.close()
