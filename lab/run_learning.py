"""Daily learning step (runs before the engines each weekday morning).

  python -m lab.run_learning --date YYYY-MM-DD [--reweight]

1. Adds newly matured 5- and 20-day outcomes to OUTCOMES (measured from the next open).
2. Writes today's track records (each engine, the house score, PM_A, PM_B, CIO) to ENGINE_TRACK.
   These judge eligible current-version live forecasts, including the locked holdout.
3. On Mondays (or with --reweight) writes new engine votes to COMBINER_WEIGHTS; the combiner
   uses the newest row. No evidence yet -> equal votes. Votes and the calibration learn only
   from back-test and live outcomes that matured before the locked holdout (config/holdout.json).
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

import pandas as pd

from lab.earnings_policy import POLICY_SUFFIX, current_learning, current_scores
from lab.run_books import read_tab
from lab.scoring import (CALIBRATION_COLUMNS, OUTCOME_COLUMNS, TRACK_COLUMNS, WEIGHT_COLUMNS, calibrate,
                         current_outcomes, decision_track, engine_track, new_weights, outcomes)
from lab.universe import load_holdings


def house_rows(cards: list[dict], core: bool = False) -> list[dict]:
    """House rows from cards. core=True gives the score the calibration is fitted on: the plain
    average of the quant, fundamental and macro ranks (the same recipe as the back-test house),
    so the % learned on back-test days is applied to the same kind of score live."""
    from lab.combiner import core_score
    out = []
    for c in cards:
        v = core_score(c) if core else c.get("house_score")
        out.append({"asof_date": str(c["asof_date"]), "engine": "house", "ticker": c["ticker"],
                    "status": "RAW" if v not in ("", None) else "NO_DATA",
                    "raw_score": v, "prob_beat_spy_20d": None, "run_id": c.get("run_id"),
                    "created_utc": c.get("created_utc"), "combiner_version": c.get("combiner_version")})
    return out


def backtest_house(bt_rows: list[dict], holdings: list[dict], now: str) -> list[dict]:
    """Rebuild the back-test's house scores (equal votes, no news) from BACKTEST_SCORES."""
    from lab.combiner import build_cards
    by_day: dict[str, list[dict]] = {}
    for r in bt_rows:
        r = dict(r, asof_date=str(r["asof_date"]))
        by_day.setdefault(r["asof_date"], []).append(r)
    out = []
    for d, rows in by_day.items():
        ids = {r.get("run_id") for r in rows}
        run_id = next(iter(ids)) if len(ids) == 1 else None
        cards = build_cards(rows, holdings, d, run_id, now, history=None,
                            weights={"quant": 1 / 3, "fundamental": 1 / 3, "macro": 1 / 3, "news": 0.0})
        out += house_rows(cards)
    return out


def run(day: str, client, history, now: str, reweight: bool) -> dict:
    """Judging uses eligible current-version live results. Tuning (calibration, engine votes) uses only results
    that matured before the locked holdout (config/holdout.json), for both sources."""
    from lab.validation import tuning_outcomes, tuning_rows
    holdings = load_holdings()
    tickers = {h["ticker"] for h in holdings}
    scores = [dict(s, asof_date=str(s["asof_date"])) for s in read_tab(client, "ENGINE_SCORES")]
    cards = read_tab(client, "CARDS")
    bt_rows = [dict(r, asof_date=str(r["asof_date"])) for r in read_tab(client, "BACKTEST_SCORES")]
    bt_house = backtest_house(bt_rows, holdings, now)
    decisions = read_tab(client, "DECISIONS")
    stored = current_outcomes(read_tab(client, "OUTCOMES"))
    spy_days = history["SPY"].index
    score_dates = {}
    for d in sorted({s["asof_date"] for s in scores} | {str(c["asof_date"]) for c in cards}
                    | {h["asof_date"] for h in bt_house}):
        before = spy_days[spy_days < pd.Timestamp(d)]
        if len(before):
            score_dates[d] = before[-1].strftime("%Y-%m-%d")
    new = outcomes(history, holdings, score_dates, {str(o["outcome_id"]): o for o in stored}, now)
    all_out = list({str(o["outcome_id"]): o for o in stored + new}.values())   # revised rows replace old
    live = current_scores(scores, house_rows(cards), source="live", tickers=tickers)
    track = engine_track(live, all_out, day, now) + decision_track(decisions, all_out, day, now)
    for row in track:
        if row["kind"] == "engine_live":
            row["note"] += "; current-version cohorts only; legacy/invalid scores excluded"
    # what tuning may learn from: fully matured pre-lock back-test and live outcomes
    safe_out = tuning_outcomes(all_out, spy_days, day)
    safe_live = tuning_rows(live)
    safe_bt = tuning_rows(current_scores(bt_rows, bt_house, source="backtest", tickers=tickers))
    # Do not count the same engine/date twice when replay and original coexist.
    live_keys = {(r["asof_date"], r["engine"]) for r in safe_live}
    safe_bt = [r for r in safe_bt if (r["asof_date"], r["engine"]) not in live_keys]
    safe_core = tuning_rows(current_scores(scores, house_rows(cards, core=True),
                                           source="live", tickers=tickers))
    tune_live = engine_track(safe_live, safe_out, day, now)
    tune_bt = engine_track(safe_bt, safe_out, day, now, source="backtest")
    result = {"outcomes": new, "track": track, "weights": None,
              "calibration": calibrate([r for r in safe_core + safe_bt if r["engine"] == "house"], safe_out, day, now)}
    if result["calibration"]:
        result["calibration"]["calibration_id"] += POLICY_SUFFIX
    if reweight or pd.Timestamp(day).dayofweek == 0 or not current_learning(
            read_tab(client, "COMBINER_WEIGHTS"), "weights_id"):
        result["weights"] = new_weights(tune_live + tune_bt, day, now)
        result["weights"]["weights_id"] += POLICY_SUFFIX
        result["weights"]["rule"] += "; current-version cohorts only; overlapping replay dates excluded"
    return result


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--date", required=True)
    p.add_argument("--reweight", action="store_true")
    a = p.parse_args(argv)
    from lab.data.history import load_history_cached
    from lab.sheet_writer import SheetsClient, write_rows
    client, history = SheetsClient(), load_history_cached()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = run(a.date, client, history, now, a.reweight)
    if r["outcomes"]:
        write_rows("OUTCOMES", OUTCOME_COLUMNS, r["outcomes"], "outcome_id", client)
    write_rows("ENGINE_TRACK", TRACK_COLUMNS, r["track"], "track_id", client)
    print(f"outcomes added: {len(r['outcomes'])}")
    for t in r["track"]:
        if t["horizon_days"] == 20:
            print(f"{t['who']:<12} n={t['n_forecasts']:<5} corr={t['avg_rank_corr']} hit={t['hit_rate_pct']} {t['note']}")
    if r["calibration"]:
        write_rows("CALIBRATION", CALIBRATION_COLUMNS, [r["calibration"]], "calibration_id", client)
        c = r["calibration"]
        print(f"calibration: usable={c['usable']} test Brier {c['brier_test']} vs coin flip {c['brier_test_coinflip']}")
    if r["weights"]:
        write_rows("COMBINER_WEIGHTS", WEIGHT_COLUMNS, [r["weights"]], "weights_id", client)
        w = r["weights"]
        print(f"new votes: quant {w['quant']} fundamental {w['fundamental']} macro {w['macro']} news {w['news']} "
              f"(evidence share {w['evidence_share']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
