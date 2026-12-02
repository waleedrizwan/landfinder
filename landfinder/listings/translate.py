"""English titles and place names, from the claude CLI."""
import json, os, re, shutil, subprocess, threading
from concurrent.futures import ThreadPoolExecutor

from .. import paths
from ..monitor import LIVE, STOP, log
from .flags import AKIYA

FRENCH_RX = re.compile(r"[éèêàâùûôîç]|\b(terrains?|vendre|vendu|terres?|boisé|érablière|près|avec|secteur|zoné|pieds)\b", re.I)
CYRILLIC_RX = re.compile(r"[Ѐ-ӿ]")
# common non-English words: Properstar titles are usually English, but some come in German, French, Spanish...
FOREIGN_RX = re.compile(r"\b(de|del|la|las|los|el|en|con|para|venta|vendo|vende|se|mit|und|von|vom|im|zum|zur|der|die|das|di|"
                        r"della|vendesi|edificabile|terreno|terrain|à|avec|pour|sur|com|uma|um|het|een|van|met|och|med|på|na|do|ze|za)\b", re.I)
TRANSLATE_PROMPT = ("You translate real-estate listing titles and place names into English. The input is a JSON array of "
                    "strings. Reply with only a JSON array of the same length, in the same order: each string as short, "
                    "natural English. Keep numbers and prices as written, and write units in English (соток/сот -> sotka, "
                    "га -> ha, кв.м -> m²). Write names of towns, regions and streets in Latin letters (transliterate "
                    "Cyrillic), so no Cyrillic is left. Return strings that are already English unchanged.")


def translate(texts):
    """English versions of texts, from Claude: the claude CLI with the Haiku model, 80 texts per call.
    Cached in data/translations.json so each text is only sent once; anything untranslated stays as it is."""
    path = os.path.join(paths.DATA, "translations.json")
    try:
        cache = json.load(open(path))
    except (OSError, ValueError):
        cache = {}
    todo = sorted({t for t in texts if t and t not in cache})
    claude = shutil.which("claude")
    if not todo or not claude:
        if todo:
            log("translation skipped: the claude CLI isn't installed (%d texts stay as they are)" % len(todo))
        return cache
    batches = [[]]
    for t in todo:
        if len(batches[-1]) >= 80 or sum(map(len, batches[-1])) + len(t) > 6000:
            batches.append([])
        batches[-1].append(t)
    log("translating %d texts to English with Claude (%d batches)" % (len(todo), len(batches)))
    lock, failed, finished = threading.Lock(), [], [0]
    step = "translating %s titles to English with Claude" % format(len(todo), ",")
    LIVE.set_step(step, 0, len(batches))

    def run(batch):
        if len(failed) >= 3 or STOP.is_set():  # e.g. not signed in or out of usage: don't keep trying
            return
        out, err = None, ""
        try:
            # no extended thinking: titles don't need it, and with it a batch takes ~40 s and 5x the tokens
            p = subprocess.run([claude, "-p", "--model", "haiku", "--effort", "low", "--tools", "", "--strict-mcp-config",
                                "--no-session-persistence", "--setting-sources", "", "--system-prompt", TRANSLATE_PROMPT],
                               input=json.dumps(batch, ensure_ascii=False), capture_output=True, text=True, timeout=300,
                               env=dict(os.environ, MAX_THINKING_TOKENS="0"))
            err = (p.stderr or p.stdout).strip()
            m = re.search(r"\[.*\]", p.stdout, re.S)
            out = json.loads(m.group(0)) if m else None
        except (subprocess.TimeoutExpired, ValueError) as e:
            err = str(e)
        if isinstance(out, list) and len(out) == len(batch) and all(isinstance(x, str) for x in out):
            with lock:
                cache.update(zip(batch, out))
        else:
            failed.append(batch)
            log("  translation batch failed: %s" % (err[:150] or "reply wasn't a matching JSON array"))
        with lock:
            finished[0] += 1
            LIVE.set_step(step + (" (%d batches failed)" % len(failed) if failed else ""), finished[0], len(batches))

    try:
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(run, batches))
    finally:
        with open(path, "w") as f:
            json.dump(cache, f, ensure_ascii=False)
    return cache


