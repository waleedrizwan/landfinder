"""Flags: what makes a price doubtful (monthly rents, down payments, prices per m2, auctions, shares, burial plots...)."""
import re

from ..text import num
from .kinds import special_tags

# English, French and Spanish, plus the OLX languages: Polish, Ukrainian/Russian, Romanian, Bulgarian, Portuguese, Uzbek
PAYMENT_RX = re.compile(r"(\d\s*(?:/\s*)?month\b|/\s*mo\b|/\s*month|per month|a month|monthly|\$\s*\d+\s*down|down payment"
                        r"|cuotas|anticipo|financiad|financiaci|\braty\b|розстроч|рассроч|presta[çc][õo]es)", re.I)
WANTED_RX = re.compile(r"^\s*(wanted|wtb|looking for|iso\b|in search of|i will buy|will buy|kupi[eę]\b|куплю|cump[aă]r\b|compro\b|busco\b|procuro\b)", re.I)
CLAIM_RX = re.compile(r"\b(access deeds?|membership|timeshare|mining claims?|lode claims?|placer claims?|gold claims?|mineral claims?|mineral rights?|unpatented|lode gold|mining|prospecting)\b", re.I)
LEASE_RX = re.compile(r"(rent[- ]to[- ]own|\bfor lease\b|\bto let\b|\bp/m\b|\bpcm\b|\b(?:sub-?)?lease[ds]?\b|\bleasing\b|\bleasehold\b|\bground rent\b|\bfor rent\b|\brental\b|\brenting\b"
                      r"|\b(?:and|or|&|/)\s*rent\b|à louer|\btenants?\b|/\s*month|\bmonthly\b|en alquiler|se alquila|\balquiler\b|\barriendo\b"
                      r"|dzier[żz]aw|wynaj[eę]|do wynaj|оренд|аренд|\bздам\b|\bздаю\b|\bсдам\b|\bсдаю\b|под наем|[iî]nchiri|arrend|\balug|\bijara"
                      # Mexican agencies write "renta" for rent ("Terreno en venta o renta"); Properstar translates it as "sale and rent"
                      r"|\ben renta\b|\bse renta\b|\brentar\b|\brenta\b|\bse rentan\b"
                      # Turkish, Italian, German, Dutch, Czech and Croatian rentals
                      r"|kiral[ıi]k|\baffitt|\bmiete\b|vermiet|\bte huur\b|pron[aá]jem|\bnajam\b|iznajm"
                      # Ukrainian/Russian "is being let" ("Здається будинок"), Bulgarian "отдава се" and holiday lets by the
                      # night, Bolivian anticrético (a deposit for the use of a house, handed back at the end)
                      r"|\bзда[єе]ться|\bсда[её]тся|(?<!да )\bсе отдава\b|\bотдавам\b|anticr[eé]tic"
                      # commercial space quoted the way leases are: "$17.50/sf/yr", "NNN"
                      r"|/\s*(?:sf|sq\.?\s?ft\.?)\s*/\s*(?:yr|year|mo|month)\b|\bper (?:sq\.?\s?ft\.?|square foot) per (?:year|month)\b|(?-i:\bNNN\b)|\btriple net\b"
                      # a home whose land is rented: mobile homes on a park pad, cottages on leased lots
                      r"|(?<!no )(?<!no pad or )(?<!no lot or )\b(?:pad|lot|site) (?:rent|fees?)\b|\bterrain lou[ée])", re.I)
# Japanese leasehold (借地権付き): the house is sold, the land under it stays rented. Only the title counts: descriptions
# say "賃貸も可能" (could also be rented out) about land that is for sale.
JP_LEASEHOLD_RX = re.compile(r"借地")
# the bare word in a title ("Private Unit - Casa Dojolu — Rent"); descriptions say "rent it out" about land for sale
RENT_TITLE_RX = re.compile(r"\brent\b|\brenta\b|\balquiler\b|\baluguel\b|\bwynajem\b|\bаренда\b|\bоренда\b", re.I)
RENT_TITLE_UNDER_USD = 15000
# REALTOR.ca feeds commercial land for lease into Kijiji's land-for-sale section, priced at the monthly rent, with nothing
# in the ad saying so ("Great functional open space in an industrial area", CAD 5,000). An agent's industrial or commercial
# lot in Canada doesn't sell for that; a real sale ad talks of buyers, offers or the seller.
REALTOR_RX = re.compile(r"\(id:\d+\)|MLS®|\bMLS\b")

