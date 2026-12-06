# NIFTY Algo Lab - Opening Range Momentum

A learning app built around one strategy: your 5-minute Opening Range
Momentum blueprint (the GRG/RGR pattern). It watches today's opening range
live, backtests the blueprint honestly on real 5-minute NSE data, and
includes a paper-trading mode so you can build a track record with zero
real money.

**No real trades. No broker connection. No profit promises. This is a
learning tool.**

---

## What is in the box

| File | What it does |
|---|---|
| `app.py` | The dashboard. Four pages: Live, Backtest, Paper trading, Learn. |
| `strategy.py` | Your blueprint, made precise: every rule (strong candle, small pullback, physical cross, 10:30 cancel, volume/index filters, stop, 1:2 target, break-even, time exit) is a commented parameter. |
| `backtest.py` | Turns the trade list into win rate, expectancy (R), drawdown, equity curve. |
| `data.py` | Downloads free candles from Yahoo Finance (daily, 15-minute, 5-minute). |
| `paper_trading.py` | Logs practice trades to `paper_trades.csv` and works out your paper P&L. |
| `requirements.txt` | The Python libraries the app needs. |

---

## Setup, step by step (no Python experience needed)

### Windows

1. **Install Python.** Go to https://www.python.org/downloads/ and click
   the big yellow "Download Python" button. Run the installer. On the
   first screen, **tick the box "Add python.exe to PATH"** (this matters),
   then click "Install Now".
2. **Open a terminal.** Press the Windows key, type `cmd`, press Enter.
3. **Go to the project folder.** If you unzipped it to Downloads:
   ```
   cd Downloads\nifty-algo-lab
   ```
4. **Install the libraries** (one time, a few minutes):
   ```
   pip install -r requirements.txt
   ```
5. **Start the app:**
   ```
   streamlit run app.py
   ```
6. Your browser opens with the dashboard (if not, copy the
   `http://localhost:8501` address it prints). Stop it with `Ctrl + C`.

### Mac

1. **Install Python** from https://www.python.org/downloads/ (macOS
   installer).
2. **Open Terminal** (`Cmd + Space`, type `Terminal`).
3. Then:
   ```
   cd ~/Downloads/nifty-algo-lab
   pip3 install -r requirements.txt
   streamlit run app.py
   ```

---

## Using the app

* **Live** - pick the index or any NIFTY 50 stock. The page refreshes
  itself every 45 seconds and shows where today's setup stands: still
  forming, no setup, watching for the cross, trigger fired (with the
  entry, stop and target), or cancelled at 10:30. Two honest limits:
  free Yahoo data is delayed about 15 minutes, and open interest plus
  Greeks are not in free data at all, so those filters appear as a
  manual checklist to confirm on your broker terminal. Both limits lift
  the day you connect Kite Connect.
* **Backtest** - replays the blueprint on ~60 days of 5-minute candles
  (all Yahoo keeps) for the index or any single stock, basic version
  versus filtered version side by side, with the trade-by-trade equity
  curve and the full trade log.
* **Paper trading** - log the blueprint's trades each morning with fake
  money. A few months of this log is worth more than any backtest.
* **Learn** - the strategy, the metrics, and the honest path forward,
  in plain words.

---

## Your blueprint, made precise

Every rule is a commented parameter in `strategy.py`. The judgment calls
we had to make, so you can correct them:

* **"Strong" candle 1**: body is at least 60% of the candle's range.
* **"Small" pullback**: candle 2's range is at most 60% of candle 1's.
* **Entry**: we watch for the physical cross from candle 3 until 10:30.
  A cross can never be "inside the range", so the no-trade warning is
  automatic.
* **Index alignment**: longs need NIFTY above its day's open and not
  within 0.15% under the next 500-point mark (our documented stand-in
  for "major resistance"); shorts mirror this.
* **Fills**: if one candle contains both stop and target we assume the
  stop hit first; gaps through the stop fill at the open. Conservative
  on purpose.
* **Costs**: 0.03% per side (realistic intraday equity). Options, which
  the Greeks section of your blueprint is about, amplify both moves and
  costs and cannot be backtested with free data.

## What the backtest showed (5-minute candles, Sep 7 - Dec 4 2026, ~60 trading days)

Tested across the NIFTY 50 index and its stocks (50 instruments; Tata
Motors' ticker is unavailable on Yahoo right now), 0.03% cost per side,
no look-ahead, conservative fills:

| Metric | Basic (price only) | Filtered (volume + index) |
|---|---|---|
| Trades triggered | 202 | 80 |
| Win rate (after costs) | 34.7% | 37.5% |
| Expectancy per trade | -0.22 R | -0.12 R |
| Total return (compounded) | -11.7% | -3.4% |
| Max drawdown | -11.9% | -3.6% |
| Target (1:2) reached | 27 of 202 | 16 of 80 |

**The honest verdict.** With a 1:2 target you break even near a 34-35%
win rate after costs - so the basic version sits exactly at breakeven
before costs and underwater after, and the filters genuinely helped
(fewer, better trades, smaller losses) without reaching profitability.
The blueprint's claimed scorecard (45% basic, 60%+ filtered) did NOT
show up in this sample: measured, those numbers were 35% and 38%. And
60 days is a small sample - a handful of trades either way could flip
the sign of expectancy. That is exactly what the paper-trading log is
for: let the next few months of live setups cast the deciding votes.

---

## Going further: real-time data and automation

All market data flows through one file, `data.py`. When you are ready:

1. Open a Zerodha account and enable **Kite Connect**
   (https://kite.trade), their developer API (monthly fee).
2. `pip install kiteconnect` and swap the inside of the download
   functions in `data.py` for Kite calls. That one change gives the app
   true real-time ticks, open interest, and Greeks - the Live page's
   manual checklist becomes automatic.
3. Kite Connect can also *place* orders. Do not automate real orders
   until you have paper traded for months and know exactly what the code
   does on a bad morning. Start with amounts you can afford to lose
   completely.

---

## The one rule

**No strategy, including this one, can promise profits.** Claimed win
rates in any blueprint are claims until your own backtest and your own
paper-trading log confirm them. This app exists to run exactly those two
checks.
