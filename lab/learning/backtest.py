"""Back-test: replay the engines on past days, then check them against what really happened.

Usage (needs the same logins as the daily run):
    python -m lab.learning.backtest --start 2025-06-02 --end 2026-11-03 --every 5
Writes to outputs/backtest/:
    scores.csv       every replayed ENGINE_SCORES row + beat / excess_20d / known_date + prob_wf
    report.csv       one line per engine: rows checked, Brier score, skill, AUC, READY or NOT READY
    reliability.csv  "said 60-80%, really happened X%" tables
    calibration/<engine>.json  only for READY engines; review, then copy into config/calibration/
Each engine only sees data up to the day before each replayed day (the engines enforce this).
The news engine is left out by default: there are no news forms for past days.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from lab.learning.calibration import build_calibration, reliability, report, walk_forward
from lab.learning.outcomes import SPY, add_outcomes, usd_closes
from lab.universe import load_holdings

OUT_DIR = Path(__file__).resolve().parent.parent.parent / "outputs" / "backtest"


def make_engines(names: list[str], history):
    from lab.engines import FundamentalEngine, MacroEngine, NewsEngine, QuantEngine
    made = {"quant": lambda: QuantEngine(history=history), "macro": lambda: MacroEngine(history=history),
            "fundamental": lambda: FundamentalEngine(), "news": lambda: NewsEngine()}
    unknown = set(names) - set(made)
    if unknown:
        raise SystemExit(f"unknown engine(s): {sorted(unknown)}")
    return [made[n]() for n in names]


def replay_days(history, start: str, end: str, every: int) -> list[str]:
    cal = history[SPY].index
    days = cal[(cal >= pd.Timestamp(start)) & (cal <= pd.Timestamp(end))]
    return [d.strftime("%Y-%m-%d") for d in days[::every]]


def replay(engines, days: list[str], holdings: list[dict]) -> pd.DataFrame:
    rows = []
    for n, day in enumerate(days, 1):
        for e in engines:
            try:
                rows.extend(e.score(day, holdings))
            except Exception as exc:  # one bad day must not stop the replay
                print(f"  {day} {e.name}: {type(exc).__name__}: {str(exc)[:120]}")
        print(f"replayed {day} ({n}/{len(days)})", flush=True)
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["raw_score"] = pd.to_numeric(df["raw_score"], errors="coerce")
    return df


def evaluate(scores: pd.DataFrame, history, holdings: list[dict]):
    """Add outcomes, walk-forward probabilities, and build the two summary tables."""
    with_outcomes = add_outcomes(scores, usd_closes(history, holdings))
    wf = walk_forward(with_outcomes)
    return wf, report(wf), reliability(wf)


def save_calibrations(wf: pd.DataFrame, rep: pd.DataFrame, out_dir: Path) -> list[str]:
    """Write calibration/<engine>.json for each READY engine. Returns the engines saved."""
    saved = []
    for line in rep.to_dict("records"):
        cal = build_calibration(wf, line)
        if cal is None:
            continue
        (out_dir / "calibration").mkdir(parents=True, exist_ok=True)
        (out_dir / "calibration" / f"{line['engine']}.json").write_text(json.dumps(cal, indent=1))
        saved.append(line["engine"])
    return saved


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--every", type=int, default=5, help="replay every Nth trading day (default 5)")
    p.add_argument("--engines", default="quant,macro,fundamental")
    a = p.parse_args(argv)
    from lab.data.history import load_history_cached
    history, holdings = load_history_cached(), load_holdings()
    days = replay_days(history, a.start, a.end, a.every)
    scores = replay(make_engines(a.engines.split(","), history), days, holdings)
    if scores.empty:
        raise SystemExit("no rows replayed")
    wf, rep, rel = evaluate(scores, history, holdings)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    wf.to_csv(OUT_DIR / "scores.csv", index=False)
    rep.to_csv(OUT_DIR / "report.csv", index=False)
    rel.to_csv(OUT_DIR / "reliability.csv", index=False)
    saved = save_calibrations(wf, rep, OUT_DIR)
    print(rep.to_string(index=False))
    print(f"calibration files saved for: {', '.join(saved) or 'no engine (none READY)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