LEASE_USE_RX = re.compile(r"\b(industrial|commercial|development land|storage|parking|warehouse|retail|offices?|business|employment"
                           r"|yard space|open space|laydown|outdoor storage)\b", re.I)
SALE_WORDS_RX = re.compile(r"\b(purchas\w*|buyers?|sellers?|all offers|offers? to purchase|sale|sold|own(?:ership)?|invest\w*|title|deed|taxes)\b", re.I)
KIJIJI_LEASE_UNDER_USD = 8000  # the leases seen run CAD 5,000-8,500 a month; Prairie-town commercial lots sell from ~CAD 15,000
PER_UNIT_RX = re.compile(r"(\bx|\bper|\bpor|/|\bel|\ble|\bpar|\bthe)\s*(m2\b|m²|mt2|mts2|metro\b(?!\s*(?:area|region|city|station|stop|line|bus|rail|access|transit))|sq\.?\s*m\b|vara|acre\b|ac\b|hect|ha\b|sotk|square met)"
                         r"|(?:(?:\bza|\bза|\bpe|\bper|\bx)\s+|/\s*)(?:1\s*)?(m2\b|m²|mp\b|mkw\b|m\s*kw\b|metr|сот|м2|м²|кв\.?\s*м|ar\b|ara\b"
                         r"|га\b|гектар|hektar|hectar|ha\b|dekar|декар|дка\b)"
                         r"|\bна\s+(?:1\s*)?(?:декар|дка\b|сотк|кв\.?\s*м|м2|м²)"  # Bulgarian "цена на декар"
                         r"|\b(?:por|x|c/)\s*(?:manzana|mz)\b"  # Central American "precio por manzana" (0.7 ha)
                         r"|\$\s?\d[\d.,]*\s*k?\s*(?:an|a|per|/)\s*(?:acre\b|ac\b|hectare|ha\b|m2\b|m²)"  # "$1,500 an acre", "$1,500/ac"
                         r"|\b(?:so|su)[‘'ʻ’`]?t(?:ig[‘'ʻ’`]?i|ixi|kasi)\s*\$?\s*\d|сотк[аи]\s*[-–—:]?\s*\$?\s*\d", re.I)  # Uzbek/Russian "its sotka [costs] 500"
# "1/8 udziału", "udział 1/4 w prawie własności", "1/2 interest": only part of the property is for sale
SHARE_RX = re.compile(r"(\b\d+\s*/\s*\d+\s*(?:udzia|cz[eę][sś]ci|w drodze|w prawie|частк|долю|доли|долі|share|interest)|udzia[łl]\w*\s+\d+\s*/\s*\d+|\(\s*1\s*/\s*\d+\s*\)"
                      r"|^\s*udzia[łl]|sprzeda\w*\s+udzia[łl]|udzia[łl]\w*\s+w\s+(?:działk|nieruchom|grunc|prawie)"
                      # "1/3 Ruína em ...", "Cota de 5/16 din casa", "1/2 идеална част от къща"
                      r"|^\s*[1-9]\s*/\s*(?:[2-9]|[1-9]\d)\s(?!\s*-?\s*(?:acres?|ac\b|ha\b|hect|miles?|mi\b|sq|m2|m²|lots?|sections?|of an? acre))|\bcota(?:\s*-?\s*parte|\s+de\s+\d)|\bquota[- ]parte|идеалн\w*\s+част)", re.I)  # not "+ udział w drodze"
# timeshare weeks and resort fractions ("1/4 share ownership suite", "Fractional Ownership cottage", "50% Undivided
# Ownership"): anywhere in the text, since the title is usually just the address
FRACTION_RX = re.compile(r"\btime[- ]?shar\w+|\bfractional (?:ownership|interest|share|land share)|\b(?:quarter|half|full)[- ]share\b"
                         r"|\b1/\d+\s*(?:th\s+)?(?:share|ownership|fractional|undivided|interest)\b|\bshare ownership\b"
                         r"|\d+\s?%\s+undivided|\bundivided\s+(?:\d+\s*/\s*\d+\s+|\d+\s?%\s+|one[- ]\w+\s+)?(?:interest|ownership|share)\b", re.I)
