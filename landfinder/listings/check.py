"""Everything worked out about one listing: its price in US dollars, flags, type and tags."""
import hashlib, json, math, re

from ..sources.landwatch import landwatch_card
from ..text import acres_from_text
from .flags import fix_down_payment, flag, monthly_rent
from .fx import to_usd
from .kinds import properstar_castle_title, property_type, special_tags
from .places import zip_location


def check_listing(rec, rates):
    """The work of finalize(): price in US dollars, flags, property type and tags, set on rec."""
    down_only = rec.get("source") == "landwatch" and fix_down_payment(rec)
    if rec.get("source") == "properstar" and (rec.get("title") or "").startswith("Castle: "):  # saved before CASTLE_MIN_M2
        rec["title"] = properstar_castle_title(rec["title"][len("Castle: "):], rec.get("living_m2"))
    if rec.get("source") == "kijiji" and not rec.get("acres"):  # no "Size (acres)" field: what the text says
        # (only then: the text also mentions nearby parks and farms, "minutes from the 300 acre park")
        rec["acres"] = acres_from_text(rec.get("title")) or acres_from_text(rec.get("description"))
    if rec.get("source") == "landwatch" and ((rec.get("title") or "").strip() in ("", "•") or "living_m2" not in rec):
        # home cards saved before landwatch_card(): the title was the "•" between beds and baths, and no floor area
        m = re.search(r"\|\s*[\d.,]+\s*acres?\s*\|(.*)", rec.get("description") or "", re.S)
        addr, living = landwatch_card(m.group(1)) if m else ("", None)
        if (rec.get("title") or "").strip() in ("", "•") and addr:
            rec["title"] = addr
        if living and not rec.get("living_m2"):
            rec["living_m2"] = living
    if rec.get("source") == "landwatch" and rec.get("lat") is None:  # place it at its ZIP code's center
        ll = zip_location(rec.get("title")) or zip_location(rec.get("description"))
        if ll:
            rec["lat"], rec["lon"] = ll
    rec["price_usd"] = to_usd(rec.get("price"), rec.get("currency"), rates)
    a = rec.get("acres")
    a = rec["acres"] = round(a, 4) if isinstance(a, (int, float)) and math.isfinite(a) and a > 0 else None
    rec["usd_per_acre"] = (rec["price_usd"] / a) if (rec["price_usd"] and a) else None
    rec["flags"] = flag(rec)
    if monthly_rent(rec) and "lease/rental" not in rec["flags"]:
        rec["flags"] = "; ".join(x for x in (rec["flags"], "lease/rental - the price is a monthly rent") if x)
    rec["type"] = property_type(rec)
    rec["tags"] = ",".join(special_tags(rec))
    if down_only:
        rec["flags"] = "; ".join(x for x in (rec["flags"], "may be payment plan price - listed price is the down payment") if x)
    return rec


# A run checks most listings several times: as each search page is saved, in every round of verify_cheapest() and for
# the outputs. main() turns this memo on for a run, so a listing whose fields haven't changed is only checked once. The
# key is every field check_listing() can read (all but FINALIZE_IGNORES, which it doesn't) and the exchange rate it uses.
FINALIZE_MEMO = None
FINALIZE_IGNORES = ("scraped_at", "first_seen", "verified_at", "verified_key", "search", "similar")
FINALIZE_SETS = ("title", "acres", "living_m2", "lat", "lon", "price", "listed_price", "price_usd", "usd_per_acre",
                 "flags", "type", "tags")


def finalize(rec, rates):
    """check_listing(rec, rates), remembered for the run while FINALIZE_MEMO is on."""
    memo = FINALIZE_MEMO
    if memo is None:
        return check_listing(rec, rates)
    rate = (rates or {}).get((rec.get("currency") or "USD").upper())
    key = hashlib.sha1(json.dumps([{k: v for k, v in rec.items() if k not in FINALIZE_IGNORES}, rate],
                                  sort_keys=True, default=str).encode()).digest()
    hit = memo.get(key)
    if hit is None:
        check_listing(rec, rates)
        memo[key] = {k: rec[k] for k in FINALIZE_SETS if k in rec}
    else:
        rec.update(hit)
    return rec
