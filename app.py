"""
app.py
======
NIFTY Algo Lab: a learning app built around one strategy - the 5-minute
Opening Range Momentum blueprint (GRG/RGR). Run it with:

    streamlit run app.py

Then open the web address it prints (usually http://localhost:8501).

Pages:
    Live          - today's opening-range setup
    Open interest - NIFTY futures and options open interest (Upstox data)
    Backtest      - replay the blueprint on ~60 days of 5-minute candles
    Paper trading - practice trades with fake money, logged to a CSV
    Learn         - the honest beginner's guide to all of this
"""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

import backtest
import data
import oi_page
import paper_trading
import strategy

st.set_page_config(page_title="NIFTY Algo Lab", page_icon="📈", layout="wide")

st.title("📈 NIFTY Algo Lab - Opening Range Momentum")
st.caption("Your GRG/RGR 5-minute blueprint on real NSE data. Nothing here "
           "places real trades or promises profits.")

page = st.sidebar.radio("Choose a page",
                        ["Live", "Open interest", "Backtest", "Paper trading",
                         "Learn"])

# The blueprint's knobs. Every rule lives in strategy.py; these are the
# ones worth playing with first.
st.sidebar.header("Strategy settings")
volume_filter = st.sidebar.checkbox("Volume filter (trigger volume > C2)",
                                    True)
index_filter = st.sidebar.checkbox("Index alignment filter", True)
rr = st.sidebar.number_input("Target (reward:risk)", 1.0, 4.0, 2.0, step=0.5)
params = {"volume_filter": volume_filter, "index_filter": index_filter,
          "reward_risk": rr}

st.sidebar.header("Costs")
cost_pct = st.sidebar.number_input(
    "Cost per side (%)", 0.0, 1.0, backtest.DEFAULT_COST_PER_SIDE * 100,
    step=0.01,
    help="0.03% is realistic for intraday equity on NSE. Delivery trades "
         "cost more like 0.15% per side.")


# ------------------------------------------------------------------- Live ---
if page == "Live":
    st.header("Live: today's opening range")
    st.warning("Free Yahoo data is delayed about 15 minutes, so this page "
               "is near-real-time, not tick-by-tick. True real-time needs a "
               "broker feed such as Zerodha Kite Connect (see the README). "
               "Nothing here places trades.")
    # No browser auto-refresh here: a meta refresh tag stays in the page and
    # kept reloading the app back to this page. Use "Refresh now" instead.
    if st.button("Refresh now"):
        st.rerun()

    instrument = st.selectbox("Instrument",
                              ["NIFTY 50 index"] + data.NIFTY50)
    ticker = (data.INDEX_SYMBOL if instrument == "NIFTY 50 index"
              else instrument)

    with st.spinner("Fetching the latest 5-minute candles..."):
        ohlc = data.download_ohlc(ticker, interval="5m")
    if ohlc is None:
        st.error("No data right now. Try again in a minute.")
        st.stop()

    state = strategy.opening_range_state(ohlc, **params)
    if state.get("phase") == "no-data":
        st.error("No session data found.")
        st.stop()

    st.subheader(f"{instrument} - {state['day']} - last price "
                 f"{state['last_price']}")
    phase = state["phase"]
    if phase == "forming":
        st.info("Opening range still forming (need the first three "
                "5-minute candles, 09:15-09:30).")
    elif phase == "no-setup":
        st.info("No GRG/RGR setup today: the first three candles did not "
                "form the pattern. No trade.")
    else:
        c1, c2, c3 = st.columns(3)
        c1.metric("Pattern", state["pattern"])
        c2.metric("Entry trigger", state["trigger_level"])
        c3.metric("C3 volume > C2?",
                  {True: "yes", False: "no", None: "n/a"}
                  [state["c3_volume_beats_c2"]])
        c1, c2, c3 = st.columns(3)
        c1.metric("Stop loss", state["stop"])
        c2.metric("Target (1:2)", state["target"])
        if phase == "triggered":
            st.success(f"TRIGGER FIRED: price crossed "
                       f"{state['trigger_level']}. The blueprint's trade is "
                       f"active: stop {state['stop']}, target "
                       f"{state['target']}, break-even at 1:1, time exit in "
                       "20-30 minutes.")
        elif phase == "watching":
            st.info("Setup valid, waiting for the physical cross. Cancels "
                    "at 10:30 if it never triggers.")
        elif phase == "cancelled":
            st.warning("10:30 passed with no trigger. Setup cancelled, as "
                       "the blueprint demands.")

    # The filters free data cannot supply: a manual pre-trade checklist,
    # ready to become automatic when a broker feed is connected.
    st.subheader("Manual checklist (needs your broker terminal)")
    st.caption("Open interest and Greeks are not in free data, so check "
               "these yourself before acting on any trigger. They light up "
               "automatically once Kite Connect is connected.")
    st.checkbox("OI rising? (fresh buildup, not a short-covering trap)")
    st.checkbox("Option delta 0.55-0.65, slight ITM/ATM?")
    st.checkbox("Index aligned with the trade direction?")
    st.checkbox("Exit plan ready: stop, 1:2 target, break-even at 1:1, "
                "time exit in 20-30 min?")

    with st.expander("Today's 5-minute candles"):
        day_bars = ohlc.between_time("09:15", "15:25")
        day_bars = day_bars.loc[
            day_bars.index.date == day_bars.index[-1].date()]
        st.dataframe(day_bars.round(2), use_container_width=True)


