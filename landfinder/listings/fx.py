"""Exchange rates and prices in US dollars."""
import json, math, os
from datetime import datetime

import requests

from .. import paths
from ..monitor import log


def load_fx():
    """USD exchange rates, cached for the day."""
    path = os.path.join(paths.DATA, "fx.json")
    today = datetime.now().strftime("%Y-%m-%d")
    cached = None
    try:
        with open(path) as f:
            cached = json.load(f)
        if cached.get("date") == today:
            return cached["rates"]
    except (OSError, ValueError, KeyError, AttributeError):  # missing, or left half-written by a killed run
        cached = None
    try:
        r = requests.get("https://open.er-api.com/v6/latest/USD", timeout=20)
        rates = r.json()["rates"]
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"date": today, "rates": rates}, f)
        os.replace(tmp, path)  # atomic: a run killed mid-write can't leave a truncated fx.json
        return rates
    except Exception as e:
        if cached and cached.get("rates"):
            log("FX fetch failed (%s); using cached rates" % e)
            return cached["rates"]
        raise


def to_usd(amount, currency, rates):
    if amount is None:
        return None
    cur = (currency or "USD").upper()
    rate = rates.get(cur)
    try:
        usd = amount / rate if rate else None
    except TypeError:
        return None
    return usd if usd is not None and math.isfinite(usd) else None
