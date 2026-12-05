"""Combine step: one blended view per holding from the engines that have EARNED a say.

How it works, in plain words:
1. Only OK rows count, from engines with a reviewed back-test file (config/calibration/) of the
   same engine version. Everything else is ignored, never guessed.
2. The back-test file turns an engine's score into an expected 20-day return vs SPY ("view"),
   and says how much real results scattered around that view in the past ("view uncertainty").
3. Black-Litterman (Joel Lewis's tested code) blends the views:
   - starting point: no edge (0% vs SPY), because beating the index is hard;
   - each view pulls away from 0, harder when the engine was more reliable in the past;
   - stocks that move together share information through their covariance.
4. Cost check: is the blended edge more than 2x what buying and selling on eToro would cost?

Output: outputs/combined/<date>.csv, one row per holding. It never edits ENGINE_SCORES.
Known simplifications: engines' errors are treated as independent (they may overlap), and
tau (how unsure the "no edge" start is) is the textbook 0.05.
"""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pandas as pd

from lab.learning.calibration import expected_excess
from lab.learning.outcomes import SPY, usd_closes
from lab.toolkit.costs import round_trip_pct, worth_trading
from lab.toolkit.joellewis.asset_allocation import BlackLitterman
from lab.toolkit.joellewis.statistics_fundamentals import StatisticsFundamentals

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "combined"
TAU = 0.05
COV_DAYS = 252     # one year of daily returns for how stocks move together
MIN_COV_DAYS = 60
HORIZON = 20
COLUMNS = ["asof_date", "ticker", "status", "engines_used", "expected_excess_20d_pct",
           "uncertainty_20d_pct", "round_trip_cost_pct", "beats_cost", "reason"]


def engine_views(score_rows: list[dict], cals: dict[str, dict]) -> dict[str, list[tuple[str, float, float]]]:
    """{ticker: [(engine, expected 20-day excess, view variance), ...]} from eligible rows only."""
    views: dict[str, list] = {}
    for r in score_rows:
        c = cals.get(r["engine"])
        raw = r.get("raw_score")
        if raw in (None, ""):
            continue
        raw = float(raw)
        if r["status"] != "OK" or c is None or str(c["engine_version"]) != str(r["engine_version"]):
            continue
        q = float(expected_excess(c["excess"], [raw])[0])
        views.setdefault(r["ticker"], []).append((r["engine"], q, float(c["excess"]["residual_var"])))
    return views


def excess_covariance(history, holdings: list[dict], tickers: list[str], asof_date: str):
    """20-day covariance of returns vs SPY (US dollars), from the year before asof_date.
    Returns (tickers kept, matrix); a ticker without enough history is left out."""
    closes = usd_closes(history, holdings)
    closes = closes[closes.index < pd.Timestamp(asof_date)].tail(COV_DAYS + 1)
    daily = closes.pct_change().iloc[1:]
    excess = daily[[t for t in tickers if t in daily.columns]].sub(daily[SPY], axis=0)
    keep = [t for t in excess.columns if excess[t].notna().sum() >= MIN_COV_DAYS]
    data = excess[keep].dropna()
    if not keep or len(data) < MIN_COV_DAYS:
        return [], None
    if len(keep) == 1:
        cov = np.array([[np.var(data[keep[0]].to_numpy(), ddof=1)]])
    else:
        cov = StatisticsFundamentals.shrunk_covariance(data.to_numpy())
    return keep, cov * HORIZON


def blend(views: dict, tickers: list[str], cov20: np.ndarray) -> dict[str, tuple[float, float]]:
    """Black-Litterman with a 'no edge' start. Returns {ticker: (expected excess, uncertainty sd)}."""
    pos = {t: i for i, t in enumerate(tickers)}
    P, Q, omega = [], [], []
    for t in tickers:
        for _, q, var in views[t]:
            row = np.zeros(len(tickers))
            row[pos[t]] = 1.0
            P.append(row), Q.append(q), omega.append(var)
    bl = BlackLitterman(cov20, np.zeros(len(tickers)), tau=TAU)     # zero weights -> start at 0 edge
    P, Q, omega = np.array(P), np.array(Q), np.array(omega)
    mean = bl.posterior_returns(P, Q, omega)
    unc = np.sqrt(np.clip(np.diag(bl.posterior_covariance(P, omega) - cov20), 0, None))
    return {t: (float(mean[pos[t]]), float(unc[pos[t]])) for t in tickers}


def combine(asof_date: str, score_rows: list[dict], holdings: list[dict], cals: dict[str, dict],
            history=None) -> list[dict]:
    views = engine_views(score_rows, cals)
    result: dict[str, tuple[float, float]] = {}
    no_cov: set[str] = set()
    if views:
        if history is None:
            from lab.data.history import load_history_cached
            history = load_history_cached()
        kept, cov20 = excess_covariance(history, holdings, sorted(views), asof_date)
        no_cov = set(views) - set(kept)
        if kept:
            result = blend(views, kept, cov20)
    out = []
    for h in holdings:
        t = h["ticker"]
        row = dict.fromkeys(COLUMNS, "")
        row.update(asof_date=asof_date, ticker=t)
        if t in result:
            mean, sd = result[t]
            ok, why = worth_trading(h, abs(mean))
            parts = ", ".join(f"{e} {q:+.2%}" for e, q, _ in views[t])
            direction = "above" if mean >= 0 else "below"
            row.update(status="OK", engines_used=",".join(e for e, _, _ in views[t]),
                       expected_excess_20d_pct=round(100 * mean, 2), uncertainty_20d_pct=round(100 * sd, 2),
                       round_trip_cost_pct=round(100 * round_trip_pct(h), 2), beats_cost=ok,
                       reason=(f"views: {parts}; blended {mean:+.2%} ({direction} SPY) +/- {sd:.2%}; "
                               f"cost check: {why}"))
        elif t in no_cov:
            row.update(status="NO_DATA", reason="has engine views but not enough price history to blend them")
        else:
            row.update(status="NO_DATA", reason="no engine has a tested view for this stock yet")
        out.append(row)
    return out


def write(rows: list[dict], asof_date: str, out_dir: Path = OUT_DIR) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{asof_date}.csv"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return path