# ---------------------------------------------------------- Open interest ---
elif page == "Open interest":
    oi_page.render(st.secrets)


# --------------------------------------------------------------- Backtest ---
elif page == "Backtest":
    st.header("Backtest the blueprint on 5-minute candles")
    st.caption("Yahoo keeps about 60 days of 5-minute history, so every "
               "test here is a small sample. Treat the numbers as a rough "
               "sketch, not a verdict.")
    instrument = st.selectbox("Instrument",
                              ["NIFTY 50 index"] + data.NIFTY50)
    ticker = (data.INDEX_SYMBOL if instrument == "NIFTY 50 index"
              else instrument)

    if st.button("Run backtest"):
        with st.spinner(f"Downloading {instrument} 5-minute candles..."):
            ohlc = data.download_ohlc(ticker, interval="5m")
            idx = (ohlc if ticker == data.INDEX_SYMBOL
                   else data.download_ohlc(data.INDEX_SYMBOL, interval="5m"))
        if ohlc is None:
            st.error(f"Could not download data for {instrument}.")
            st.stop()

        results = {}
        for label, vf, xf in [("Basic (price only)", False, False),
                              ("Filtered (volume + index)", True, True)]:
            trades = strategy.opening_range_trades(
                ohlc, index_ohlc=idx, volume_filter=vf, index_filter=xf,
                reward_risk=rr, cost_per_side=cost_pct / 100)
            results[label] = (trades, backtest.trade_stats(trades))

        cols = st.columns(2)
        for col, (label, (trades, stats)) in zip(cols, results.items()):
            col.subheader(label)
            col.metric("Trades triggered", stats["trades"])
            col.metric("Win rate", f"{stats['win_rate']:.0%}")
            col.metric("Expectancy per trade", f"{stats['expectancy_r']:+.2f} R")
            col.metric("Total return", f"{stats['total_return']:.1%}")
            col.metric("Max drawdown", f"{stats['max_drawdown']:.1%}")
            if stats["exits"]:
                col.caption("Exits: " + ", ".join(
                    f"{k} {v}" for k, v in stats["exits"].items()))

        # Equity curves, trade by trade.
        fig, ax = plt.subplots(figsize=(11, 5))
        for label, (trades, stats) in results.items():
            if len(stats["equity"]):
                ax.plot(range(1, len(stats["equity"]) + 1),
                        stats["equity"].values, marker="o", markersize=3,
                        label=label)
        ax.axhline(1.0, color="grey", linewidth=0.8)
        ax.set_title(f"{instrument}: growth of ₹1, trade by trade "
                     f"(after {cost_pct:.2f}% cost per side)")
        ax.set_xlabel("Trade number")
        ax.legend()
        ax.grid(alpha=0.3)
        fig.tight_layout()
        st.pyplot(fig)

        st.caption("Reading the numbers: with a 1:2 target you break even "
                   "near a 34-35% win rate after costs. Expectancy above "
                   "0 R means the average trade made money; below 0 R it "
                   "lost. And 60 days is a small sample - a handful of "
                   "lucky or unlucky trades can swing everything.")

        trades_f, _ = results["Filtered (volume + index)"]
        if trades_f:
            st.subheader("Filtered trades")
            st.dataframe(pd.DataFrame(trades_f).drop(columns=["net_pct"]),
                         use_container_width=True)


