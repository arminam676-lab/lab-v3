"""Daily learning step (runs before the engines each weekday morning).

  python -m lab.run_learning --date YYYY-MM-DD [--reweight]

1. Adds newly matured 5- and 20-day outcomes to OUTCOMES.
2. Writes today's track records (each engine, the house score, PM_A, PM_B, CIO) to ENGINE_TRACK.
3. On Mondays (or with --reweight) writes new engine votes to COMBINER_WEIGHTS; the combiner
   uses the newest row. No evidence yet -> equal votes.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

import pandas as pd

from lab.run_books import read_tab
from lab.scoring import (OUTCOME_COLUMNS, TRACK_COLUMNS, WEIGHT_COLUMNS, decision_track, engine_track,
                         new_weights, outcomes)
from lab.universe import load_holdings


def house_rows(cards: list[dict]) -> list[dict]:
    return [{"asof_date": str(c["asof_date"]), "engine": "house", "ticker": c["ticker"],
             "status": "RAW" if c.get("house_score") not in ("", None) else "NO_DATA",
             "raw_score": c.get("house_score"), "prob_beat_spy_20d": None} for c in cards]


def run(day: str, client, history, now: str, reweight: bool) -> dict:
    holdings = load_holdings()
    scores = [dict(s, asof_date=str(s["asof_date"])) for s in read_tab(client, "ENGINE_SCORES")]
    cards = read_tab(client, "CARDS")
    decisions = read_tab(client, "DECISIONS")
    stored = read_tab(client, "OUTCOMES")
    spy_days = history["SPY"].index
    score_dates = {}
    for d in sorted({s["asof_date"] for s in scores} | {str(c["asof_date"]) for c in cards}):
        before = spy_days[spy_days < pd.Timestamp(d)]
        if len(before):
            score_dates[d] = before[-1].strftime("%Y-%m-%d")
    new = outcomes(history, holdings, score_dates, {str(o["outcome_id"]) for o in stored}, now)
    all_out = stored + new
    track = engine_track(scores + house_rows(cards), all_out, day, now) + decision_track(decisions, all_out, day, now)
    backtest = [t for t in read_tab(client, "ENGINE_TRACK") if t.get("kind") == "engine_backtest"]
    latest_bt = {}
    for t in backtest:                                   # newest back-test record per engine and horizon
        latest_bt[(t["who"], int(t["horizon_days"]))] = t
    result = {"outcomes": new, "track": track, "weights": None}
    if reweight or pd.Timestamp(day).dayofweek == 0 or not read_tab(client, "COMBINER_WEIGHTS"):
        result["weights"] = new_weights(track + list(latest_bt.values()), day, now)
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
    if r["weights"]:
        write_rows("COMBINER_WEIGHTS", WEIGHT_COLUMNS, [r["weights"]], "weights_id", client)
        w = r["weights"]
        print(f"new votes: quant {w['quant']} fundamental {w['fundamental']} macro {w['macro']} news {w['news']} "
              f"(evidence share {w['evidence_share']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