JAPANESE_RX = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
JP_PREFS = dict(zip(
    "北海道 青森 岩手 宮城 秋田 山形 福島 茨城 栃木 群馬 埼玉 千葉 東京 神奈川 新潟 富山 石川 福井 山梨 長野 岐阜 静岡 愛知 三重 滋賀 京都 大阪 兵庫 奈良 "
    "和歌山 鳥取 島根 岡山 広島 山口 徳島 香川 愛媛 高知 福岡 佐賀 長崎 熊本 大分 宮崎 鹿児島 沖縄".split(),
    "Hokkaido Aomori Iwate Miyagi Akita Yamagata Fukushima Ibaraki Tochigi Gunma Saitama Chiba Tokyo Kanagawa Niigata Toyama "
    "Ishikawa Fukui Yamanashi Nagano Gifu Shizuoka Aichi Mie Shiga Kyoto Osaka Hyogo Nara Wakayama Tottori Shimane Okayama "
    "Hiroshima Yamaguchi Tokushima Kagawa Ehime Kochi Fukuoka Saga Nagasaki Kumamoto Oita Miyazaki Kagoshima Okinawa".split()))
JP_PREF_RX = re.compile(r"^(北海道|東京都|京都府|大阪府|[^都道府県]{2,3}県)")
JP_SUFFIX_RX = re.compile(r"(?:\s+(?:city|town|village|ward|district|county|prefecture)|-(?:shi|machi|cho|chō|mura|son|gun|ku|ken))$", re.I)


def jp_place(rec):
    """'栃木県那須町' + its translation ('Tochigi Prefecture, Nasu Town' or 'Nasu-machi, Tochigi-ken') -> 'Nasu, Tochigi':
    the prefecture from a fixed table, the town from the translation without its 'Town'/'-shi'."""
    region = rec.get("region") or ""
    m = JP_PREF_RX.match(region)
    pref = JP_PREFS.get(re.sub(r"[都道府県]$", "", m.group(1)) if m and m.group(1) != "北海道" else "北海道") if m else None
    if not pref:
        return rec.get("region_en") or region
    parts = [JP_SUFFIX_RX.sub("", x.strip()) for x in re.split(r",", rec.get("region_en") or "") if x.strip()]
    town = next((x for x in parts if x and x.lower() != pref.lower() and not JAPANESE_RX.search(x)), "")
    if not town and len(region) > len(m.group(1)) and sum(x.lower() == pref.lower() for x in parts) > 1:
        town = pref  # "富山県富山市": Toyama City, Toyama
    return "%s, %s" % (town, pref) if town else pref


def add_english(recs):
    """Set title_en on non-English listings (OLX, Mercado Libre, French Kijiji ads, foreign-looking Properstar
    titles, anything in Cyrillic, Ieichiba's Japanese) and region_en on place names in Cyrillic or Japanese, for the site."""
    titled = [r for r in recs if r.get("title") and (r.get("source") in ("olx", "mercadolibre", "ieichiba", "homes", "immobiliare", "encuentra24") or CYRILLIC_RX.search(r["title"])
                                                     or (r.get("source") == "kijiji" and FRENCH_RX.search(r["title"]))
                                                     or (r.get("source") == "properstar" and FOREIGN_RX.search(r["title"])))]
    placed = [r for r in recs if CYRILLIC_RX.search(r.get("region") or "") or JAPANESE_RX.search(r.get("region") or "")]
    tr = translate([r["title"] for r in titled] + [r["region"] for r in placed])
    for r in titled:
        if tr.get(r["title"], r["title"]) != r["title"]:
            r["title_en"] = tr[r["title"]]
    for r in placed:
        if r["region"] in tr:
            r["region_en"] = tr[r["region"]]
    for r in recs:
        if r.get("source") in AKIYA:
            r["region_en"] = jp_place(r)