# ---------------------------------------------------------- Paper trading ---
elif page == "Paper trading":
    st.header("Paper trading (practice with fake money)")
    st.write("Log hypothetical trades here. They are saved to "
             "`paper_trades.csv` on your computer. No real money, "
             "no broker, no risk. Use it to log the blueprint's trades "
             "each morning and build an honest track record.")

    with st.form("new_trade"):
        col1, col2, col3 = st.columns(3)
        symbol = col1.selectbox("Stock", data.NIFTY50)
        side = col2.selectbox("Side", ["BUY", "SELL"])
        qty = col3.number_input("Quantity", 1, 100000, 1)
        submitted = st.form_submit_button("Log this paper trade")

    if submitted:
        with st.spinner("Getting the latest price..."):
            prices = data.download_latest_closes([symbol])
        price = prices.get(symbol)
        if price is None:
            st.error("Could not fetch a price right now. Try again.")
        else:
            trade = paper_trading.log_trade(symbol, side, qty, price)
            st.success(f"Logged: {side} {qty} x {symbol} at ₹{price} "
                       f"({trade['timestamp']})")

    trades = paper_trading.load_trades()
    if not trades.empty:
        st.subheader("Your trade log")
        st.dataframe(trades.iloc[::-1], use_container_width=True)

        if st.button("Calculate my paper profit/loss"):
            with st.spinner("Fetching latest prices..."):
                prices = data.download_latest_closes(
                    list(trades["symbol"].unique()))
            positions, cash = paper_trading.current_positions(prices)
            if positions.empty:
                st.write("All positions are closed.")
            else:
                st.subheader("Open positions")
                st.dataframe(positions, use_container_width=True)
            st.metric("Net cash from closed trades", f"₹{cash:,.2f}")
    else:
        st.info("No paper trades yet. Log your first one above.")


# ------------------------------------------------------------------- Learn ---
else:
    st.header("How this all works, honestly")
    st.markdown("""
### The blueprint
A 5-minute opening-range momentum strategy. In the first 15 minutes
(09:15-09:30) you watch three candles:

* **GRG (buy)**: a strong green candle, a small red pullback, then a
  green candle. You enter only when price physically crosses above the
  high of the first two candles.
* **RGR (sell)**: the mirror image, entering on a cross below their low.
* If the cross never happens by **10:30**, the setup is cancelled.
* Filters before entering: breakout-candle volume beats the pullback
  candle's volume, and the NIFTY index agrees with the direction.
* Risk: stop at the pullback candle's far side, target at **1:2**,
  stop moves to entry at **1:1**, and a **time exit** after 20-30
  minutes if neither is hit.

### What the backtest numbers mean
* **Win rate** - share of trades that made money after costs. With a
  1:2 target you break even near **34-35%** after costs, so win rate
  only means something next to that line.
* **Expectancy (R)** - the average trade's profit measured in units of
  its own risk. Above 0 the strategy makes money per trade; below 0 it
  loses. This is the single most important number on the Backtest page.
* **Max drawdown** - the worst peak-to-bottom fall of the equity curve.
  The pain number.
* **Sample size** - Yahoo only keeps ~60 days of 5-minute candles. A
  few dozen trades can look great or terrible by luck. Treat every
  number as a sketch, not a verdict.

### Why backtests can flatter
1. **Overfitting** - tune a rule enough on past data and it will look
   brilliant on exactly that data and fail on anything new.
2. **Look-ahead bias** - using information you could not have known at
   the time. This app only acts after a candle closes and fills stops
   before targets when both sit inside one candle.
3. **Costs** - brokerage, STT, exchange charges and GST eat returns.
   Intraday trades pay them twice a day; they are included here.
4. Even an honest backtest only describes the **past**. Markets change.

### The honest path forward
1. **Paper trade first.** Log the blueprint's trades each morning on
   the Paper trading page for a few months and review what happened.
2. **Experiment.** Change the filters, the target, the cancel time;
   test individual stocks against the index; watch how fragile most
   rules are.
3. **Only much later, automate.** Zerodha's Kite Connect API supplies
   real-time ticks plus open interest and Greeks - the two filters this
   app can only show as a manual checklist today. Start with amounts
   you can genuinely afford to lose entirely.

### The one rule
**No strategy, including this one, can promise profits.** Claimed win
rates in any blueprint are claims until your own backtest and your own
paper-trading log confirm them. This app exists to run exactly those
two checks.
""")
