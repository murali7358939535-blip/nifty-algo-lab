"""
strategy.py
===========
The 5-minute Opening Range Momentum strategy (the user's GRG/RGR
blueprint), as a pluggable module.

THE PLUGGABLE DESIGN
--------------------
A strategy here is one Python function with a clear contract. This file
ships with the opening-range blueprint, which is EVENT-DRIVEN: it looks
for one specific setup per day and manages a single trade with a stop, a
target, a break-even rule and a time exit. Its function returns a LIST OF
TRADES, and the dashboard hands that list to backtest.trade_stats().

To try a variation (different pullback size, cancel time, filters), copy
`opening_range_trades`, change the rules, and point the dashboard at your
version - the other files do not change.

THE BLUEPRINT, MADE PRECISE (each rule is a parameter - change freely):

  SETUP (first three 5-minute candles, 09:15 / 09:20 / 09:25 IST):
    GRG (bullish): C1 strong green, C2 small red pullback, C3 green.
    RGR (bearish): C1 strong red, C2 small green bounce, C3 red.
      "strong" = body is at least STRONG_BODY_FRAC of the candle range
      "small"  = C2 range is at most PULLBACK_MAX_FRAC of C1 range

  ENTRY: only when price physically crosses the high of C1+C2 (GRG) or
  the low of C1+C2 (RGR). We watch from C3 itself until CANCEL_AFTER
  (default 10:30). A cross can never be "inside the range", which honours
  the blueprint's no-trade warning; the 10:30 cancel rule is honoured
  because we stop watching then.

  FILTERS (applied at the moment of the cross; a failed filter skips the
  setup entirely, matching "apply these before clicking Buy/Sell"):
    1. Volume: trigger-candle volume must beat C2's volume.
    2. Open Interest: NOT available in free data - it lives on the Live
       page as a manual checklist. Not simulated here.
    3. Index alignment: for longs, NIFTY must be above its day's open
       and not within ROUND_BUFFER_PCT below the next ROUND_LEVEL
       (500-point) mark - our documented approximation of "not hitting a
       major resistance"; mirrored for shorts.

  RISK PROTOCOL (the blueprint's rules):
    stop loss  = C2 low (GRG) / C2 high (RGR)
    target     = 2x the risk (REWARD_RISK)
    break-even = stop moves to entry once price reaches 1x risk
    time exit  = if neither stop nor target within TIME_EXIT_CANDLES
                 candles (the 20-30 minute theta rule), exit at close
    day end    = any trade still open exits on the last candle

  CONSERVATIVE FILLS: if one 5-minute candle contains both the stop and
  the target, we assume the STOP hit first (we cannot know the order
  inside a candle). If price gaps past the stop at a candle open, we exit
  at that open. Friendlier fill assumptions flatter a backtest; we do not
  use them.
"""

import numpy as np
import pandas as pd

# Every rule of the blueprint, as a knob you can turn.
DEFAULTS = dict(
    strong_body_frac=0.60,     # C1 body >= 60% of its range = "strong"
    pullback_max_frac=0.60,    # C2 range <= 60% of C1 range = "small"
    cancel_after="10:30",      # no trigger by now -> cancel the setup
    volume_filter=True,        # trigger candle volume must beat C2's
    index_filter=True,         # NIFTY above its open for longs (+ mirror)
    round_level=500,           # round-number resistance approximation
    round_buffer_pct=0.0015,   # ...within 0.15% of it counts as "hitting"
    reward_risk=2.0,           # 1:2 target
    breakeven_r=1.0,           # stop to entry at 1:1
    time_exit_candles=5,       # 5 x 5 minutes = 25 minutes (theta rule)
    cost_per_side=0.0003,      # 0.03% per side, realistic intraday equity
)


