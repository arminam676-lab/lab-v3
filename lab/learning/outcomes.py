"""What really happened: did each stock beat the S&P 500 over the next 20 trading days?

Same definition as the quant engine's target: start at the close of the engine's data_cutoff day
(the last day it could see), end 20 SPY trading days later, both in US dollars.
UK stocks priced in pence are converted with GBP/USD, exactly like the quant engine does.
If the 20 days haven't finished yet, or a price is missing, the outcome is EMPTY (never a guess).
"""
from __future__ import annotations

import pandas as pd

HORIZON = 20
SPY = "SPY"
FX = "CURRENCY:GBPUSD"


def usd_closes(history: dict[str, pd.DataFrame], holdings: list[dict]) -> pd.DataFrame:
    """One column of US-dollar closing prices per holding (plus SPY), on SPY's trading days."""
    if SPY not in history:
        raise ValueError("no SPY history, so no outcome can be measured")
    cal = history[SPY].index
    fx = history[FX]["close"].reindex(cal, method="ffill") if FX in history else None
    cols = {SPY: history[SPY]["close"]}
    for h in holdings:
        df = history.get(h.get("price_ticker", ""))
        if df is None:
            continue
        close = df["close"].reindex(cal, method="ffill", limit=3)
        if h.get("currency") == "GBX":
            if fx is None:
                continue
            close = close / 100.0 * fx
        cols[h["ticker"]] = close
    return pd.DataFrame(cols, index=cal)


def outcome(closes: pd.DataFrame, ticker: str, data_cutoff: str, horizon: int = HORIZON):
    """Return (beat, excess_return, known_date). beat is 1, 0 or None when not knowable yet."""
    if ticker not in closes.columns or not data_cutoff:
        return None, None, None
    cal = closes.index
    i = cal.searchsorted(pd.Timestamp(data_cutoff), side="right") - 1   # last trading day <= cutoff
    if i < 0 or i + horizon >= len(cal):
        return None, None, None
    s0, s1 = closes[ticker].iloc[i], closes[ticker].iloc[i + horizon]
    m0, m1 = closes[SPY].iloc[i], closes[SPY].iloc[i + horizon]
    if pd.isna(s0) or pd.isna(s1) or pd.isna(m0) or pd.isna(m1) or s0 <= 0 or m0 <= 0:
        return None, None, None
    excess = s1 / s0 - m1 / m0
    return int(excess > 0), float(excess), cal[i + horizon].strftime("%Y-%m-%d")


def add_outcomes(scores: pd.DataFrame, closes: pd.DataFrame, horizon: int = HORIZON) -> pd.DataFrame:
    """Add beat / excess_20d / known_date columns to ENGINE_SCORES rows."""
    out = scores.copy()
    res = [outcome(closes, t, c, horizon) for t, c in zip(out["ticker"], out["data_cutoff"].fillna(""))]
    out["beat"] = [r[0] for r in res]
    out["excess_20d"] = [r[1] for r in res]
    out["known_date"] = [r[2] for r in res]
    return out
