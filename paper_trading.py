"""
paper_trading.py
================
Paper trading: practice trades with zero real money.

Every hypothetical trade is appended as one line to a local CSV file
(paper_trades.csv). From that log we can work out your current position
in each stock and, with the latest market price, your paper profit/loss.

Nothing here touches a broker. That is deliberate: the whole point of
this mode is to let you make mistakes for free.
"""

import os
from datetime import datetime

import pandas as pd

LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "paper_trades.csv")

COLUMNS = ["timestamp", "symbol", "side", "quantity", "price"]


def log_trade(symbol, side, quantity, price):
    """Append one paper trade to the CSV log."""
    side = side.upper()
    if side not in ("BUY", "SELL"):
        raise ValueError("side must be BUY or SELL")
    row = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "symbol": symbol,
        "side": side,
        "quantity": int(quantity),
        "price": float(price),
    }
    df = pd.DataFrame([row])
    # Write the header only when the file is new.
    df.to_csv(LOG_FILE, mode="a", index=False,
              header=not os.path.exists(LOG_FILE))
    return row


def load_trades():
    """Read the trade log; empty DataFrame if no trades yet."""
    if not os.path.exists(LOG_FILE):
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_csv(LOG_FILE)


def current_positions(latest_prices):
    """
    Net position and paper profit/loss per symbol.

    Buys add shares, sells remove them. P&L is marked to the latest price:
    (latest price - average buy price) x shares held. Realised profit from
    fully closed trades is folded into a simple cash figure.
    """
    trades = load_trades()
    if trades.empty:
        return pd.DataFrame(columns=["symbol", "shares", "avg_cost",
                                     "latest", "unrealised_pnl"]), 0.0

    cash = 0.0           # money in from sells minus money out for buys
    positions = {}       # symbol -> [shares, total_cost]
    for _, t in trades.iterrows():
        qty = int(t["quantity"])
        px = float(t["price"])
        if t["side"] == "BUY":
            shares, cost = positions.get(t["symbol"], [0, 0.0])
            positions[t["symbol"]] = [shares + qty, cost + qty * px]
            cash -= qty * px
        else:  # SELL
            shares, cost = positions.get(t["symbol"], [0, 0.0])
            sell_qty = min(qty, shares)
            if shares > 0:
                cost -= cost * (sell_qty / shares)   # shrink cost basis
            positions[t["symbol"]] = [shares - sell_qty, cost]
            cash += sell_qty * px

    rows = []
    for symbol, (shares, cost) in positions.items():
        if shares <= 0:
            continue
        latest = latest_prices.get(symbol)
        rows.append({
            "symbol": symbol,
            "shares": shares,
            "avg_cost": round(cost / shares, 2),
            "latest": latest,
            "unrealised_pnl": (round((latest - cost / shares) * shares, 2)
                               if latest is not None else None),
        })
    return pd.DataFrame(rows), round(cash, 2)
