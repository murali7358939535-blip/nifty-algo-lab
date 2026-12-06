"""
backtest.py
===========
Trade-level statistics for the opening-range blueprint.

The strategy produces a list of individual trades, each with a net
percentage result after costs. This file turns that list into the
headline numbers.

A backtest answers only one question: how would this rule have performed
IN THE PAST, on THIS sample. Sixty days of 5-minute data is a small
sample, so treat every number here as a rough sketch, not a verdict.
"""

import pandas as pd

# Realistic INTRADAY equity cost per side on NSE: lower STT than delivery
# trades, flat-fee discount brokerage, plus exchange charges and GST.
DEFAULT_COST_PER_SIDE = 0.0003   # 0.03%


def max_drawdown(equity_curve):
    """
    The worst peak-to-bottom fall of an equity curve, as a negative
    fraction. The pain number: how deep the losing streaks get.
    """
    running_peak = equity_curve.cummax()
    return (equity_curve / running_peak - 1).min()


def trade_stats(trades):
    """
    Turn the trade list from strategy.opening_range_trades into the
    headline numbers: trade count, win rate, average R (reward per unit
    of risk, after costs - this is also the expectancy per trade), total
    compounded return, max drawdown, exit-reason breakdown, and the
    equity curve. An empty list returns zeroed stats.
    """
    if not trades:
        return {"trades": 0, "win_rate": 0.0, "avg_r": 0.0,
                "expectancy_r": 0.0, "total_return": 0.0,
                "max_drawdown": 0.0, "exits": {}, "by_pattern": {},
                "equity": pd.Series(dtype=float)}
    df = pd.DataFrame(trades)
    equity = (1 + df["net_pct"]).cumprod()          # compound trade by trade
    return {
        "trades": len(df),
        "win_rate": float((df["net_pct"] > 0).mean()),
        "avg_r": float(df["r_net"].mean()),
        "expectancy_r": float(df["r_net"].mean()),  # average R IS expectancy
        "total_return": float(equity.iloc[-1] - 1),
        "max_drawdown": float(max_drawdown(equity)),
        "exits": df["exit_reason"].value_counts().to_dict(),
        "by_pattern": df.groupby("pattern")["r_net"].agg(
            ["count", "mean"]).round(3).to_dict("index"),
        "equity": equity,
    }
