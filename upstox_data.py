"""
upstox_data.py
==============
Read-only market data from Upstox, using an Analytics Token. This file only
ever makes GET requests for prices, candles and open interest. It has no
order, trade or account calls of any kind.

The token is a secret. It is read from Streamlit secrets (UPSTOX_TOKEN) or an
environment variable of the same name, never from the code or the repo.
"""

import gzip
import io
import json
import os
from datetime import date, datetime, timedelta

import requests

BASE = "https://api.upstox.com"
INSTRUMENTS_URL = ("https://assets.upstox.com/market-quote/instruments/"
                   "exchange/NSE.json.gz")
NIFTY_INDEX_KEY = "NSE_INDEX|Nifty 50"
TIMEOUT = 20


class UpstoxError(Exception):
    """A readable problem to show on screen (never contains the token)."""


def get_token(secrets=None):
    token = os.environ.get("UPSTOX_TOKEN")
    if not token and secrets is not None:
        try:
            token = secrets.get("UPSTOX_TOKEN")
        except Exception:
            token = None
    return (token or "").strip() or None


def _get(path, token, params=None):
    try:
        r = requests.get(
            BASE + path, params=params, timeout=TIMEOUT,
            headers={"Authorization": f"Bearer {token}",
                     "Accept": "application/json"})
    except requests.RequestException as e:
        raise UpstoxError(f"Could not reach Upstox ({type(e).__name__}).")
    if r.status_code == 401:
        raise UpstoxError("Upstox rejected the token (expired or replaced). "
                          "Generate a new Analytics Token and update the "
                          "app secret.")
    if r.status_code == 429:
        raise UpstoxError("Upstox rate limit reached. Wait a minute.")
    try:
        body = r.json()
    except ValueError:
        raise UpstoxError(f"Unexpected reply from Upstox ({r.status_code}).")
    if r.status_code != 200 or body.get("status") != "success":
        errs = body.get("errors") or []
        msg = errs[0].get("message") if errs and isinstance(errs[0], dict) \
            else r.status_code
        raise UpstoxError(f"Upstox error: {msg}")
    return body["data"]


# ------------------------------------------------------------ instruments ---
def load_instruments():
    """Public instrument list (no login needed). Returns list of dicts."""
    r = requests.get(INSTRUMENTS_URL, timeout=60)
    r.raise_for_status()
    with gzip.GzipFile(fileobj=io.BytesIO(r.content)) as f:
        return json.load(f)


def _expiry_date(ms):
    if ms > 10**11:
        return (datetime.utcfromtimestamp(ms / 1000)
                + timedelta(hours=5, minutes=30)).date()
    return datetime.strptime(str(ms), "%Y-%m-%d").date()


def front_futures(instruments, names=None, symbols=None, today=None):
    """Nearest not-yet-expired futures per underlying.
    Pass names={'NIFTY'} (instrument 'name') or symbols=[...] (underlying
    symbols). Returns {label: {'key', 'trading_symbol', 'expiry', 'lot'}}."""
    today = today or (datetime.utcnow() + timedelta(hours=5, minutes=30)).date()
    best = {}
    for x in instruments:
        if x.get("instrument_type") != "FUT" or x.get("segment") != "NSE_FO":
            continue
        label = x.get("underlying_symbol") or x.get("name")
        if names is not None and x.get("name") not in names:
            continue
        if symbols is not None and label not in symbols:
            continue
        try:
            exp = _expiry_date(x["expiry"])
        except Exception:
            continue
        if exp < today:
            continue
        cur = best.get(label)
        if cur is None or exp < cur["expiry"]:
            best[label] = {"key": x["instrument_key"],
                           "trading_symbol": x.get("trading_symbol"),
                           "expiry": exp, "lot": x.get("lot_size")}
    return best


# ----------------------------------------------------------------- quotes ---
def quotes(token, keys):
    """Full market quotes for up to ~100 keys. -> {instrument_key: quote}."""
    out = {}
    keys = list(keys)
    for i in range(0, len(keys), 100):
        chunk = keys[i:i + 100]
        data = _get("/v2/market-quote/quotes", token,
                    {"instrument_key": ",".join(chunk)})
        for q in data.values():
            out[q.get("instrument_token")] = q
    return out


def candles_5m(token, key, days_back=6):
    """Recent 5-minute candles (oldest first): [ts, o, h, l, c, vol, oi]."""
    to_d = (datetime.utcnow() + timedelta(hours=5, minutes=30)).date()
    from_d = to_d - timedelta(days=days_back)
    data = _get(f"/v3/historical-candle/{key}/minutes/5/"
                f"{to_d.isoformat()}/{from_d.isoformat()}", token)
    c = data.get("candles", [])
    return sorted(c, key=lambda r: r[0])


def classify(price_change, oi_change):
    if price_change is None or oi_change is None:
        return "n/a"
    if price_change >= 0 and oi_change >= 0:
        return "Long build-up"
    if price_change < 0 and oi_change >= 0:
        return "Short build-up"
    if price_change >= 0 and oi_change < 0:
        return "Short covering"
    return "Long unwinding"


def buildup_from_candles(candles):
    """Compare the latest session with the session before it.
    Returns dict or None."""
    if not candles:
        return None
    days = {}
    for r in candles:
        days.setdefault(r[0][:10], []).append(r)
    ds = sorted(days)
    if len(ds) < 2:
        return None
    last, prev = days[ds[-1]], days[ds[-2]]
    price = last[-1][4]
    prev_close = prev[-1][4]
    oi = last[-1][6]
    prev_oi = prev[-1][6]
    if not prev_close or not prev_oi:
        return None
    return {
        "day": ds[-1], "price": price, "prev_close": prev_close,
        "price_chg_pct": (price / prev_close - 1) * 100,
        "oi": oi, "prev_oi": prev_oi,
        "oi_chg_pct": (oi / prev_oi - 1) * 100,
        "volume": sum(r[5] for r in last),
        "signal": classify(price - prev_close, oi - prev_oi),
    }


# ----------------------------------------------------------------- options ---
def nifty_expiries(token):
    """Upcoming NIFTY option expiry dates (YYYY-MM-DD), soonest first."""
    data = _get("/v2/option/contract", token,
                {"instrument_key": NIFTY_INDEX_KEY})
    today = (datetime.utcnow() + timedelta(hours=5, minutes=30)).date()
    exps = sorted({x["expiry"] for x in data
                   if x.get("expiry") and
                   datetime.strptime(x["expiry"], "%Y-%m-%d").date() >= today})
    return exps


def option_chain(token, expiry):
    """Rows per strike: strike, call/put oi, prev_oi, ltp, volume. Plus spot."""
    data = _get("/v2/option/chain", token,
                {"instrument_key": NIFTY_INDEX_KEY, "expiry_date": expiry})
    rows, spot = [], None
    for x in data:
        spot = x.get("underlying_spot_price", spot)
        c = (x.get("call_options") or {}).get("market_data") or {}
        p = (x.get("put_options") or {}).get("market_data") or {}
        rows.append({
            "strike": x["strike_price"],
            "call_oi": c.get("oi") or 0, "call_prev_oi": c.get("prev_oi") or 0,
            "call_ltp": c.get("ltp"), "call_vol": c.get("volume") or 0,
            "put_oi": p.get("oi") or 0, "put_prev_oi": p.get("prev_oi") or 0,
            "put_ltp": p.get("ltp"), "put_vol": p.get("volume") or 0,
        })
    rows.sort(key=lambda r: r["strike"])
    return rows, spot
