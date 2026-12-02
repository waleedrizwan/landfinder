"""What a listing is: vacant land, farmland, a house..., and whether it's a ruin, a castle or a church."""
import re

# What kind of property a listing is, for the site cards and results.csv. Every source is scraped from its
# land-for-sale section, so condos and townhouses don't come up: the question is what's on the land.
LANDWATCH_TYPES = {"homes": "house", "homesite": "building lot", "farms-and-ranches": "farmland", "horse-property": "farmland",
                   "recreational-property": "recreational", "hunting-property": "recreational", "timberland-property": "forest",
                   "commercial-property": "commercial", "lakefront-property": "waterfront"}  # anything else: vacant land
LANDWATCH_TYPE_RX = re.compile(r"-(%s)-for-sale/" % "|".join(LANDWATCH_TYPES))
LANDWATCH_BEDS_RX = re.compile(r"\|\s*\d+\s*(?:beds?|baths?)\s*\||\|\s*[\d,]+\s*sqft\s*\|", re.I)  # "| 3 beds | • | 1 baths |" on the card
# a word between "with" and the building that doesn't mean it's only an idea: "with room for a home", "this lot is perfect for a cabin"
_WORD = (r"(?:(?!(?:for|to|your|future|dream|potential|room|space|plenty|ideal|perfect|great|build|building|views?|access|of|no|"
         r"place|property|land|lot|parcel|acreage|tract|spot|site|area|para|pour|projet|proyecto|projeto|possib\w*|posibil\w*|"
         r"autoriza\w*|proiect|pentru|под|для|без|bez|pod|former|ruin\w*|collapsed|burn(?:ed|t)|бывш\w*|колишн\w*|паднал\w*|"
         r"срутен\w*|разрушен\w*)\b)\S+\s+)")
# a house, cabin or other home already on the plot ("with a log cabin", "z domem", "с домом", "uyi bor"), not one sellers
# suggest building: "build your dream cottage" or "perfect for a cabin" is still vacant land
HOUSE_RX = re.compile(
    r"\b(?:with|w/|includes?|including|plus|has|existing|this|there is|there's)\s+" + _WORD + "{0,5}?"
    r"(?:(?<!well )(?<!pump )(?<!court )(?<!tree )(?<!bath )(?<!guard )(?<!storage )(?<!green )(?<!hoop )(?<!hen )(?<!chicken )"
    r"(?<!dog )(?<!boat )(?<!club )(?<!pool )house|home|farmhouse|cabin|cottage|chalet|bungalow|camp|mobile home|manufactured home"
    r"|modular home|yurt|dwelling|residence)\b"
    # not "Cabin/Home Site", "home plans", "House Creek", nor a word cut off where LandWatch shortens the description ("home | $124,900")
    r"(?!\s*(?:/\s*\w+\s*)?(?:sites?|plans?|projects?|permits?|potential|lots?|owners?|community|building|construct\w*|materials?|kits?|to\b|allowed"
    r"|ok\b|friendly|welcome|permitted|hook-?ups?|pads?|parking|creek|road|rd|street|st|lane|ln|drive|dr|avenue|ave|way|trail|hollow"
    r"|ridge|lake|river|mountain|\|))"
    r"|\b(?:house|home|cabin|cottage|farmhouse|chalet|bungalow)\s+(?:was\s+)?(?:originally\s+)?built in (?:18|19|20)\d\d\b"
    r"|\bthe\s+(?:existing\s+|old\s+)?(?:house|home|cabin|cottage|farmhouse|chalet|bungalow|mobile home)\s+(?:is|has|was|needs|sits|features)\b"
    r"|\bfixer[- ]upper|\bhandyman special"
    r"|\bavec\s+" + _WORD + r"{0,3}?(?:maison|chalet|camp|roulotte|b[aâ]tisse|r[ée]sidence|cabane)\b"
    r"|\b(?:con|incluye)\s+" + _WORD + r"{0,3}?(?:casa|caba[ñn]a|vivienda)\b|\bcasa\s+(?:con|y|más)\s+terreno"
    r"|\bcom\s+" + _WORD + r"{0,3}?(?:casa|moradia|vivenda)\b|\b(?:moradia|casa|vivenda)\s+t\d\b"
    r"|\bz\s+" + _WORD + r"{0,3}?(?:domem|domkiem)\b|\bdom\s+z\s+(?:\S+\s+)?działk|\bzabudowan|\bsiedlisk(?:o|a|iem)\b"
    r"|\bз\s+" + _WORD + r"{0,3}?(?:будинком|будиночком|хатою)|\b(?:є|стоїть)\s+" + _WORD + r"?(?:будинок|хата)\b"
    r"|\bбудинок\s+з\s+(?:\S+\s+)?ділянк"
    r"|\bс(?:ъс)?\s+" + _WORD + r"{0,3}?(?:домом|домиком|къща|вила)\b|\b(?:есть|стоит|имеется)\s+" + _WORD + r"?(?:дом|домик)\b"
    r"|\bдом\s+(?:с|на)\s+(?:\S+\s+)?участк|\bжилой дом\b|\bстара къща"
    r"|\bcu\s+" + _WORD + r"{0,3}?(?:cas[aă]|caban[aă])\b"
    r"|\buyi\s+bor|\buy\s+bilan|\bhovlili\b|\bhovli\s+sotiladi|\d+\s*xonali\s+(?:uy|hovli)|уйи\s+бор|уй\s+билан"
    r"|(?:ҳовли|ховли)\s+(?:\S+\s+){0,2}сотилади", re.I)
