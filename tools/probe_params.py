import json, re, time
import os, sys; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from chrome import Chrome
BASE = "https://www.properstar.com/bulgaria/buy/land-plot/price-low-to-high"
GUESSES = ["?price.min=500", "?price-min=500", "?minprice=500", "?priceMin=500", "?pmin=500",
           "?price=500-", "?min-price=500"]
pg = Chrome(["--disable-blink-features=AutomationControlled", "--lang=en-US"])
try:
    for g in GUESSES:
        pg.goto(BASE + g)
        time.sleep(3.5)
        pg.wait_load(20)
        time.sleep(1.5)
        html = pg.html()
        m = re.search(r"window\.__INITIAL_STATE__\s*=\s*(\{.*?\});?\s*</script>", html, re.S)
        if not m:
            print(g, "no state", pg.url()); continue
        st = json.loads(m.group(1))["search"]
        pr = st["currentDescriptor"]["filters"].get("price")
        res = st["results"]
        first = [l["price"]["values"][0]["value"] for l in res["listings"][:3] if l.get("price", {}).get("values")]
        print(g, "->", pg.url().replace(BASE, ""), "filter", pr, "total", res["total"], "first", first)
finally:
    pg.close()
