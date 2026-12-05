"""Run every engine for one day and write ENGINE_SCORES.

Usage: python -m lab.run_daily --date 2026-12-04
If any engine crashes, its rows become ERROR rows; the others still run.
If the finished table fails the checks, nothing is written.
Running the same date again replaces that day's file, so there are never duplicates.
"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

from lab.engines import ALL_ENGINES
from lab.learning.apply import CALIB_DIR, apply_calibrations, load_calibrations
from lab.schema import COLUMNS, validate_rows
from lab.universe import load_holdings

OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "engine_scores"


def run(asof_date: str, out_dir: Path = OUT_DIR, holdings: list[dict] | None = None,
        calib_dir: Path = CALIB_DIR) -> Path:
    holdings = holdings if holdings is not None else load_holdings()
    tickers = [h["ticker"] for h in holdings]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_id = f"RUN-{asof_date}-{now}"
    rows: list[dict] = []
    for engine_cls in ALL_ENGINES:
        engine = engine_cls()
        try:
            engine_rows = engine.score(asof_date, holdings)
        except Exception as exc:  # one broken engine must not stop the others
            engine_rows = [engine.row(asof_date, t, "ERROR", reason=f"{type(exc).__name__}: {exc}"[:200])
                           for t in tickers]
        rows.extend(engine_rows)
    # RAW points -> tested probability, only for engines with a reviewed back-test file (none yet)
    rows = apply_calibrations(rows, load_calibrations(calib_dir))
    for r in rows:
        r["run_id"] = run_id
        r["created_utc"] = now
    problems = validate_rows(rows, tickers, asof_date)
    if problems:
        raise SystemExit("ENGINE_SCORES failed checks, nothing written:\n- " + "\n- ".join(problems))
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{asof_date}.csv"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r[k] is None else r[k]) for k in COLUMNS})
    return path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--date", required=True, help="trading day, YYYY-MM-DD")
    args = p.parse_args(argv)
    path = run(args.date)
    print(f"wrote {path}")
    # Combine step: a separate table. ENGINE_SCORES is already safely written, so a problem here
    # only prints a warning and never blocks or changes the engine scores.
    try:
        from lab import combine
        rows = list(csv.DictReader(open(path, newline="")))
        cpath = combine.write(combine.combine(args.date, rows, load_holdings(), load_calibrations()), args.date)
        print(f"wrote {cpath}")
    except Exception as exc:
        print(f"WARNING combine step skipped: {type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