# just before a building: it's planned, ruled out or the neighbour's ("move an existing home", "approval for a T4 house",
# "não ... com casa", "подходяща за изграждане на къща с двор", "граничи с къща")
PLANNED_RX = re.compile(r"\b(?:build|move|bring|place|put|add|call|make|for|para|pour|pentru|за|под|для|під|pod|projet\w*|proyecto|projeto|plans?"
                        r"|construc\w*|budow\w*|изграждане|строител\w*|строительств\w*|будівництв\w*|граничи\w*|рядом|поруч"
                        r"|possib\w*|posibil\w*|variant\w*|schimb\w*|exchange|обмен\w*|обмін\w*|troca|permuta"
                        r"|not?|não|sin|nu|без|bez|ні|нет)\W+(?:\S+\s+){0,3}$", re.I)


def has_house(text):
    return any(not PLANNED_RX.search(text[max(0, m.start() - 40):m.start()]) for m in HOUSE_RX.finditer(text))


# a plot in a dacha or garden cooperative (Kazakhstan, Ukraine, Uzbekistan), with or without a summer house
DACHA_RX = re.compile(r"\bдач[аиуеыі]\b|\bдачн|\bсадов\w*\s+(?:участ|товарищ|общест)|\bсадівн|\bсадовод|\bdacha\b", re.I)
COMMERCIAL_RX = re.compile(
    r"\bcommercial(?:ly)?[- ](?:vacant\s+)?(?:lot|land|property|parcel|zon\w*|use|building lot|development)|\bhighway commercial"
    r"|\bzoned (?:commercial|industrial|c-?\d)\b|\bindustrial[- ](?:lot|land|park|property|parcel|zon\w*|use)|\blight industrial|\bmixed[- ]use"
    r"|\bterrain (?:commercial|industriel)|\b(?:terreno|lote|uso|zona)s?\s+(?:comercial|industrial)|\bteren\s+(?:industrial|comercial)"
    r"|\b(?:działk\w*|teren\w*|grunt\w*)\s+inwestycyjn|\b(?:przemysłow|usługow|komercyjn)\w*"
    r"|\b(?:комерційн|промислов)\w*\s+(?:призначення|нерухом|ділянк|забудов|об)|\bпід\s+комерці"
    r"|\b(?:коммерческ|промышленн)\w*\s+(?:назначени|недвижим|участ|объект)|\bпод\s+(?:бизнес|коммерци)"
    r"|\bпромишлен|\bтърговск|\bиндустриал", re.I)
