"""Run every engine for one day and write ENGINE_SCORES.

Usage: python -m lab.run_daily --date 2026-12-04
If any engine crashes, its rows become ERROR rows; the others still run.
If the finished table fails the checks, nothing is written.
Live forecasts are immutable; every local rerun has separate output files.
"""
from __future__ import annotations

import argparse
import os
import csv
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from lab.combiner import CARD_COLUMNS, build_cards
from lab.engines import ALL_ENGINES
from lab.schema import COLUMNS, validate_rows
from lab.universe import load_holdings

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "engine_scores"


def run(asof_date: str, out_dir: Path = OUT_DIR, holdings: list[dict] | None = None,
        to_sheet: bool = False) -> Path:
    holdings = holdings if holdings is not None else load_holdings()
    tickers = [h["ticker"] for h in holdings]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_id = f"RUN-{asof_date}-{now}-{uuid4().hex[:12]}"
    rows: list[dict] = []
    for engine_cls in ALL_ENGINES:
        engine = engine_cls()
        try:
            engine_rows = engine.score(asof_date, holdings)
        except Exception as exc:  # one broken engine must not stop the others
            engine_rows = [engine.row(asof_date, t, "ERROR", reason=f"{type(exc).__name__}: {exc}"[:200])
                           for t in tickers]
        rows.extend(engine_rows)
    for r in rows:
        r["run_id"] = run_id
        r["created_utc"] = now
    problems = validate_rows(rows, tickers, asof_date)
    if problems:
        raise SystemExit("ENGINE_SCORES failed checks, nothing written:\n- " + "\n- ".join(problems))
    out_dir = out_dir / run_id.replace(":", "")
    out_dir.mkdir(parents=True, exist_ok=False)
    path = out_dir / f"{asof_date}.csv"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r[k] is None else r[k]) for k in COLUMNS})
    history = None
    try:
        from lab.data.history import load_history_cached
        history = load_history_cached() if to_sheet else None
    except Exception as exc:
        print(f"risk level skipped: price history unavailable ({type(exc).__name__})")
    weights, calibration = None, None
    if to_sheet:   # engine votes from the learning step (newest COMBINER_WEIGHTS row), else equal
        try:
            from lab.run_books import read_tab
            from lab.sheet_writer import SheetsClient
            from lab.earnings_policy import current_learning
            w = current_learning(read_tab(SheetsClient(), "COMBINER_WEIGHTS"), "weights_id")
            if w:
                last = w[-1]
                weights = {e: float(last[e]) for e in ("quant", "fundamental", "macro", "news")}
                print(f"engine votes from COMBINER_WEIGHTS {last['date']}: {weights}")
            cal = current_learning(read_tab(SheetsClient(), "CALIBRATION"), "calibration_id")
            if cal:
                calibration = cal[-1]
                print(f"calibration {calibration['date']}: usable={calibration['usable']}")
        except Exception as exc:
            print(f"engine votes: using the equal votes in config ({type(exc).__name__})")
    cards = build_cards(rows, holdings, asof_date, run_id, now, history=history, weights=weights,
                        calibration=calibration)
    with open(out_dir / f"{asof_date}_cards.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CARD_COLUMNS)
        w.writeheader()
        for c in cards:
            w.writerow({k: ("" if c[k] is None else c[k]) for k in CARD_COLUMNS})
    if to_sheet:
        from lab.sheet_writer import publish_forecasts
        require_live_window(asof_date, datetime.now(timezone.utc))
        result = publish_forecasts(rows, cards)
        print(f"ENGINE_SCORES + CARDS: {result['added']} new rows, "
              f"{result['preserved']} original rows preserved, read back OK")
    return path


def require_live_window(day: str, now: datetime) -> None:
    """Reject backdated/future/late live forecasts. The committee reads at 08:07 London."""
    from datetime import time
    london = now.astimezone(ZoneInfo("Europe/London"))
    late_ok = os.environ.get("LAB_ALLOW_LATE") == "1"
    if late_ok and day == london.date().isoformat() and london.time() >= time(8, 7):
        print("WARNING: LATE RUN allowed by hand (LAB_ALLOW_LATE). Forecasts made after 08:07 London with "
              "hindsight; the daily health row will say FAILED: late timestamps.")
    elif day != london.date().isoformat() or london.time() >= time(8, 7):
        raise RuntimeError("live forecasts must be published on their own date before 08:07 London; "
                           "use local research artifacts for reruns")
    from lab.market_calendar import us_open
    if not us_open(day):
        raise RuntimeError("New York closed; no live forecast")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--date", required=True, help="trading day, YYYY-MM-DD")
    p.add_argument("--sheet", action="store_true", help="also write the rows to the Sheet's ENGINE_SCORES tab")
    args = p.parse_args(argv)
    if args.sheet:
        require_live_window(args.date, datetime.now(timezone.utc))
    path = run(args.date, to_sheet=args.sheet)
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
