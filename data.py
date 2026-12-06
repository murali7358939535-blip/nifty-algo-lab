"""
data.py
=======
Everything about getting market data.

We use Yahoo Finance (via the yfinance library) because it is free and
needs no account. NSE stocks carry the ".NS" suffix there, and the NIFTY
50 index is "^NSEI".

DESIGN NOTE - where a broker feed would plug in later:
    Every other file in this project asks THIS file for data and never
    talks to Yahoo directly. So when you eventually open a Zerodha account
    and want live data from Kite Connect, you only need to swap the
    internals of download_close()/download_latest_closes() below. The
    strategy, backtester and dashboard would not change at all.
"""

import pandas as pd
import yfinance as yf

INDEX_SYMBOL = "^NSEI"          # the NIFTY 50 index
DEFAULT_START = "2014-12-01"    # over a decade of daily history

# The NIFTY 50 constituents. The index changes over time (companies are
# swapped in and out twice a year), so treat this list as a snapshot and
# edit it freely - it is just Python data.
NIFTY50 = [
    "ADANIENT", "ADANIPORTS", "APOLLOHOSP", "ASIANPAINT", "AXISBANK",
    "BAJAJ-AUTO", "BAJAJFINSV", "BAJFINANCE", "BEL", "BHARTIARTL",
    "CIPLA", "COALINDIA", "DRREDDY", "EICHERMOT", "ETERNAL",
    "GRASIM", "HCLTECH", "HDFCBANK", "HDFCLIFE", "HEROMOTOCO",
    "HINDALCO", "HINDUNILVR", "ICICIBANK", "INDUSINDBK", "INFY",
    "ITC", "JIOFIN", "JSWSTEEL", "KOTAKBANK", "LT",
    "M&M", "MARUTI", "NESTLEIND", "NTPC", "ONGC",
    "POWERGRID", "RELIANCE", "SBILIFE", "SBIN", "SHRIRAMFIN",
    "SUNPHARMA", "TATACONSUM", "TATAMOTORS", "TATASTEEL", "TCS",
    "TECHM", "TITAN", "TRENT", "ULTRACEMCO", "WIPRO",
]


def to_yahoo(symbol):
    """Turn 'RELIANCE' into 'RELIANCE.NS'; leave index symbols alone."""
    if symbol.startswith("^") or symbol.endswith(".NS"):
        return symbol
    return f"{symbol}.NS"


def _flatten_ohlc(df, ticker):
    """Pull one ticker's Open/High/Low/Close out of a yfinance download."""
    sub = df
    if isinstance(df.columns, pd.MultiIndex):
        if ticker in df.columns.get_level_values(0):
            sub = df[ticker]                    # group_by="ticker" layout
        else:
            # (Price, Ticker) layout: drop the ticker level for ours.
            sub = df.xs(ticker, axis=1, level=-1)
    cols = [c for c in ("Open", "High", "Low", "Close", "Volume")
            if c in sub.columns]
    out = sub[cols]
    return out.dropna()


def download_ohlc(symbol, start=DEFAULT_START, interval="1d"):
    """
    Download OHLC candles for one symbol and return a clean DataFrame.
    Returns None if nothing came back.

    `interval` is a yfinance candle size: "1d" for daily, "15m" for
    15-minute candles. Note that Yahoo only keeps about the last 60 days
    of 15-minute data, so intraday backtests are short by nature.
    """
    kwargs = dict(auto_adjust=True, progress=False)
    if interval == "1d":
        kwargs["start"] = start
    else:
        kwargs["period"] = "60d"   # the most Yahoo serves for 15m candles
        kwargs["interval"] = interval
    df = yf.download(to_yahoo(symbol), **kwargs)
    if df is None or df.empty:
        return None
    out = _flatten_ohlc(df, to_yahoo(symbol))
    return out if len(out) else None


def download_close(symbol, start=DEFAULT_START):
    """Daily closing prices for one symbol, as a pandas Series."""
    ohlc = download_ohlc(symbol, start=start, interval="1d")
    return None if ohlc is None else ohlc["Close"]


def download_latest_closes(symbols):
    """
    Download one year of closes for many symbols in a single batch call
    (much faster than 50 separate downloads) and return
    {symbol: latest_close_price} for the ones that worked.
    """
    tickers = [to_yahoo(s) for s in symbols]
    df = yf.download(tickers, period="1y", auto_adjust=True,
                     progress=False, group_by="ticker", threads=True)
    latest = {}
    for symbol in symbols:
        try:
            series = df[to_yahoo(symbol)]["Close"].dropna()
            if len(series):
                latest[symbol] = round(float(series.iloc[-1]), 2)
        except Exception:
            continue   # skip symbols Yahoo could not serve
    return latest


def download_history_for_signals(symbols, start="2023-01-01"):
    """
    Download enough daily OHLC history for each symbol to evaluate the
    strategies, returned as {symbol: DataFrame of OHLC candles}. Used by
    the dashboard's signals page.
    """
    out = {}
    tickers = [to_yahoo(s) for s in symbols]
    df = yf.download(tickers, start=start, auto_adjust=True,
                     progress=False, group_by="ticker", threads=True)
    for symbol in symbols:
        try:
            ohlc = _flatten_ohlc(df, to_yahoo(symbol))
            if len(ohlc):
                out[symbol] = ohlc
        except Exception:
            continue
    return out
