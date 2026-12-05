"""Offline diagnostic of the seven newly covered issuer accounts.

No network, credentials, Sheet writes, fitting, model selection or production changes.
Input: separate JSON grids (raw, unformatted HISTORY values including the two header
rows), named after price ticker with ':' replaced by '_', e.g. LON_RR.json.
Run: python -m lab.research.fundamental_diagnostic --input-dir PATH

Protocol 20261205-fundamental-v04-seven: use only these seven names, frozen
fundamental weights, first SPY trading session on or after 2026-06-30, then every
20 SPY sessions. Compare ranks of points and trailing 20-session USD price returns
against the same seven forward price returns. Score before BOTH markets open.
Require exact open/close prices and prior FX close at entry; no stale fallback.
All endpoints before holdout and within the observed 2026-12-04 snapshot.
A missing name discards the whole period; no rescheduling or tuning.
These are today's holdings (hindsight), not a broad or independent test.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from lab.data.history import parse_history
from lab.data.issuer_accounts import load_issuer_accounts
from lab.engines.fundamental import FundamentalEngine
from lab.universe import load_holdings
from lab.validation import load_holdout

TICKERS = ("RR.L", "ONT.L", "LGEN.L", "FSG.L", "EMG.L", "TSM", "NBIS")
START = pd.Timestamp("2026-06-30")
LAST = pd.Timestamp("2026-12-04")
HORIZON = 20
FX = "CURRENCY:GBPUSD"


class NoEdgar:
    def cik(self, ticker):
        return None


def load_inputs(folder: Path, holdings: list[dict]) -> dict[str, pd.DataFrame]:
    history = {}
    for t in ["SPY", FX] + [h["price_ticker"] for h in holdings]:
        raw = json.loads((folder / (t.replace(":", "_") + ".json")).read_text())
        if not raw or raw[0][0] != t:
            raise ValueError(f"unexpected price grid for {t}")
        parsed = parse_history(raw)
        if t not in parsed:
            raise ValueError(f"missing price series for {t}")
        history[t] = parsed[t]
    return history


def price(history, ticker, day, field, sterling=False):
    series = history[ticker]
    if day not in series.index:
        return None
    value = float(series.loc[day, field])
    if sterling:
        fx = history[FX]["close"]
        # A daily FX close is not an executable morning quote. Use the previous
        # available daily observation at entry; a same-day proxy at close.
        fxday = day - pd.Timedelta(days=1) if field == "open" else day
        if fxday not in fx.index:
            return None
        value *= float(fx.loc[fxday]) / 100
    return value if np.isfinite(value) and value > 0 else None


def ic(scores, returns):
    return float(pd.Series(scores).rank().corr(pd.Series(returns).rank()))


def evaluate(history, holdings):
    if set(h["ticker"] for h in holdings) != set(TICKERS) or len(holdings) != len(TICKERS):
        raise ValueError("fixed seven-name diagnostic universe required")
    cutoff = min(LAST, pd.Timestamp(load_holdout()[0]) - pd.Timedelta(days=1))
    history = {t: d.loc[:cutoff] for t, d in history.items()}
    cal = history["SPY"].index
    if not cal.is_monotonic_increasing or not cal.is_unique:
        raise ValueError("bad SPY calendar")
    if len(cal) == 0 or cal[-1] < cutoff:
        raise ValueError("SPY snapshot does not reach the fixed last observation")
    public, issues = load_issuer_accounts(set(TICKERS))
    if issues or set(public) != set(TICKERS):
        raise ValueError("reviewed accounts missing or invalid")
    engine = FundamentalEngine(edgar=NoEdgar(), bloomberg={}, issuer_accounts=public)
    starts = range(cal.searchsorted(START), len(cal) - HORIZON + 1, HORIZON)
    periods, skipped = [], []
    for i in starts:
        day, end = cal[i], cal[i + HORIZON - 1]
        info = {"start": day.date().isoformat(), "end": end.date().isoformat()}
        if i < HORIZON + 1:
            skipped.append(dict(info, reason="insufficient trailing history"))
            continue
        old, last = cal[i - HORIZON - 1], cal[i - 1]
        rows = engine.score(info["start"], holdings)
        scores = {r["ticker"]: r["raw_score"] for r in rows if r["status"] == "RAW"}
        baseline, outcomes = {}, {}
        spy0, spy1 = price(history, "SPY", day, "open"), price(history, "SPY", end, "close")
        if spy0 is None or spy1 is None:
            skipped.append(dict(info, reason="missing exact benchmark prices"))
            continue
        benchmark = spy1 / spy0 - 1
        for h in holdings:
            t, px = h["ticker"], h["price_ticker"]
            uk = h["currency"] == "GBX"
            p0, p1 = price(history, px, day, "open", uk), price(history, px, end, "close", uk)
            b0, b1 = price(history, px, old, "close", uk), price(history, px, last, "close", uk)
            if all(x is not None for x in (p0, p1, b0, b1)):
                baseline[t] = b1 / b0 - 1
                outcomes[t] = p1 / p0 - 1 - benchmark
        if not all(set(x) == set(TICKERS) for x in (scores, baseline, outcomes)):
            skipped.append(dict(info, reason="missing exact prices or point-in-time score"))
            continue
        a, b = ic(scores, outcomes), ic(baseline, outcomes)
        if not np.isfinite(a) or not np.isfinite(b):
            skipped.append(dict(info, reason="undefined rank correlation"))
            continue
        periods.append(dict(info, fundamental_ic=a, baseline_ic=b, difference=a-b))
    n = len(periods)
    return {
        "experiment": "20261205-fundamental-v04-seven",
        "sample": len(TICKERS),
        "matured_nonoverlapping_periods": n,
        "matched_observations": n * len(TICKERS),
        "mean_fundamental_ic": float(np.mean([p["fundamental_ic"] for p in periods])) if n else None,
        "mean_baseline_ic": float(np.mean([p["baseline_ic"] for p in periods])) if n else None,
        "mean_ic_difference": float(np.mean([p["difference"] for p in periods])) if n else None,
        "periods": periods,
        "skipped": skipped,
        "verdict": "diagnostic only; no edge established (small hindsight-selected sample)",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input-dir", type=Path, required=True)
    args = p.parse_args()
    holdings = [h for h in load_holdings() if h["ticker"] in TICKERS]
    print(json.dumps(evaluate(load_inputs(args.input_dir, holdings), holdings), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
