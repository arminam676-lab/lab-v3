"""Daily price history from the Sheet's HISTORY tab, with a quality gate.

HISTORY layout: blocks side by side. Row 1 holds the provider ticker, row 2
the fields; dates are spreadsheet serials (a fractional time is intentional).
Bad bars are quarantined in memory, never repaired or written to the source.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

SHEET_ID = "1gc2JbgAA8K1rLSeurSlKhzizz3kpRO_zx266AsQplC4"
RANGE = "HISTORY!A1:FZ3000"
_EPOCH = date(1899, 12, 30)
FIELDS = ("open", "high", "low", "close", "volume")
LARGE_MOVE = 0.35
QUARANTINED = "quality_quarantined_dates"


def serial_to_date(x) -> date | None:
    try:
        n = float(x)
        if not math.isfinite(n) or n < 1 or isinstance(x, bool):
            return None
        d = _EPOCH + timedelta(days=int(n))
        return d if date(1900, 1, 1) <= d <= date(2100, 12, 31) else None
    except (TypeError, ValueError, OverflowError):
        return None


def fetch_values(token: str | None = None) -> list[list]:
    token = token or os.environ.get("GOOGLE_ACCESS_TOKEN", "")
    if not token:
        raise RuntimeError("no Google login token (GOOGLE_ACCESS_TOKEN)")
    q = urllib.parse.urlencode({"valueRenderOption": "UNFORMATTED_VALUE"})
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{SHEET_ID}/values/{urllib.parse.quote(RANGE)}?{q}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r).get("values", [])


def quarantined(df, day) -> bool:
    """A known bad source bar is not a holiday or an ordinary missing observation."""
    return df is not None and day is not None and str(pd.Timestamp(day).date()) in df.attrs.get(QUARANTINED, ())


def parse_history(values: list[list], issues: list[dict] | None = None) -> dict[str, pd.DataFrame]:
    """Parse validated bars; leave rejected dated bars as NaNs, not forward-filled holidays.

    A declared close-only series remains close-only; missing values in a
    declared OHLCV field invalidate its bar. Identical duplicates get a warning;
    conflicting duplicates are never resolved by choosing the last row.
    """
    issues = issues if issues is not None else []
    def flag(symbol, day, row, kind, detail):
        issues.append({"symbol": symbol, "date": str(day) if day else None,
                       "row": row, "kind": kind, "detail": detail})

    if len(values) < 3:
        flag("HISTORY", None, None, "quarantine", "missing headers or rows")
        return {}
    width = max(len(r) for r in values)
    grid = [list(r) + [""] * (width - len(r)) for r in values]
    names, fields = grid[:2]
    starts = [i for i, v in enumerate(names) if str(v).strip()]
    counts = Counter(str(names[i]).strip() for i in starts)
    out: dict[str, pd.DataFrame] = {}
    for n, start in enumerate(starts):
        symbol = str(names[start]).strip()
        end = starts[n + 1] if n + 1 < len(starts) else width
        labels = [str(fields[j]).strip().lower() for j in range(start, end) if str(fields[j]).strip()]
        cols = {str(fields[j]).strip().lower(): j for j in range(start, end) if str(fields[j]).strip()}
        declared = set(FIELDS) & cols.keys()
        if (counts[symbol] > 1 or len(labels) != len(set(labels)) or "date" not in cols
                or declared not in ({"close"}, set(FIELDS))):
            flag(symbol, None, 1, "quarantine", "ambiguous or incomplete series header")
            continue

        by_day, rejected = {}, set()
        def null_bar():
            return {f: float("nan") for f in FIELDS}

        for i, row in enumerate(grid[2:], start=3):
            if not any(row[j] not in ("", None) for j in cols.values()):
                continue
            d = serial_to_date(row[cols["date"]])
            if d is None:
                flag(symbol, None, i, "quarantine", "invalid date; cannot identify session")
                continue
            bar, problems = null_bar(), []
            for f in FIELDS:
                if f not in cols:
                    continue
                v = row[cols[f]]
                try:
                    x = float(v)
                    good = math.isfinite(x) and not isinstance(v, bool) and (x >= 0 if f == "volume" else x > 0)
                except (TypeError, ValueError, OverflowError):
                    good = False
                if not good:
                    problems.append(f"{f} missing/invalid")
                else:
                    bar[f] = x
            if not problems and {"open", "high", "low", "close"} <= cols.keys():
                if not bar["low"] <= min(bar["open"], bar["close"]) <= max(bar["open"], bar["close"]) <= bar["high"]:
                    problems.append("inconsistent OHLC: open/close outside low-high range")
            if problems:
                flag(symbol, d, i, "quarantine", "; ".join(problems))
                rejected.add(d)
            # Compare normalized values: NaNs in undeclared columns compare equal.
            key = tuple(None if math.isnan(bar[f]) else bar[f] for f in FIELDS)
            if d in by_day:
                if by_day[d][0] != key or d in rejected:
                    flag(symbol, d, i, "quarantine", "conflicting or invalid duplicate date")
                    rejected.add(d)
                else:
                    flag(symbol, d, i, "notice", "identical duplicate; counted once")
            else:
                by_day[d] = (key, bar)
        if not by_day:
            continue
        recs, previous = [], None
        for d, (_, bar) in sorted(by_day.items()):
            if d in rejected:
                bar = null_bar()
                previous = None
            else:
                close = bar["close"]
                if previous and abs(close / previous - 1) >= LARGE_MOVE:
                    flag(symbol, d, None, "review", f"close move {100 * (close / previous - 1):+.1f}%; verify, not discarded")
                previous = close
            recs.append({"date": pd.Timestamp(d), **bar})
        df = pd.DataFrame(recs).set_index("date")
        df.attrs[QUARANTINED] = tuple(str(d) for d in sorted(rejected))
        out[symbol] = df
    return out


def quality_summary(history, issues):
    return {"series": len(history), "dated_bars": sum(len(df) for df in history.values()),
            "quarantined_bars": sum(len(df.attrs.get(QUARANTINED, ())) for df in history.values()),
            "issue_counts": dict(Counter(i["kind"] for i in issues)), "issues": issues}


_CACHE: dict[str, pd.DataFrame] | None = None


def load_history_cached() -> dict[str, pd.DataFrame]:
    """Read and check HISTORY once per run; every engine shares the same copy."""
    global _CACHE
    if _CACHE is None:
        issues = []
        _CACHE = parse_history(fetch_values(), issues)
        summary = quality_summary(_CACHE, issues)
        print("HISTORY quality: " + json.dumps({k: v for k, v in summary.items() if k != "issues"}))
        for item in issues[:30]:
            print("::warning::HISTORY " + json.dumps(item, ensure_ascii=True))
        if len(issues) > 30:
            print(f"::warning::{len(issues)-30} more HISTORY issues; run the read-only audit")
    return _CACHE


def main(argv=None):
    p = argparse.ArgumentParser(description="Read-only HISTORY quality audit")
    p.add_argument("--input", type=Path, help="offline raw HISTORY grid JSON; otherwise read the Sheet")
    a = p.parse_args(argv)
    issues = []
    history = parse_history(json.loads(a.input.read_text()) if a.input else fetch_values(), issues)
    print(json.dumps(quality_summary(history, issues), indent=2))
    return int(any(i["kind"] == "quarantine" for i in issues))


if __name__ == "__main__":
    raise SystemExit(main())
