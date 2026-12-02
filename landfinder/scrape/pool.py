"""The Chrome windows: where they go on screen, and the queue of searches they work through."""
import json, math, os, queue, subprocess, threading, time
from datetime import datetime

from .. import paths
from ..monitor import LIVE, METRICS, STOP, given_up, log
from ..sources.encuentra24 import crawl_encuentra24
from ..sources.homes import crawl_homes
from ..sources.immobiliare import crawl_immobiliare
from ..sources.landwatch import crawl_landwatch_one
from ..sources.properstar import crawl_properstar_one
from ..sources.realtor import crawl_realtor
from .fetch import Browser
from .search import search_id

DISPLAYS_JS = """ObjC.import("AppKit"); var s=$.NSScreen.screens, H=s.objectAtIndex(0).frame.size.height, o=[];
for (var i=0;i<s.count;i++){var c=s.objectAtIndex(i), v=c.visibleFrame;
 o.push([c.localizedName.js, v.origin.x, H-(v.origin.y+v.size.height), v.size.width, v.size.height].join("\\t"))}
o.join("\\n")"""


def displays():
    """Each display's usable area as (name, x, y, w, h), in the top-left-origin coordinates Chrome's
    --window-position uses; the main display comes first. Falls back to one 1440x900 screen."""
    try:
        out = subprocess.run(["osascript", "-l", "JavaScript", "-e", DISPLAYS_JS],
                             capture_output=True, text=True, timeout=10).stdout.strip()
        found = []
        for line in out.splitlines():
            name, *nums = line.split("\t")
            found.append((name,) + tuple(int(float(v)) for v in nums))
        if found:
            return found
    except Exception:
        pass
    return [("screen", 0, 0, 1440, 900)]


def pick_display(which="main"):
    """main = the display with the menu bar; external = the first one that isn't the laptop's built-in screen;
    a number = that display in displays() order. Returns (name, x, y, w, h)."""
    ds = displays()
    if which == "external":
        ext = [d for d in ds if "built-in" not in d[0].lower()]
        if not ext:
            log("no external display found; using the main one")
        return (ext or ds)[0]
    if which.isdigit() and int(which) < len(ds):
        return ds[int(which)]
    return ds[0]


def tile_slots(n, area="right", display="main"):
    """Grid of n small windows on the right half (or the whole) of one display, below the menu bar."""
    name, dx, dy, sw, sh = pick_display(display)
    top = dy + 30 if dy == 0 and area != "full" else dy  # visibleFrame already excludes a shown menu bar
    x0 = dx + (sw // 2 if area == "right" else 0)
    width, height = dx + sw - x0, dy + sh - top
    cols = max(1, math.ceil(math.sqrt(n)))
    rows = math.ceil(n / cols)
    w, h = width // cols, height // rows
    log("tiling %d Chrome windows %dx%d on %s" % (n, w, h, name))
    return [(x0 + (i % cols) * w, top + (i // cols) * h, w, h) for i in range(n)]


EMPTY_DAYS = 7  # a Properstar search that found nothing is tried again after this many days, not on every run
_EMPTY_LOCK = threading.Lock()


def empty_sid(src, key, kind):
    """The search a Properstar job saves its listings under (a castle search is 'castles <country>')."""
    return search_id("castles", key, "land") if src == "castles" else search_id(src, key, kind)


def empty_searches():
    """{search: the day it last found nothing}, from data/empty_searches.json."""
    try:
        return json.load(open(os.path.join(paths.DATA, "empty_searches.json")))
    except (OSError, ValueError):
        return {}


def note_empty(store, sid):
    """After a Properstar search: remember the day when it found nothing, forget it once it finds something. A search
    that failed or was blocked shows neither."""
    s = store.searches.get(sid) or {}
    if s.get("stop") not in ("end of results", "price reached", "enough listings", "page cap"):
        return
    with _EMPTY_LOCK:
        empty = empty_searches()
        if s.get("listings"):
            if empty.pop(sid, None) is None:
                return
        else:
            empty[sid] = datetime.now().strftime("%Y-%m-%d")
        path = os.path.join(paths.DATA, "empty_searches.json")
        with open(path + ".tmp", "w") as f:
            json.dump(empty, f, indent=0, sort_keys=True)
        os.replace(path + ".tmp", path)


BROWSER_CRAWLERS = {  # sources that need a real Chrome window: fn(browser, store, key, a, kind) -> new listings
    "properstar": crawl_properstar_one,
    "castles": lambda br, store, key, a, kind: crawl_properstar_one(br, store, key, a, "castles"),
    "landwatch": crawl_landwatch_one,
    "realtor": crawl_realtor,
    "immobiliare": crawl_immobiliare,
    "encuentra24": crawl_encuentra24,
    "homes": crawl_homes,
}


def run_pool(jobs, store, a):
    """Several Chrome windows, each taking the next country/state off a shared queue."""
    q = queue.Queue()
    for j in jobs:
        q.put(j)
    n = max(1, min(a.workers, len(jobs)))
    slots = [None] * n if a.hidden else tile_slots(n, a.tile, a.display)
    total = LIVE.jobs_total = len(jobs)
    done = [0]

    def worker(i):
        br = None
        try:
            br = Browser(headless=a.headless, delay=a.delay, slot=slots[i], block=not a.load_all)
            while not STOP.is_set():
                try:
                    src, key, kind = q.get_nowait()
                except queue.Empty:
                    break
                fn = BROWSER_CRAWLERS[src]
                if given_up({"castles": "properstar"}.get(src, src.replace("delta-", ""))):
                    done[0] += 1
                    METRICS.add("job", source=src, key=key, section=kind, secs=0, pages=0, new=0, skipped=True)
                    log("%-10s [%d/%d] %-28s skipped: the site is blocking us" % (src, done[0], total, key if kind == "land" else key + " " + kind))
                    continue
                t, pages = time.time(), br.pages
                try:
                    new = fn(br, store, key, a, kind)
                except Exception as e:
                    log("%s %s %s failed: %s" % (src, key, kind, str(e)[:120]))
                    new = 0
                done[0] += 1
                METRICS.add("job", source=src, key=key, section=kind, secs=round(time.time() - t, 2), pages=br.pages - pages, new=new)
                if src in ("properstar", "castles"):
                    note_empty(store, empty_sid(src, key, kind))
                log("%-10s [%d/%d] %-28s +%d listings" % (src, done[0], total, key if kind == "land" else key + " " + kind, new))
        finally:
            LIVE.idle("finished" if not STOP.is_set() else "stopped")
            if br:
                br.close()

    threads = [threading.Thread(target=worker, args=(i,), name="W%d" % (i + 1), daemon=True) for i in range(n)]
    for i, t in enumerate(threads):
        t.start()
        time.sleep(3)  # stagger window launches
    while any(t.is_alive() for t in threads):
        for t in threads:
            t.join(0.5)
