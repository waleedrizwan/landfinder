"""Numbers and land areas read out of text."""
import math, re

ACRE_M2 = 4046.8564224


def num(s):
    """float of '1,250' or 3.5; None for text, and for nan/inf (which would reach data.json as NaN, which no
    browser's JSON.parse accepts: one such value takes the whole site down)."""
    try:
        v = float(str(s).replace(",", "").strip())
    except Exception:
        return None
    return v if math.isfinite(v) else None


def safe_url(u):
    """Only http(s) links go on the site: a listing URL is put in an href as-is, so any other scheme
    (javascript:, data:) copied from a listing site would run or render in the visitor's browser."""
    return isinstance(u, str) and u.startswith(("http://", "https://"))


def csv_list(s, default):
    return [x.strip() for x in s.split(",") if x.strip()] if s else default


SQFT = r"(?:sq\.?\s*ft|sqft|square\s*feet|ft²|ft2)"
# a building's floor area or minimum size, which isn't the lot size: "2,500 sq. ft. of living space",
# "1,200 sq ft bungalow", "home must be a minimum of 1100 sq ft"
FLOOR_AREA_RX = re.compile(r"\b(?:minimum|min\.|at least)\s+(?:of\s+)?\d[\d,]*\.?\d*\s*" + SQFT +
                           r"|\d[\d,]*\.?\d*\s*" + SQFT + r"\.?\s*(?:of\s+)?(?:living|finished|heated|house|bungalow"
                           r"|cottage|cabin|chalet|shop|garage|barn|warehouse|greenhouse|office|dwelling|residence|interior"
                           r"|floor|home(?!\s*sites?)|building(?!\s+(?:lot|site|land)))")


def acres_from_text(text):
    """Pull a land area out of free text ('320 acres', '12.5 ha', '9,000 sq ft', '632 m²')."""
    if not text:
        return None
    t = re.sub(r"https?://\S+", " ", text.lower())  # a link's "-chemin-des-jardins-" doesn't make the text French
    t = FLOOR_AREA_RX.sub(" ", t)
    romance = bool(re.search(r"\b(de|des|la|le|du|à|superficie|terrain|terre|hectares? de|à vendre|venta|terreno)\b", t))
    # "1/4 acre", "2 1/2 acres" -> "0.25 acre", "2.5 acres" (otherwise the regex reads only the "4" or the "2")
    t = re.sub(r"\b(?:(\d+)\s+)?(\d+)\s*/\s*([1-9]\d*)(?=\s*(?:acres?|ac\b|hectares?|ha\b|hect))",
               lambda m: "%g" % (int(m.group(1) or 0) + int(m.group(2)) / int(m.group(3))), t)
    pats = [
        (r"((?:\d[\d,]*)?\.?\d+)\s*(?:acres?|ac\b|acre lot)", 1.0),
        (r"([\d][\d,]*\.?\d*)\s*(?:hectares?|ha\b|hect)", 2.4710538),
        (r"([\d][\d,]*\.?\d*)\s*" + SQFT, 1 / 43560.0),
        (r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|[\d][\d,]*\.?\d*)\s*(?:m²|m2\b|sq\.?\s*m\b|square\s*met)", 1 / ACRE_M2),
    ]
    for pat, factor in pats:
        m = re.search(pat, t)
        if m:
            raw = m.group(1).rstrip(".,")
            # "1.250 m²" and "1.250,00 m²": a dot thousands separator. No plot is 1.25 m², so this is safe for m²
            # (not for hectares, where "1.250 ha" may really be 1.25 ha)
            if factor == 1 / ACRE_M2 and re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", raw):
                raw = raw.replace(".", "").replace(",", ".")
            # "5,62 ha" and French/Spanish "1,140 hectare" use a decimal comma; no plot is "13,712" = 13.7 sq ft or m².
            # Only for hectares: "1,000 acres" is a thousand in every language, and "LA" (Louisiana) sets `romance`
            elif re.search(r",\d{1,2}$", raw) or (romance and factor > 1 and re.fullmatch(r"\d{1,3},\d{3}", raw)):
                raw = raw.replace(".", "").replace(",", ".")
            v = num(raw)
            if v and v > 0:
                return v * factor
    return None