LOT_RX = re.compile(
    r"\b(?:building|residential|city|town|village|serviced|subdivision|condominium|house|cottage|duplex)[- ](?:lots?|sites?)\b"
    r"|\b(?:building|residential) land\b|\bvacant lots?\b|\bhome ?sites?\b|\blots? in (?:a |the )?(?:condominium|subdivision)"
    r"|\bzoned (?:residential|r-?\d)\b|\bservices? (?:at|to) the lot|\bterrain (?:r[ée]sidentiel|constructible|[àa] b[aâ]tir)|\blot r[ée]sidentiel"
    r"|\blotes?\b|\bloteamento|\bterrenos? urbanos?|\burbaniza|\bpara (?:construir|constru[cç][aã]o)"
    r"|\bbudowlan|\bpod zabudow|\bwarunk\w* zabudowy"
    r"|\bИЖС\b|\bІЖБ\b|\bИЖБ\b|\bпод\s+(?:строительств|дом\b|застройк)|\bдля\s+(?:строительств|будівництв)|\bпід\s+(?:забудов|будівництв)"
    r"|\bжитлов\w+\s+забудов|\bintravilan|\bconstruibil|\bloc de cas|\bteren de construc|\bpentru construc"
    r"|\bУПИ\b|\bурегулиран|\bв регулация|\bдворно място", re.I)
FARM_RX = re.compile(
    r"\bfarm(?:land|s)?\b(?![- ](?:road|rd|lane|ln|drive|dr|street|st|market))|\branch(?:land|es)?\b(?![- ]?(?:style|home|house|road|rd))"
    r"|\bpasture|\bhay ?field|\bcrop ?land|\btillable|\bagricultural|\borchard|\bvineyard"
    r"|\bferme\b|\bterres? agricoles?|\bfinca\b|\bchacra|\bestancia|\bganader|\bagr[ií]cola|\brancho\b|\bherdade|\br[uú]stic[oa]s?\b"
    r"|\bolival|\bvinha\b|\broln\w*|\brolnicz|\bgospodarstw|\błąk[aię]\b|\bpastwisk"
    r"|\bОСГ\b|\bсільськогосп|\bсільгосп|\bпа[йї]\b|\bфермер|\bсельхоз|\bКФХ\b|\bЛПХ\b|\bпашн|\bсенокос"
    r"|\bextravilan|\barabil|\bagricol|\bf[aâ]na[tț]|\bp[aă][sș]un|\blivad|\bземеделск|\bнив[аи]\b|\bливад|\bлозе\b|\bfermer", re.I)
REC_RX = re.compile(
    r"\brecreation(?:al)?[- ](?:lot|land|property|parcel|acreage)|\brec lot|\bhunting[- ](?:land|property|tract|camp|acreage|parcel|ground)"
    r"|\bcampground|\bterrain de camping|\brv (?:lot|park|site)\b|\brekreacyjn|\bletniskow|\bрекреац|\bбаза отдыха|\bдля отдыха", re.I)
FOREST_RX = re.compile(
    r"\btimber ?land|\btimber tract|\bwood ?lot|\bforest ?land|\bterre [àa] bois|\b[ée]rabli[èe]re|\bsugar ?bush|\bmaple bush"
    r"|\bdziałk\w* leśn|\bgrunt\w* leśn|\bleśn\w* działk|\bteren forestier|\bлісов\w+ ділянк|\bлесн\w+ участ|\bгорск\w+ (?:територ|имот|земя)", re.I)


def property_type(rec):
    """LandWatch's own category (from the URL, or a house when the card lists beds, baths or square feet), otherwise
    the first match in the title, its English translation and the description. Free: no Claude calls."""
    if rec.get("kind") == "houses":  # from a site's houses-for-sale section
        return "house"
    # Properstar's description is only "Land Plot for sale, <place>", and place names like "Finca Gloriana" would mislead
    keys = ("title", "title_en") if rec.get("source") == "properstar" else ("title", "title_en", "description")
    text = " ".join(str(rec.get(k) or "") for k in keys)
    if rec.get("source") == "landwatch":
        m = LANDWATCH_TYPE_RX.search(rec.get("url") or "")
        kind = LANDWATCH_TYPES[m.group(1)] if m else "vacant land"
        if kind != "house" and (LANDWATCH_BEDS_RX.search(text) or has_house(text)):
            return "land with house"
        return kind
    if has_house(text):
        return "land with house"
    for kind, rx in (("dacha plot", DACHA_RX), ("commercial", COMMERCIAL_RX), ("building lot", LOT_RX), ("farmland", FARM_RX),
                     ("recreational", REC_RX), ("forest", FOREST_RX)):
        if rx.search(text):
            return kind
    return "vacant land"