def opening_range_trades(ohlc, index_ohlc=None, **params):
    """Replay the GRG/RGR blueprint over 5-minute candles. -> list of trades.

    Costs default to 0.03% per side, realistic for INTRADAY equity on NSE
    (lower STT than delivery, flat-fee discount brokerage). Options, which
    the blueprint's Greeks section is about, amplify both moves and costs
    and cannot be backtested with free data.
    """
    p = {**DEFAULTS, **params}
    bars_all = ohlc.between_time("09:15", "15:25")   # NSE session (bar=start)
    # The index has no real volume; only apply the volume filter when the
    # instrument actually reports some.
    has_volume = "Volume" in bars_all.columns and bars_all["Volume"].sum() > 0
    volume_filter = p["volume_filter"] and has_volume

    idx_close = idx_open = None
    if index_ohlc is not None:
        idx = index_ohlc.between_time("09:15", "15:25")
        idx_close = idx["Close"]
        idx_open = idx.groupby(idx.index.date)["Open"].first().to_dict()
    cancel_t = pd.Timestamp(p["cancel_after"]).time()
    trades = []

    for day, bars in bars_all.groupby(bars_all.index.date):
        if len(bars) < 4:
            continue
        c1, c2, c3 = bars.iloc[0], bars.iloc[1], bars.iloc[2]
        r1 = c1["High"] - c1["Low"]
        r2 = c2["High"] - c2["Low"]
        if r1 <= 0:
            continue
        body1 = c1["Close"] - c1["Open"]
        strong1 = abs(body1) >= p["strong_body_frac"] * r1
        small2 = r2 <= p["pullback_max_frac"] * r1

        direction = 0
        if body1 > 0 and strong1 and small2 and c2["Close"] < c2["Open"] \
                and c3["Close"] > c3["Open"]:
            direction = +1                                   # GRG, bullish
        elif body1 < 0 and strong1 and small2 and c2["Close"] > c2["Open"] \
                and c3["Close"] < c3["Open"]:
            direction = -1                                   # RGR, bearish
        if direction == 0:
            continue

        if direction == +1:
            level = max(c1["High"], c2["High"])
            stop = c2["Low"]
        else:
            level = min(c1["Low"], c2["Low"])
            stop = c2["High"]
        risk = abs(level - stop)
        if risk <= 0:
            continue

        # Watch for the physical cross from C3 until the cancel time.
        window = bars.iloc[2:]
        window = window[window.index.time <= cancel_t]
        entry_time = None
        vol_ok = idx_ok = None
        for t, bar in window.iterrows():
            crossed = (bar["High"] >= level if direction == +1
                       else bar["Low"] <= level)
            if not crossed:
                continue
            # Record each filter's verdict at the trigger moment, whether
            # or not the filter is switched on, so the trade logs can show
            # what the filters would have said.
            vol_ok = (bool(bar["Volume"] > c2["Volume"])
                      if has_volume else None)
            if idx_close is not None:
                px_s = idx_close.loc[:t]
                if len(px_s) and day in idx_open:
                    px = px_s.iloc[-1]
                    above_open = px > idx_open[day]
                    nxt = np.ceil(px / p["round_level"]) * p["round_level"]
                    prv = np.floor(px / p["round_level"]) * p["round_level"]
                    near_res = (nxt - px) / px <= p["round_buffer_pct"]
                    near_sup = (px - prv) / px <= p["round_buffer_pct"]
                    idx_ok = bool((above_open and not near_res)
                                  if direction == +1
                                  else ((not above_open) and not near_sup))
            if volume_filter and vol_ok is False:
                break                          # filter failed -> skip setup
            if p["index_filter"] and idx_ok is False:
                break
            entry_time = t
            break
        if entry_time is None:
            continue                           # no trigger before 10:30

        # Manage the trade: stop, target, break-even, time exit.
        entry = float(level)
        cur_stop = float(stop)
        target = entry + direction * p["reward_risk"] * risk
        be_at = entry + direction * p["breakeven_r"] * risk
        exit_price = exit_reason = exit_time = None
        n = 0
        for t, bar in bars.loc[bars.index >= entry_time].iterrows():
            n += 1
            o_, h_, l_, c_ = (bar["Open"], bar["High"], bar["Low"],
                              bar["Close"])
            stopped = (l_ <= cur_stop) if direction == +1 else (h_ >= cur_stop)
            if stopped:                        # stop first: conservative
                gapped = (o_ < cur_stop) if direction == +1 else (o_ > cur_stop)
                exit_price = float(o_ if gapped else cur_stop)
                exit_reason = "gap-stop" if gapped else (
                    "break-even" if cur_stop == entry else "stop")
                exit_time = t
                break
            if direction == +1 and h_ >= be_at and cur_stop < entry:
                cur_stop = entry               # 1R reached -> break-even
            if direction == -1 and l_ <= be_at and cur_stop > entry:
                cur_stop = entry
            hit_target = (h_ >= target) if direction == +1 else (l_ <= target)
            if hit_target:
                exit_price, exit_reason = float(target), "target"
                exit_time = t
                break
            if n > p["time_exit_candles"]:
                exit_price, exit_reason = float(c_), "time-exit"
                exit_time = t
                break
        if exit_price is None:                 # still open at day end
            exit_price, exit_reason = float(bars.iloc[-1]["Close"]), "day-end"
            exit_time = bars.index[-1]

        gross_pct = direction * (exit_price - entry) / entry
        net_pct = gross_pct - 2 * p["cost_per_side"]   # costs in and out
        risk_pct = risk / entry
        trades.append({
            "date": str(day), "pattern": "GRG" if direction == 1 else "RGR",
            "entry_time": str(entry_time), "entry": round(entry, 2),
            "stop": round(float(stop), 2), "target": round(target, 2),
            "exit_time": str(exit_time),
            "exit_price": round(exit_price, 2), "exit_reason": exit_reason,
            "r_multiple": round(gross_pct / risk_pct, 3),
            "r_net": round(net_pct / risk_pct, 3),
            "net_pct": net_pct,
            "volume_filter_passed": vol_ok,
            "index_filter_passed": idx_ok,
        })
    return trades


