"""Re-checking the cheapest listings against their own pages."""
import queue, threading, time
from datetime import datetime, timedelta

from ..monitor import LIVE, STOP, given_up, log
from ..scrape.fetch import Browser, Plain
from ..sources.kijiji import kijiji_acres, kijiji_full_ad
from ..sources.landwatch import LANDWATCH_AD_READY, landwatch_full_description
from ..sources.properstar import PROPERSTAR_READY, properstar_full_listing
from ..text import csv_list
from .check import finalize
from .fx import load_fx
from .store import card_key, site_cutoff

VERIFY_SOURCES = ("landwatch", "kijiji", "properstar")
VERIFY_READY = {"landwatch": LANDWATCH_AD_READY, "properstar": PROPERSTAR_READY}
VERIFY_DAYS = 7  # a verified listing whose search card hasn't changed is opened again after this many days


def verify_cheapest(store, a, n=60, rounds=4):
    """Open the cheapest believable LandWatch, Kijiji and Properstar listings and re-check them against their full
    description. Search cards cut descriptions short, which hides 'Only $2,700 cash ... $380 down' style pricing on
    LandWatch, and on Kijiji, homes and land for rent whose price is the monthly rent ('... for tenants', 'Lease expires
    2030'). Properstar search results carry no description at all, and its agencies post rentals and per-m2 prices as
    sales ('$100 pesos m2 renta'); the listing page has the full text. Only listings the site will show are checked.
    LandWatch and Properstar pages open in several Chrome windows at once (--workers), Kijiji's load over plain HTTP."""
    recent = (datetime.now() - timedelta(days=VERIFY_DAYS)).isoformat(timespec="seconds")
    sources = [s for s in VERIFY_SOURCES if s in csv_list(a.sources, [])]
    plain, gone = Plain(delay=max(1.0, a.delay / 2)), set()
    queues = {s: queue.Queue() for s in sources}

    def recheck(r, raw, get):
        rec = dict(raw[r["url"]])
        card = rec.pop("card_description", None)
        if card is not None:  # verified before with the same card (Store.all() joined the two): start from the card again
            rec["description"] = card
        elif not rec.get("verified_at"):  # the search card's own line
            rec["verified_key"] = card_key(rec)
        rec["verified_at"] = datetime.now().isoformat(timespec="seconds")
        if r["source"] == "kijiji":
            ad = kijiji_full_ad(get(r["url"]) or "", r["url"])
            if not ad:  # taken down since the scrape (or wouldn't load): it drops off the site in a few days
                gone.add(r["url"])
                return
            rec["description"], rec["acres"] = ad["description"], kijiji_acres(ad)
        elif r["source"] == "properstar":
            L = properstar_full_listing(get(r["url"]) or "", r["url"])
            if not L or L["archived"]:  # ended, or the page wouldn't load: leave it for the next run
                gone.add(r["url"])
                return
            rec["description"] = " | ".join(x for x in (rec.get("description"), L["description"]) if x)  # keeps the search title
        else:
            html = get(r["url"])
            desc = landwatch_full_description(html) if html else None
            if not desc:
                # removed, blocked or timed out: save nothing. Saving would stamp it verified today, so a dead
                # listing would never be re-checked and a blocked one wouldn't be retried
                return
            rec["description"] = desc
        store.add([rec], seen=False)

    def worker(src):
        br = None
        try:
            while True:
                job = queues[src].get()
                if job is None:
                    return
                try:
                    if STOP.is_set() or given_up(src):
                        continue
                    if src == "kijiji":  # these answer plain HTTP requests
                        recheck(job[0], job[1], lambda u: plain.get(u, what="verify"))
                    else:
                        if br is None:
                            br = Browser(headless=a.headless, delay=a.delay, slot=None, block=not a.load_all)
                        br.label = "verify " + job[0]["url"][-12:]
                        recheck(job[0], job[1], lambda u: br.get(u, ready=VERIFY_READY[src], what="verify"))
                except Exception as e:
                    log("  verifying %s failed: %s" % (job[0]["url"], str(e)[:120]))
                finally:  # the window stays open for the next round; it closes when the rounds are over
                    queues[src].task_done()
        finally:
            if br:
                br.close()

    chrome = [s for s in sources if s in VERIFY_READY]  # the Chrome windows are shared out between these sources
    threads = [(s, threading.Thread(target=worker, args=(s,), name="V%s%d" % (s[0].upper(), i + 1), daemon=True))
               for s in sources for i in range(max(1, a.workers // len(chrome)) if s in chrome else 1)]
    for _, t in threads:
        t.start()
    try:
        for rnd in range(rounds):
            rates = load_fx()
            everything = store.all()
            cutoff = site_cutoff(everything) or ""
            raw = {r["url"]: r for r in everything if r.get("source") in sources and (r.get("scraped_at") or "") >= cutoff}
            recs = sorted((finalize(dict(r), rates) for r in raw.values()),
                          key=lambda r: (r["price_usd"] is None, r["price_usd"] or 0))
            todo = []
            for src in sources:
                top = [r for r in recs if r["source"] == src and r["price_usd"] and r["url"] not in gone
                       and r["flags"] in ("", "no land area listed")][:n]
                todo += [r for r in top if (r.get("verified_at") or "") < recent]  # unchanged since: still verified
            if not todo or STOP.is_set():
                break
            log("verifying %d of the cheapest %d listings per site (%s, round %d)" % (
                len(todo), n, ", ".join(sorted({r["source"] for r in todo})), rnd + 1))
            for r in todo:
                queues[r["source"]].put((r, raw))
            step = "re-checking the prices of the cheapest listings (round %d of up to %d)" % (rnd + 1, rounds)
            while any(q.unfinished_tasks for q in queues.values()) and not STOP.is_set():
                left = sum(q.unfinished_tasks for q in queues.values())
                LIVE.set_step(step, len(todo) - left, len(todo))
                time.sleep(1)
            for q in queues.values():
                q.join()
        LIVE.set_step(None)
    except KeyboardInterrupt:
        STOP.set()  # the workers skip what's left in their queues
        raise
    finally:
        for s, _ in threads:
            queues[s].put(None)
        for _, t in threads:
            t.join()