# Special listings for the site's "Ruins & castles" filter, from free keyword rules (no Claude calls). A listing can
# have several: a ruined chapel is a ruin and a church.
# ruin: a ruin, an abandoned or derelict building, or a fixer-upper that needs a full renovation
RUIN_RX = re.compile(
    r"\bruin(?:s|ed)?\b|\bderelict\b|\babandoned\s+(?:\S+\s+)?(?:house|home|farmhouse|building|property|church|chapel|school|cabin"
    r"|cottage|barn|mill|hotel|village|homestead)\b|\bfixer[- ]?upper|\bhandyman(?:'s)? special|\btear[- ]?down\b|\buninhabitable"
    r"|\bneeds?\s+(?:a\s+)?(?:complete|total|full|major|extensive|lots of|some)?\s*(?:renovation|restoration|rebuild\w*|tlc|work)\b"
    r"|\b(?:renovation|restoration) project|\bto (?:renovate|restore)\b"
    r"|\bruines?\b|\b[àa] (?:r[ée]nover|restaurer|r[ée]habiliter)\b|\babandonn[ée]e?s?\b"  # French
    r"|\b(?<!cop[áa]n )ru[ií]nas?\b|\b(?:para|a) (?:reformar|restaurar|rehabilitar|reconstruir|recuperar|remodelar|reabilitar)\b"
    r"|\babandonad[ao]s?\b|\bdevolut[oa]s?\b|\b(?:precisa|necessita) de obras\b"  # Spanish, Portuguese
    r"|\bruder[ei]\b|\bda ristrutturare\b|\bdiroccat\w*"  # Italian
    r"|\bruine\b|\b(?:renovierungs|sanierungs)bed[üu]rftig|\babri(?:ss|ß)objekt|\babbruchhaus"  # German
    r"|\bruin[aă]\b|\bdo (?:kapitalnego |generalnego )?remontu\b|\bdo rozbi[óo]rki\b|\bopuszczon\w*|\bpustostan"  # Polish
    r"|\bde (?:renovat|demolat|reabilitat)\b|\bnecesit[aă] (?:renovare|repara[țt]ii)\b|\babandonat[aă]?\b"  # Romanian
    r"|\b(?:під|под|на) (?:знос|снос|разбор|розбір)\b|\bруїн\w*|\bруин\w*|\bразвалин\w*|\bзанедбан\w*|\bзаброшен\w*"
    r"|\bпокинут\w*|\bаварі?[йи]н\w*|\b(?:требует|потребує|нуждае се от)\s+(?:капитального\s+|капітального\s+|основен\s+)?ремонт"
    r"|\bза (?:ремонт|събаряне|реконструкция)\b|\bизоставен\w*|\bпорутен\w*|\bсрутен\w*"  # Ukrainian, Russian, Bulgarian
    r"|\bsnosga\b|\bbuzib olish"  # Uzbek: for demolition
    r"|空き家|空家|古民家|廃屋|廃墟|要修繕|要リフォーム|老朽|雨漏り|床(?:が)?抜け|傷みが|劣化|要解体|取り壊し|解体(?:が|を)?前提", re.I)  # Japanese