def opening_range_state(ohlc, **params):
    """
    Where today's opening-range setup stands, for the Live page.
    Returns a dict: phase ("forming" before C3 closes, "no-setup",
    "watching", "triggered", "cancelled"), plus the setup details when
    there is one. Uses the same rules as opening_range_trades.
    """
    p = {**DEFAULTS, **params}
    bars = ohlc.between_time("09:15", "15:25")
    if bars.empty:
        return {"phase": "no-data"}
    day = bars.index[-1].date()
    today = bars.loc[bars.index.date == day]
    now_t = today.index[-1].time()

    state = {"phase": "forming", "day": str(day),
             "last_price": round(float(today["Close"].iloc[-1]), 2),
             "candles_seen": len(today)}
    if len(today) < 3:
        return state                          # C3 has not closed yet

    c1, c2, c3 = today.iloc[0], today.iloc[1], today.iloc[2]
    r1 = c1["High"] - c1["Low"]
    if r1 <= 0:
        return {**state, "phase": "no-setup"}
    body1 = c1["Close"] - c1["Open"]
    strong1 = abs(body1) >= p["strong_body_frac"] * r1
    small2 = (c2["High"] - c2["Low"]) <= p["pullback_max_frac"] * r1

    direction = 0
    if body1 > 0 and strong1 and small2 and c2["Close"] < c2["Open"] \
            and c3["Close"] > c3["Open"]:
        direction = +1
    elif body1 < 0 and strong1 and small2 and c2["Close"] > c2["Open"] \
            and c3["Close"] < c3["Open"]:
        direction = -1
    if direction == 0:
        return {**state, "phase": "no-setup"}

    level = (max(c1["High"], c2["High"]) if direction == +1
             else min(c1["Low"], c2["Low"]))
    stop = c2["Low"] if direction == +1 else c2["High"]
    risk = abs(level - stop)
    cancel_t = pd.Timestamp(p["cancel_after"]).time()
    state.update({
        "pattern": "GRG (bullish)" if direction == 1 else "RGR (bearish)",
        "trigger_level": round(float(level), 2),
        "stop": round(float(stop), 2),
        "target": round(float(level + direction * p["reward_risk"] * risk), 2),
        "c3_volume_beats_c2": (bool(c3["Volume"] > c2["Volume"])
                               if "Volume" in today.columns else None),
    })

    triggered = (today.iloc[2:]["High"] >= level).any() if direction == 1 \
        else (today.iloc[2:]["Low"] <= level).any()
    if triggered:
        state["phase"] = "triggered"
    elif now_t > cancel_t:
        state["phase"] = "cancelled"          # 10:30 passed, no cross
    else:
        state["phase"] = "watching"           # setup valid, waiting
    return state
