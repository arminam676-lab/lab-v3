"""The one shared output format for every engine: ENGINE_SCORES.

Every engine gives every holding exactly one row per day.
A score is only allowed when the engine actually computed it (status OK).
Anything else (not built yet, no data, error) has an EMPTY score, never a made-up 50.
"""
from __future__ import annotations

from datetime import date

COLUMNS = [
    "row_id",             # asof_date|engine|ticker  (same inputs -> same id, so re-runs never duplicate)
    "asof_date",          # the trading day the score is for (YYYY-MM-DD)
    "ticker",
    "engine",             # quant | fundamental | macro | news
    "engine_version",
    "status",             # OK | RAW | NO_DATA | NOT_BUILT | ERROR
    "raw_score",          # the engine's own 0-100 score (points, model output)
    "prob_beat_spy_20d",  # 0-100: chance the stock beats the S&P 500 over the next 20 trading days
                          # (only for OK; RAW = score computed but not yet turned into a tested probability)
    "horizon_days",
    "reason",             # one line, plain words
    "data_cutoff",        # last date of data the engine used (must not be after asof_date)
    "run_id",
    "created_utc",
]

ENGINES = ["quant", "fundamental", "macro", "news"]
STATUSES = {"OK", "RAW", "NO_DATA", "NOT_BUILT", "ERROR"}
HORIZON_DAYS = 20


def make_row_id(asof_date: str, engine: str, ticker: str) -> str:
    return f"{asof_date}|{engine}|{ticker}"


def validate_rows(rows: list[dict], tickers: list[str], asof_date: str) -> list[str]:
    """Return a list of problems. An empty list means the rows are valid."""
    problems: list[str] = []
    seen: set[str] = set()
    for i, r in enumerate(rows):
        where = f"row {i} ({r.get('engine')}/{r.get('ticker')})"
        missing = [c for c in COLUMNS if c not in r]
        if missing:
            problems.append(f"{where}: missing columns {missing}")
            continue
        if r["row_id"] != make_row_id(r["asof_date"], r["engine"], r["ticker"]):
            problems.append(f"{where}: row_id does not match asof_date|engine|ticker")
        if r["row_id"] in seen:
            problems.append(f"{where}: duplicate row_id")
        seen.add(r["row_id"])
        if r["asof_date"] != asof_date:
            problems.append(f"{where}: asof_date {r['asof_date']} is not {asof_date}")
        if r["engine"] not in ENGINES:
            problems.append(f"{where}: unknown engine")
        if r["status"] not in STATUSES:
            problems.append(f"{where}: unknown status {r['status']}")
        p, raw = r["prob_beat_spy_20d"], r["raw_score"]
        if r["status"] in ("OK", "RAW"):
            if not isinstance(raw, (int, float)) or not 0 <= raw <= 100:
                problems.append(f"{where}: {r['status']} row needs a raw_score from 0 to 100")
            if not str(r["reason"]).strip():
                problems.append(f"{where}: {r['status']} row needs a reason")
            if not r["data_cutoff"]:
                problems.append(f"{where}: {r['status']} row needs a data_cutoff")
            elif date.fromisoformat(r["data_cutoff"]) > date.fromisoformat(asof_date):
                problems.append(f"{where}: data_cutoff is after asof_date (looks into the future)")
        elif raw not in (None, ""):
            problems.append(f"{where}: status {r['status']} must have an empty raw_score")
        if r["status"] == "OK":
            if not isinstance(p, (int, float)) or not 0 <= p <= 100:
                problems.append(f"{where}: OK row needs a score from 0 to 100")
        elif p not in (None, ""):
            problems.append(f"{where}: status {r['status']} must have an empty score")
    expected = {make_row_id(asof_date, e, t) for e in ENGINES for t in tickers}
    absent = expected - seen
    if absent:
        problems.append(f"{len(absent)} holding/engine pairs have no row, e.g. {sorted(absent)[:3]}")
    return problems