# castle: a castle, château, manor house or palace. Not a place named after one ("Castle Rock, CO", "Castelo Branco",
# "Château-Richer", "for sale in Castelo, Brazil") or a street ("Rue du Château"). Only titles count: a description's
# castle is nearly always something else (the castle in town, "Golf du Manoir", "Castle & Associates Real Estate")
_PLACE_AFTER = r"(?!-|\s+(?-i:[A-Z])|\s+(?:de|do|da|dos|das|di|del|d')\b)"
CASTLE_RX = re.compile(
    r"\bcastles?\b(?!\s+(?:rock|dale|valley|hills?|creek|pines|park|peak|gate|danger|hayne|bay|road|rd|st|street|ave|lane|ln"
    r"|drive|dr|estates?|heights|crest|ridge|mountain|lake|view|point|county)\b)"
    r"|\bch[aâ]teaux?\b(?!-|\s+d'eau)|\bmanoir\b|\bmanor house\b|\bschloss\b|\bburg(?:anlage|ruine)\b"
    r"|\bcastel(?:o|lo)?\b(?!\s+(?:branco|novo|melhor|rodrigo|bom)\b)" + _PLACE_AFTER + r"|\bcastillo\b" + _PLACE_AFTER + r"|\bpal[áa]cio\b" + _PLACE_AFTER +
    r"|\bpalacete\b|\bdworek\b|\bconac\b|\bзамък\b|\bдворец\b|\bпалац\b", re.I)
# church: a church or chapel building for sale, not one nearby ("next to the church") or a street ("Church St")
CHURCH_RX = re.compile(
    r"\b(?:former|old|historic|converted|deconsecrated|decommissioned|abandoned|disused|redundant|vacant|stone|brick|wooden"
    r"|country|little|small|1[789]\d\ds?|century)\s+(?:\S+\s+)?(?:church|chapel|meeting ?house)\b"
    r"(?!\s+(?:rd|road|st|street|ave|lane|ln|drive|dr|hill|way|cemetery|camp)\b)"
    r"|\b(?:church|chapel)\s+(?:building|for sale|property|conversion|hall|sanctuary)\b|^\s*(?:church|chapel)\b(?!\s+(?:rd|road|st|street|hill))"
    r"|\bancienne?\s+(?:[ée]glise|chapelle|presbyt[èe]re)|\b[ée]glise\s+(?:d[ée]sacralis[ée]e|[àa] vendre)|\bchapelle\s+[àa] vendre"
    r"|\b(?:antigua|vieja|ex)[- ]?(?:iglesia|capilla)\b|\b(?:iglesia|capilla)\s+en venta\b"
    r"|\b(?:antiga|velha|ex)[- ]?(?:igreja|capela)\b|\b(?:igreja|capela)\s+(?:[àa] venda|para venda)\b"
    r"|\bex[- ]?chiesa\b|\bchiesa sconsacrata|\bchiesetta\b|\bentweihte kirche|\bkirche zu verkaufen"
    r"|\bdawn\w+\s+(?:ko[śs]ci[óo][łl]|kaplic|zb[óo]r)|\b(?:бывш|колишн)\w*\s+(?:церк|храм|костел|молитвен|часовн|каплиц)"
    r"|\b(?:fost[aă]|veche)\s+biseric|\bbiseric[aă]\s+de v[aâ]nzare|\bбивш\w*\s+(?:църква|храм|параклис)", re.I)
# just before a match: it's nearby, seen from the plot, ruled out or a sandcastle, not the property itself
NEARBY_RX = re.compile(r"(?:n['’]t|\b(?:near|nearby|next to|beside|behind|across from|opposite|close to|walk to|walking distance|minutes? (?:from|to)"
                       r"|from the|by the|views? (?:of|to)|overlook\w*|sand|bouncy|bounce|mayan?|roman|inca|ancient|archa?eolog\w*"
                       r"|no|not|without|não|sem|sin|nie|без|не|junto (?:a|ao|al)|perto d\w|cerca de\w*|frente a\w*|vista (?:para|al|a)\w*"
                       r"|(?:road|way|path|access) to|pr[eè]s d\w*|rue|route|chemin|avenue|all[ée]e|impasse|obok|blisko|koło|рядом|поруч|біля|возле|lâng[aă]|style\w*|styl\w*"
                       r"|w stylu|type|like|such as|interesse|como))\W+(?:\S+\s+){0,2}$", re.I)
