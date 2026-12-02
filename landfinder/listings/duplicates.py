"""One row per parcel: merging reposts and copies of the same listing."""
import re

from .flags import believable_flags

MLS_NUMBER_RX = re.compile(r"\bMLS\W{0,4}([A-Z]{0,2}\d{6,10})\b", re.I)  # "MLS® 202627276", "MLS# A1299992", "MLS #10392452"

# words that vary between two postings of the same address: "4 SANDPIPER AVENUE Manitouwadge" / "4 Sandpiper AVE Manitouwadge"
ADDRESS_WORDS_RX = re.compile(r"\b(street|st|avenue|ave?|road|rd|drive|dr|crescent|cres|boulevard|blvd|court|crt|ct|lane|ln|highway|hwy"
                              r"|route|rte|place|pl|trail|trl|circle|cir|lots?|unit|parcel|county)\b", re.I)


def title_key(t):
    """A title reduced to what identifies the parcel: no "(TB-73)" board codes, street-type words, case or punctuation.
    Keeps Japanese and Cyrillic letters."""
    t = re.sub(r"\([^)]*\)", " ", (t or "").lower())
    return re.sub(r"[\W_]", "", ADDRESS_WORDS_RX.sub(" ", re.sub(r"^\s*lot\b", "", t)))


def collapse_similar(recs):
    """One row per parcel. The same land turns up several times: an agency's listing fed to Properstar twice under
    different titles, a REALTOR.ca lot on two MLS boards ("(TB-73)"), a Kijiji ad reposted under a new id, the same
    plot on OLX and Properstar, or a seller's row of identical lots posted one ad each. Listings in the same country
    at the same US dollar price are one parcel when they share a title (per site, or in English across sites), a
    location and size, the same opening description text and size, or the same MLS number. The fullest listing of each group stays, with
    similar = how many others it stands for. recs come cheapest first."""
    parent = list(range(len(recs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first = {}
    for i, r in enumerate(recs):
        cc, usd, acres = r.get("country"), round(r.get("price_usd") or 0), r.get("acres")
        a2 = None if acres is None else round(acres, 2)
        # Two 'Terreno en venta' at one price in different towns are different parcels, so the region is part of the
        # title keys; a title with no letters or digits ('•', '-', '') says nothing about which parcel it is
        region = title_key(r.get("region"))
        tk = title_key(r.get("title"))
        keys = [("t", r.get("source"), region, tk, acres)] if tk else []
        ek = title_key(r.get("title_en") or r.get("title"))
        if ek:
            keys.append(("e", title_key(r.get("region_en") or r.get("region")), ek, a2))
        if r.get("lat") is not None and r.get("source") != "landwatch":  # LandWatch pins sit at the ZIP code's center
            keys.append(("g", round(r["lat"], 3), round(r["lon"], 3), a2))
        desc = re.sub(r"[\W_]", "", (r.get("description") or "").lower())
        if len(desc) >= 60:
            keys.append(("d", r.get("source"), desc[:120], acres))
        m = MLS_NUMBER_RX.search((r.get("title") or "") + " " + (r.get("description") or ""))
        if m:  # the same MLS listing on REALTOR.ca and in Kijiji's REALTOR.ca feed
            keys.append(("m", m.group(1).upper()))
        for k in keys:
            k = (cc, usd) + k
            if k in first:
                parent[find(i)] = find(first[k])
            else:
                first[k] = i
    groups = {}
    for i in range(len(recs)):
        groups.setdefault(find(i), []).append(i)
    out = []
    for members in groups.values():  # a flagged copy stands for the group (what one copy says applies to the parcel), else the fullest
        best = min(members, key=lambda i: (believable_flags(recs[i].get("flags")), recs[i].get("acres") is None, recs[i].get("lat") is None, i))
        recs[best]["similar"] = len(members) - 1
        out.append(best)
    return [recs[i] for i in sorted(out)]


KIJIJI_TITLE_MAX = 64  # Kijiji cuts titles off at this many characters


def same_title(t1, raw1, t2, raw2, source):
    """Normalized titles t1/t2 name the same listing: equal, or (Kijiji) one is the other cut off at 64 chars,
    as in '(PID 123) Old Port Road, Nova Scotia' vs 'Lot (PID 123) Old Port Road, Nova Scot'."""
    if t1 == t2:
        return True
    if source != "kijiji":
        return False
    (short, raw_short), long_ = ((t1, raw1), t2) if len(t1) < len(t2) else ((t2, raw2), t1)
    return len(raw_short) >= KIJIJI_TITLE_MAX and long_.startswith(short)