# French/Belgian viager, Italian nuda proprietà: the price is a down payment ("bouquet") or excludes the right to live there
ANNUITY_RX = re.compile(r"\bviager|\blife annuity|\brente viag[eè]re|\bnue[- ]propri[ée]t[ée]|\bnuda propriet[aà]|\bbare ownership\b|\blijfrente", re.I)
# a cabin, kiosk or trailer sold on its own, for the buyer to haul away
MOVE_RX = re.compile(r"(?<!prepare )\b(?:to|must) be (?:moved|relocated)\b|\b(?:buyer|purchaser) (?:to|must|will) (?:move|relocate)\b"
                     r"|\bà déménager\b", re.I)
# Polish static caravans ("domek holenderski na kołach"): in the title only, since plots are sold with one standing on them
MOVE_TITLE_RX = re.compile(r"holendersk|\bna kołach\b|\bprzyczep\w* kemping|\bdom(?:ek|ki) mobiln", re.I)
ALLOTMENT_RX = re.compile(r"\brod\b|ogr[oó]d\w*\s+działkow|działkow\w*\s+ogr[oó]d", re.I)  # Polish allotment gardens (ROD)
CEMETERY_RX = re.compile(r"cemit[eé]rio|sepultur|jazigo|cementerio|cmentarz|cimitir|кладбищ|цвинтар|гробищ|\bnicho\b|b[oó]veda"
                         r"|cemetery\s+(?:plots?|lots?|spaces?|sites?)|private cemetery|burial|\bgrave\b|columbari", re.I)
# Central American memorial parks ("Lote en Camposanto La Piedad", "Jardines del Recuerdo", "espacio para 3 tumbas"),
# read in the title and description of a grave-sized or cheap plot only: Camposanto is also a town near Modena
MEMORIAL_RX = re.compile(r"campo\s*santo|\btumbas?\b|\btombs?\b|\bnichos?\b|jard[ií]n\w* del recuerdo|jard[ií]n de paz"
                         r"|gard\w+ of (?:the )?remembrance|burial (?:niche|plot|space)", re.I)
NEAR_RX = re.compile(r"\b(near|next to|close to|junto|perto|cerca|frente|al lado|l[aâ]ng[aă]|около|біля|возле|koło|obok|przy|rua|calle|strada|ulica|ul\.|вул|ул\.)", re.I)
USD_IN_TEXT_RX = re.compile(r"(?:usd|u\$s|us\$|u\$d|d[oó]lares)\s*([\d.,]{3,})", re.I)  # "Lote ... Usd 880.000" priced in pesos


def placeholder_price(p):
    if p is None:
        return False
    d = str(int(p)) if float(p).is_integer() else ""
    return p <= 100 or (len(d) >= 3 and len(set(d)) == 1) or d in ("1234", "12345", "123456")


# one exact price under $5,000 on 5+ different-size plots is a placeholder or a per-m2 price, not a real total
PLACEHOLDER_UNDER_USD, PLACEHOLDER_SIZES = 5000, 5
AUCTION_RX = re.compile(r"\b(auction|tender|bid|starting bid)\b|przetarg|licytac|licita[tț]i|аукці|аукци|\bторги\b|subasta|leil[aã]o|leilões|all'asta|\basta giudiziaria", re.I)


def burial_plot(title):
    m = CEMETERY_RX.search(title or "")
    return bool(m) and not NEAR_RX.search(title[max(0, m.start() - 20):m.start()])  # "Rua do Cemitério" is a street


# sites where owners really do sell (or give away) houses and land for next to nothing, so a tiny or round price
# is the price: Japanese owners of empty houses pay to keep them and will take ¥0 or ¥10,000 to be rid of them
CHEAP_IS_REAL = ("ieichiba", "homes")
AKIYA = ("ieichiba", "homes")  # empty houses rank with the land: on these sites the house is what you buy
# Homes listed at a monthly rent: a sale is never under $40 per m2 of floor space (a Bulgarian village house at
# EUR 3,000 for 80 m2 is $44), while rents run $5-30 per m2 a month; a Manhattan rent is higher per m2, but no home
# in a rich country sells for under $10,000. Cheap ruins in Portugal, Italy, Spain, France and the Balkans are real,
# so those countries aren't on the list; Japan's empty houses are handled by CHEAP_IS_REAL.
HOUSE_MIN_USD_M2, HOUSE_FLOOR_USD = 40, 10000
# Under this, the house listings seen were holiday lets, monthly rents, placeholders ("T3 house, garden, garage" at
# EUR 1,300) and cabins sold without land; a ruin sold as a ruin can really cost this little, so those stay.
HOUSE_ANYWHERE_USD = 3000
PRICEY_COUNTRIES = set("US CA AU NZ GB IE DE NL BE LU AT CH DK SE NO FI IS SG HK AE QA KW IL KR AW KY BM".split())