# just after a match: a street or place name ("Chateau Drive", "Church Lane", "Pedro del Castillo 790", "Conac Archia")
AFTER_RX = re.compile(r"^(?:,\s*(?-i:[A-Z]{2})\b|\s+(?:place|pl|drive|dr|road|rd|street|st|avenue|ave|lane|ln|way|court|ct|blvd|circle|hwy|highway)\b|\s*\d"
                      r"|-|\s+(?-i:(?!(?:For|In|With|And|On|Of|At|To|Sale|Property|Estate|House|Home|Ruins?|Building|Conversion)\b)[A-Z][a-z]))", re.I)
# a capitalised word just before a capitalised castle word makes it a name ("New Castle", "Viana do Castelo", "Lion Castle"),
# unless it's a word that describes the castle
NAME_BEFORE_RX = re.compile(r"(?-i:\b(?!(?:Medieval|Historic|Old|Ancient|Restored|Renovated|Ruined|French|Scottish|Irish|English|Italian"
                            r"|Spanish|Portuguese|German|Charming|Beautiful|Magnificent|Small|Little|Fairytale|Stone|For|Sale|A|The)\b)"
                            r"[A-Z][\w'’.]*\s+(?:(?:do|da|de|del|di|of|la|le)\s+)?)$")
# a castle word standing alone as a place: "for sale in Castelo, Brazil", "Terreno, Castelo", "plot in Ichon castle"
PLACE_BEFORE_RX = re.compile(r"(?:\bin\s+(?:(?-i:[A-Z])[\w'’-]*\s+)?|,\s*|\(\s*)$")
TAG_RULES = (("ruin", RUIN_RX), ("castle", CASTLE_RX), ("church", CHURCH_RX))
ADDRESS_TITLES = {"zillow", "landwatch"}  # their titles are street addresses ("Castle And Shackleford, Batesville, AR")
# Properstar's castle subtype is set by the agency, and many set it on ordinary houses ("House 58 m² with garden in
# Château-d'Oléron", a London villa, a Phuket flat). Below this much floor space it's believed only when the title says so.
CASTLE_MIN_M2 = 400


def _tag_hit(tag, t, m):
    before, after = t[max(0, m.start() - 40):m.start()], t[m.end():m.end() + 20]
    if NEARBY_RX.search(before):
        return False
    if tag == "ruin":
        return not re.match(r"\s+by\b", after)  # "a view that won't be ruined by ..."
    if AFTER_RX.match(after):
        return False
    if tag == "castle" and re.search(r"\b(?:do|da|de|del|di)\s+$", before):  # "penalva do castelo" is a town
        return False
    if tag == "castle" and re.search(r"\b\d+\s+$", before):  # a house number: "0 Chateau Kern"
        return False
    if tag == "castle" and PLACE_BEFORE_RX.search(before) and re.match(r"\s*(?:[,()]|$)", after):
        return False
    return not (tag == "castle" and m.group(0)[:1].isupper() and NAME_BEFORE_RX.search(before))


def has_castle(text):
    return any(_tag_hit("castle", text, m) for m in CASTLE_RX.finditer(text or ""))


def properstar_castle_title(name, living_m2):
    """The title of a listing in Properstar's castle subtype: "Castle: " in front when its own title doesn't say castle
    (Properstar titles them "Home for sale in ..."), unless it's too small to believe (CASTLE_MIN_M2)."""
    if has_castle(name) or (living_m2 or 0) < CASTLE_MIN_M2:
        return name
    return "Castle: " + name


def special_tags(rec):
    """Which of ruin / castle / church a listing is, from its title, English title and description (castles: titles only)."""
    keys = ("title", "title_en") if rec.get("source") == "properstar" else ("title", "title_en", "description")
    texts = {k: str(rec.get(k) or "") for k in keys}
    tags = []
    for tag, rx in TAG_RULES:
        use = keys
        if tag == "castle":
            use = () if rec.get("source") in ADDRESS_TITLES else ("title", "title_en")
        if any(_tag_hit(tag, texts[k], m) for k in use for m in rx.finditer(texts[k])):
            tags.append(tag)
    return tags
