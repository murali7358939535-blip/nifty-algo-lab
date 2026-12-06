"""
oi_page.py
==========
The Open Interest page. Market data only, from Upstox (read-only token).
It never places orders and never gives trade advice.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

import data
import upstox_data as ux


def _ist_now():
    return datetime.utcnow() + timedelta(hours=5, minutes=30)


def _market_open(now):
    return now.weekday() < 5 and \
        (now.hour, now.minute) >= (9, 15) and (now.hour, now.minute) <= (15, 30)


@st.cache_data(ttl=3600, show_spinner=False)
def _instruments():
    return ux.load_instruments()


@st.cache_data(ttl=45, show_spinner=False)
def _nifty_future(_token):
    ins = _instruments()
    fut = ux.front_futures(ins, names={"NIFTY"})
    if not fut:
        raise ux.UpstoxError("Could not find the NIFTY futures contract.")
    label, f = sorted(fut.items(), key=lambda kv: kv[1]["expiry"])[0]
    cand = ux.candles_5m(_token, f["key"])
    q = ux.quotes(_token, [f["key"]]).get(f["key"], {})
    return f, ux.buildup_from_candles(cand), q


@st.cache_data(ttl=45, show_spinner=False)
def _chain(_token, expiry):
    return ux.option_chain(_token, expiry)


@st.cache_data(ttl=120, show_spinner=False)
def _expiries(_token):
    return ux.nifty_expiries(_token)


@st.cache_data(ttl=300, show_spinner=False)
def _stock_buildup(_token):
    ins = _instruments()
    fut = ux.front_futures(ins, symbols=set(data.NIFTY50))

    def one(item):
        sym, f = item
        try:
            b = ux.buildup_from_candles(ux.candles_5m(_token, f["key"]))
        except ux.UpstoxError as e:
            return sym, None, str(e)
        return sym, b, None

    rows, errs = [], []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for sym, b, err in pool.map(one, fut.items()):
            if err:
                errs.append(err)
            if b:
                rows.append({
                    "Stock": sym, "Price": round(b["price"], 2),
                    "Price chg %": round(b["price_chg_pct"], 2),
                    "OI": int(b["oi"]), "OI chg %": round(b["oi_chg_pct"], 2),
                    "Signal": b["signal"], "Session": b["day"]})
    return rows, errs, len(fut)


def _fmt(n):
    return f"{n:,.0f}"


def _futures_block(token):
    st.subheader("NIFTY futures")
    f, b, q = _nifty_future(token)
    if not b:
        st.info("Not enough recent candles to work out the open interest "
                "change.")
        return
    c1, c2, c3 = st.columns(3)
    c1.metric(f"{f['trading_symbol']}", f"{b['price']:,.2f}",
              f"{b['price_chg_pct']:+.2f}%")
    c2.metric("Open interest", _fmt(b["oi"]), f"{b['oi_chg_pct']:+.2f}%")
    c3.metric("Volume (session)", _fmt(b["volume"]))
    st.info(f"Build-up reading: **{b['signal']}**")
    st.caption(f"Session {b['day']}. Price and open interest are compared "
               f"with the previous session's last 5-minute candle "
               f"(close {b['prev_close']:,.2f}, OI {_fmt(b['prev_oi'])}). "
               f"Contract expires {f['expiry']}.")
    st.caption("Reading it: price up + OI up = long build-up. Price down + "
               "OI up = short build-up. Price up + OI down = short covering. "
               "Price down + OI down = long unwinding. A description of what "
               "happened, not a prediction.")


def _chain_block(token):
    st.subheader("NIFTY option open interest")
    exps = _expiries(token)
    if not exps:
        st.info("No upcoming NIFTY expiries found.")
        return
    expiry = st.selectbox("Expiry", exps[:6], index=0)
    rows, spot = _chain(token, expiry)
    if not rows or not spot:
        st.info("No option chain data right now.")
        return
    df = pd.DataFrame(rows)
    tot_c, tot_p = df["call_oi"].sum(), df["put_oi"].sum()
    pcr = tot_p / tot_c if tot_c else float("nan")
    res = df.loc[df["call_oi"].idxmax()]
    sup = df.loc[df["put_oi"].idxmax()]
    atm = df.iloc[(df["strike"] - spot).abs().argmin()]["strike"]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("NIFTY spot", f"{spot:,.2f}")
    c2.metric("Put-call ratio (OI)", f"{pcr:.2f}")
    c3.metric("Resistance wall (max call OI)", f"{res['strike']:,.0f}")
    c4.metric("Support wall (max put OI)", f"{sup['strike']:,.0f}")
    st.caption(f"Call OI at {res['strike']:,.0f}: {_fmt(res['call_oi'])}. "
               f"Put OI at {sup['strike']:,.0f}: {_fmt(sup['put_oi'])}.")
    st.caption("Walls are the strikes where the most call or put contracts "
               "are open. Traders often watch them as rough ceiling and floor "
               "levels. They are not guarantees and they move during the day.")

    near = df[(df["strike"] >= atm - 10 * _step(df)) &
              (df["strike"] <= atm + 10 * _step(df))].copy()
    fig, ax = plt.subplots(figsize=(11, 4.5))
    w = _step(df) * 0.4
    ax.bar(near["strike"] - w / 2, near["call_oi"], width=w,
           label="Call OI (resistance)", color="#d9534f")
    ax.bar(near["strike"] + w / 2, near["put_oi"], width=w,
           label="Put OI (support)", color="#2e8b57")
    ax.axvline(spot, color="grey", linestyle="--", linewidth=1,
               label=f"Spot {spot:,.0f}")
    ax.set_title(f"Open interest by strike, expiry {expiry}")
    ax.set_xlabel("Strike")
    ax.set_ylabel("Open interest (contracts)")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

    near["Call OI chg"] = near["call_oi"] - near["call_prev_oi"]
    near["Put OI chg"] = near["put_oi"] - near["put_prev_oi"]
    show = near.rename(columns={
        "strike": "Strike", "call_oi": "Call OI", "call_ltp": "Call price",
        "put_oi": "Put OI", "put_ltp": "Put price"})[
        ["Call OI chg", "Call OI", "Call price", "Strike", "Put price",
         "Put OI", "Put OI chg"]]
    st.markdown("**Strikes near the money** (change is versus the previous "
                "session)")
    st.dataframe(show.reset_index(drop=True), use_container_width=True,
                 hide_index=True)


def _step(df):
    s = df["strike"].diff().dropna()
    return float(s.mode().iloc[0]) if len(s) else 50.0


def _stocks_block(token):
    st.subheader("NIFTY 50 stocks: futures build-up")
    st.caption("One data request per stock, so this loads only when you tap "
               "the button and is remembered for 5 minutes. The stock list "
               "is the one in data.py and may lag the real index.")
    if st.button("Load stock build-up"):
        st.session_state["oi_load_stocks"] = True
    if not st.session_state.get("oi_load_stocks"):
        return
    with st.spinner("Fetching stock futures..."):
        rows, errs, n = _stock_buildup(token)
    if not rows:
        st.info("No stock futures data came back." +
                (f" ({errs[0]})" if errs else ""))
        return
    df = pd.DataFrame(rows)
    counts = df["Signal"].value_counts()
    cols = st.columns(4)
    for col, name in zip(cols, ["Long build-up", "Short build-up",
                                "Short covering", "Long unwinding"]):
        col.metric(name, int(counts.get(name, 0)))
    pick = st.radio("Show", ["All", "Long build-up", "Short build-up",
                             "Short covering", "Long unwinding"],
                    horizontal=True)
    if pick != "All":
        df = df[df["Signal"] == pick]
    df = df.sort_values("OI chg %", ascending=False)
    st.dataframe(df.reset_index(drop=True), use_container_width=True,
                 hide_index=True)
    st.caption(f"{len(rows)} of {n} stock futures loaded"
               + (f", {len(errs)} failed." if errs else "."))


def render(secrets):
    st.header("Open interest dashboard")
    st.warning("Market data only, from Upstox. This is not trade advice and "
               "nothing here places orders. Open interest shows what "
               "traders are holding, not where price will go.")

    token = ux.get_token(secrets)
    if not token:
        st.info("This page needs an Upstox Analytics Token. It is not set "
                "up in this app yet, so there is nothing to show here. The "
                "other pages work without it.")
        return

    now = _ist_now()
    if _market_open(now):
        st.success(f"Market hours (IST {now:%H:%M}). Data is live and "
                   "refreshes about every minute.")
    else:
        st.info(f"The market looks closed now (IST {now:%a %H:%M}), so this "
                "page shows the last close. Holidays are not detected.")

    auto = st.checkbox("Refresh automatically every 60 seconds",
                       value=_market_open(now))

    @st.fragment(run_every=60 if auto else None)
    def live_part():
        try:
            _futures_block(token)
            _chain_block(token)
        except ux.UpstoxError as e:
            st.error(str(e))
        if st.button("Refresh now"):
            st.cache_data.clear()
            st.rerun()

    live_part()
    try:
        _stocks_block(token)
    except ux.UpstoxError as e:
        st.error(str(e))
