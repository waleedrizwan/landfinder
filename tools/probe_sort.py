import json, re, time
import os, sys; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from chrome import Chrome
B = "https://www.properstar.com/paraguay/buy/land-plot"
TRY = ["/price-per-area-low-to-high", "/price-per-sqm-low-to-high", "/price-per-m2-low-to-high",
       "/area-high-to-low", "/land-area-high-to-low", "/size-high-to-low",
       "/price-low-to-high?landArea.min=40000", "/price-low-to-high?area.min=40000", "/price-low-to-high?land.min=40000"]
pg = Chrome(["--disable-blink-features=AutomationControlled", "--lang=en-US"])
try:
    for t in TRY:
        pg.goto(B + t); time.sleep(3.5); pg.wait_load(15)
        m = re.search(r"window\.__INITIAL_STATE__\s*=\s*(\{.*?\});?\s*</script>", pg.html(), re.S)
        if not m: print(t, "no state", pg.url()); continue
        st = json.loads(m.group(1))["search"]; d = st["currentDescriptor"]
        f = {k: v for k, v in d.get("filters", {}).items() if v and v != {'min': None, 'max': None}}
        rows = []
        for l in st["results"]["listings"][:4]:
            pv = (l.get("price") or {}).get("values") or [{}]
            a = l.get("area") or {}
            rows.append((pv[0].get("value"), a.get("land"), (a.get("unit") or {}).get("id")))
        print(t, "| sort", d.get("sort"), "| filters", f, "| total", st["results"]["total"], "|", rows)
finally:
    pg.close()