def flag(rec):
    f = []
    usd, acres = rec.get("price_usd"), rec.get("acres")
    real = rec.get("source") in CHEAP_IS_REAL
    # title_en: the English translation of a non-English title (see add_english), so English checks apply to it too
    text = " ".join(str(rec.get(k) or "") for k in ("title", "title_en", "description"))
    if WANTED_RX.search(rec.get("title") or "") or WANTED_RX.search(rec.get("title_en") or ""):
        f.append("wanted ad - not a listing")
    if usd is not None and usd < 300 and not real:
        f.append("price too low - likely monthly payment or per-m2 price")
    elif usd is not None and usd < 2000 and PAYMENT_RX.search(text):
        f.append("may be payment plan price")
    if CLAIM_RX.search(text):
        f.append("mining claim/mineral rights/access deed - not land ownership")
    if SHARE_RX.search(rec.get("title") or "") or SHARE_RX.search(rec.get("title_en") or "") or FRACTION_RX.search(text):
        f.append("share of a property - not the whole plot")
    if ANNUITY_RX.search(text):
        f.append("share of a property - life annuity or bare ownership, not the full price")
    if MOVE_RX.search(text) or MOVE_TITLE_RX.search(rec.get("title") or ""):
        f.append("building only - to be moved, no land")
    if (burial_plot(rec.get("title")) or burial_plot(rec.get("title_en"))
            or (((acres or 0) < 0.01 or (usd or 0) < 10000) and MEMORIAL_RX.search(text))):
        f.append("burial plot - not land you can use")
    if usd and (rec.get("currency") or "USD") != "USD":
        if any((num(n.replace(".", "")) or 0) > usd * 3 for n in USD_IN_TEXT_RX.findall(rec.get("title") or "")):
            f.append("wrong currency - the title gives a much higher US dollar price")
    if rec.get("source") == "olx" and rec.get("country") == "PL" and ALLOTMENT_RX.search(text):
        f.append("allotment garden plot - usage rights, not land ownership")
    house = (rec.get("kind") == "houses" and rec.get("source") not in AKIYA) or "homes-for-sale" in (rec.get("url") or "")
    if house:
        f.append("house listing - not vacant land")
    # a home priced at a few dollars per m2 of floor, or a few thousand dollars where no home sells for that, is a
    # monthly rent fed to the site as a sale (MLS leases on Properstar, "1020 Vail View Drive" timeshare weeks)
    if usd and rec.get("living_m2") and usd / rec["living_m2"] < HOUSE_MIN_USD_M2 and not real:
        f.append("lease/rental - under $%d per m2 of floor space is a monthly rent, not a house price" % HOUSE_MIN_USD_M2)
    elif house and usd is not None and usd < HOUSE_FLOOR_USD and rec.get("country") in PRICEY_COUNTRIES and not real:
        f.append("lease/rental - no home in this country sells for under $%s; this is a monthly rent" % format(HOUSE_FLOOR_USD, ","))
    if (house and usd is not None and usd < HOUSE_ANYWHERE_USD and not real and "lease/rental" not in "; ".join(f)
            and "ruin" not in special_tags(rec)):
        f.append("price too low for a house - likely a rent, a deposit or a placeholder")
    if rec.get("source") == "kijiji" and usd is not None and usd < 3000:
        f.append("price too low for Canada - likely a deposit, lease or placeholder")
    elif (rec.get("source") == "kijiji" and usd is not None and usd < KIJIJI_LEASE_UNDER_USD and REALTOR_RX.search(text)
          and LEASE_USE_RX.search(text) and not SALE_WORDS_RX.search(text)):
        f.append("lease/rental - a REALTOR.ca commercial lot at a monthly rent, not a sale price")
    if rec.get("source") in ("properstar", "encuentra24") and usd is not None and usd < 1500:
        f.append("price may be per m2/acre/hectare (agency listing under $1,500)")
    titles = " | ".join(str(rec.get(k) or "") for k in ("title", "title_en"))
    # a bare "rent" in the title counts at a rent-sized price; above that it's "rent it out" about an income property
    if (LEASE_RX.search(text) or (usd is not None and usd < RENT_TITLE_UNDER_USD and RENT_TITLE_RX.search(titles))
            or JP_LEASEHOLD_RX.search(rec.get("title") or "")):
        f.append("lease/rental - not a sale price")
    if placeholder_price(rec.get("price")) and not real:
        f.append("placeholder price")
    if PER_UNIT_RX.search(text):
        f.append("price may be per m2/acre/hectare")
    if AUCTION_RX.search(text):
        f.append("auction/tender - price may be a minimum bid")
    if not acres:
        f.append("no land area listed")
    elif rec.get("usd_per_acre") is not None and rec["usd_per_acre"] < 10 and not f and not real:
        f.append("check: under $10/acre")
    return "; ".join(f)


