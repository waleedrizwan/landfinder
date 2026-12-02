import time
from bs4 import BeautifulSoup
import os, sys; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from chrome import Chrome
urls = sys.argv[1:]
pg = Chrome(["--disable-blink-features=AutomationControlled", "--lang=en-US", "--window-position=-3000,-3000",
             "--window-size=1366,900"])
try:
    for u in urls:
        pg.goto(u); time.sleep(4)
        soup = BeautifulSoup(pg.html(), "lxml")
        print("=====", u[-30:], "|", pg.title()[:80])
        for s in soup.find_all("script", type="application/ld+json"):
            txt = (s.string or "")
            if '"offers"' in txt or '"price"' in txt: print("LD:", txt[:500])
        body = soup.get_text(" ", strip=True)
        i = body.find("Description")
        print("DESC:", body[i:i+700] if i >= 0 else body[:400])
finally:
    pg.close()
