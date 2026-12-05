"""Back-test (Lab v3 step 4): replay the engines on past days to give each a starting track record.

For every 5th trading day in the price history (once there is enough history to train on),
each engine scores the holdings using only what was known then:
  quant        trains only on days whose 20-day result was known before that day
  fundamental  uses only SEC filings filed before that day (Alpha Vantage: cached data only)
  macro        uses VIX and FRED data up to that day
  news         has no past news forms, so it sits out
Then the same scoring as the live system measures who was right (rank correlation with the
20-day result vs the S&P 500, measured from the next open, counted per independent period). Results go to BACKTEST_SCORES (every past score, kept for the
dataset) and ENGINE_TRACK (kind engine_backtest).

Caution, written into every track row: these are our own 28 holdings, chosen with hindsight
(we own them partly because many did well), over about 1 year of test days. This is a
starting record, not proof. The learning step counts back-test days at half weight.

Run (GitHub, manual): python -m lab.backtest [--every 5]
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

import pandas as pd

from lab.combiner import build_cards
from lab.engines.fundamental import FundamentalEngine
from lab.engines.macro import REGIME_START, MacroEngine
from lab.engines.quant import HORIZON, QuantEngine
from lab.run_learning import house_rows
from lab.schema import COLUMNS
from lab.scoring import TRACK_COLUMNS, engine_track, outcomes
from lab.universe import load_holdings

MIN_TRAIN_DAYS = 260


class CacheOnlyEarnings:
    """Alpha Vantage earnings from the local cache only (the back-test spends no API calls)."""

    def __init__(self):
        from lab.engines.fundamental import CACHE
        self.dir = CACHE / "av_earnings"

    def quarters(self, ticker, today):
        import json
        f = self.dir / f"{ticker}.json"
        return json.loads(f.read_text())["quarterlyEarnings"] if f.exists() else None


class CachedEdgar:
    def __init__(self, inner):
        self.inner, self._facts = inner, {}

    def cik(self, t):
        return self.inner.cik(t)

    def facts(self, cik):
        if cik not in self._facts:
            self._facts[cik] = self.inner.facts(cik)
        return self._facts[cik]


def backtest_days(history, every: int) -> list[pd.Timestamp]:
    cal = history["SPY"].index
    return list(cal[MIN_TRAIN_DAYS:len(cal) - HORIZON - 1:every])


def run(history, holdings, macro, edgar, every: int, now: str, log=print) -> tuple[list[dict], list[dict], list[dict]]:
    from lab.validation import load_holdout
    start, _ = load_holdout()
    history = {t: df.loc[df.index < pd.Timestamp(start)] for t, df in history.items()}
    macro = {t: series.loc[series.index < pd.Timestamp(start)] for t, series in macro.items()}
    quant, fund = QuantEngine(history=history, placebo=False), FundamentalEngine(edgar=edgar, earnings=CacheOnlyEarnings())
    mac = MacroEngine(history=history, macro=macro)
    cal = history["SPY"].index
    all_rows, house = [], []
    days = backtest_days(history, every)
    for n, cutoff in enumerate(days, 1):
        asof = (cutoff + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        rows = []
        for eng in (quant, fund, mac):
            try:
                rows += eng.score(asof, holdings)
            except Exception as exc:
                rows += [eng.row(asof, h["ticker"], "ERROR", reason=f"{type(exc).__name__}"[:100]) for h in holdings]
        for r in rows:
            r.update(run_id=f"BACKTEST-{now}", created_utc=now)
        all_rows += rows
        cards = build_cards(rows, holdings, asof, "BACKTEST", now, history=history,
                            weights={"quant": 1 / 3, "fundamental": 1 / 3, "macro": 1 / 3, "news": 0.0})
        house += house_rows(cards)
        log(f"{n}/{len(days)} {asof}: {sum(r['status'] in ('OK', 'RAW') for r in rows)} scores")
    score_dates = {}
    for d in sorted({r["asof_date"] for r in all_rows}):
        before = cal[cal < pd.Timestamp(d)]
        score_dates[d] = before[-1].strftime("%Y-%m-%d")
    outs = outcomes(history, holdings, score_dates, set(), now)
    track = engine_track(all_rows + house, outs, datetime.now(timezone.utc).strftime("%Y-%m-%d"), now,
                         source="backtest")
    for t in track:
        t["note"] = ("back-test on our own 28 holdings (picked with hindsight), every few days, "
                     "overlapping windows: a starting record, not proof")
    return all_rows, outs, track


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--every", type=int, default=5)
    a = p.parse_args(argv)
    import os

    from lab.data.fred import SERIES, fetch_series
    from lab.data.history import load_history_cached
    from lab.engines.fundamental import EdgarClient
    from lab.sheet_writer import SheetsClient, write_rows
    history = load_history_cached()
    last = history["SPY"].index[-1].strftime("%Y-%m-%d")
    macro = {sid: fetch_series(sid, REGIME_START, last) for sid in SERIES}
    edgar = CachedEdgar(EdgarClient(os.environ["SEC_USER_AGENT"]))
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows, outs, track = run(history, load_holdings(), macro, edgar, a.every, now)
    client = SheetsClient()
    write_rows("BACKTEST_SCORES", COLUMNS, rows, "row_id", client)
    write_rows("ENGINE_TRACK", TRACK_COLUMNS, track, "track_id", client)
    print(f"back-test: {len(rows)} past scores, {len(outs)} outcomes")
    for t in track:
        if t["horizon_days"] == 20:
            print(f"{t['who']:<12} days={t['n_days']:<4} corr={t['avg_rank_corr']} brier={t['brier']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