# flags that don't stop a listing from showing on the site: a missing area, and (from a house search) being a house
OK_FLAGS = ("no land area listed", "house listing - not vacant land")


def believable_flags(flags):
    return all(f in OK_FLAGS for f in (flags or "").split("; ") if f)


DOWN_RX = re.compile(r"\$\s?([\d,]+(?:\.\d\d)?)\s*(?:down\b|dp\b|deposit|to start|and take over)", re.I)
CASH_RX = re.compile(r"(?:(?:only|just|cash price(?: of| is)?|full price(?: of| is)?|total price(?: of| is)?|price(?: is)?:?|asking|for)\s*\$\s?([\d,]{3,}))"
                     r"|(?:\$\s?([\d,]{3,})\s*(?:cash|total|full price|obo|firm|or best))", re.I)
FINANCE_RX = re.compile(r"\b(seller financ|owner financ|financing available|down payment|\bdown\b|per month|/mo\b|monthly)", re.I)

MONTH_RX = r"\s*(?:/|per|a|each|pcm|p/m)?\s*(?:mo\b|month|p/m\b|pcm\b|pm\b)"
# the word every match of the price-per-month patterns below ends in: without one in the text, neither can match, so
# the pattern built from each listing's price (one regex compile per price) is skipped
MONTH_WORD_RX = re.compile(r"mo\b|month|p/m\b|pcm\b|pm\b", re.I)


def monthly_rent(rec):
    """True when the text quotes the listing's own price as a monthly amount: '4,500 per month', '4500 p/m',
    '$4,500 a month'. Only the price itself counts, so a sale that mentions taxes of $50 a month stays a sale."""
    p = rec.get("price")
    if not p:
        return False
    text = " ".join(str(rec.get(k) or "") for k in ("title", "title_en", "description"))
    if not MONTH_WORD_RX.search(text):
        return False
    amt = re.escape("{:,.0f}".format(p)).replace(",", ",?")
    return bool(re.search(r"(?<![\d.])\$?\s?%s(?!\d)%s" % (amt, MONTH_RX), text, re.I))


def fix_down_payment(rec):
    """Some sellers enter the down payment as the price ('Only $2,700 Cash! ... $380 down').
    Swap in the real cash/total price from the text; return True if the price is a down payment."""
    p = rec.get("price")
    if not p:
        return False
    text = " ".join(str(rec.get(k) or "") for k in ("title", "description"))
    downs = {num(m) for m in DOWN_RX.findall(text)}
    amt = re.escape("{:,.0f}".format(p)).replace(",", ",?")
    if "$" in text and MONTH_WORD_RX.search(text) and re.search(r"\$\s?%s\s*(?:/|per|a|each)?\s*(?:mo\b|month)" % amt, text, re.I):
        return True  # the listed price is the monthly payment
    if p not in downs and not (p < 3000 and FINANCE_RX.search(text)):
        return False
    totals = [num(a or b) for a, b in CASH_RX.findall(text)]
    totals = [t for t in totals if t and t >= p * 1.5]
    if totals:
        rec["listed_price"] = p
        rec["price"] = min(totals)
        return False
    return p in downs or bool(re.search(r"\$\s?%s\s*down" % re.escape("{:,.0f}".format(p)), text, re.I))
