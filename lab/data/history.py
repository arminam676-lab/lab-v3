"""Daily price history from the Sheet's HISTORY tab.

HISTORY layout: blocks of columns side by side. Row 1 holds the Google ticker at the start of
each block (e.g. "NVDA", "LON:RR"); row 2 holds the field names (Date, Open, High, Low, Close,
Volume); dates are spreadsheet serial numbers.
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from datetime import date, timedelta

import pandas as pd

SHEET_ID = "1gc2JbgAA8K1rLSeurSlKhzizz3kpRO_zx266AsQplC4"
RANGE = "HISTORY!A1:ZZ"   # 702 columns (~117 holdings of 6), every row
RANGE_COLS = 26 * 27      # A..ZZ
_EPOCH = date(1899, 12, 30)  # spreadsheet day 0


def serial_to_date(x) -> date | None:
    try:
        return _EPOCH + timedelta(days=int(float(x)))
    except (TypeError, ValueError):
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


def parse_history(values: list[list]) -> dict[str, pd.DataFrame]:
    """Turn the raw HISTORY grid into {google_ticker: DataFrame indexed by date}."""
    if len(values) < 3:
        return {}
    width = max(len(r) for r in values)
    if width >= RANGE_COLS:   # the read may have cut off blocks on the right: fail, never drop holdings
        raise RuntimeError(f"HISTORY fills all {RANGE_COLS} columns of {RANGE}; widen RANGE")
    grid = [list(r) + [""] * (width - len(r)) for r in values]
    names, fields = grid[0], grid[1]
    starts = [i for i, v in enumerate(names) if str(v).strip()]
    out: dict[str, pd.DataFrame] = {}
    for n, start in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else width
        cols = {str(fields[j]).strip().lower(): j for j in range(start, end) if str(fields[j]).strip()}
        if "date" not in cols or "close" not in cols:
            continue
        recs = []
        for row in grid[2:]:
            d = serial_to_date(row[cols["date"]])
            if d is None:
                continue
            rec = {"date": pd.Timestamp(d)}
            for f in ("open", "high", "low", "close", "volume"):
                v = row[cols[f]] if f in cols else ""
                rec[f] = float(v) if v not in ("", None) else float("nan")
            recs.append(rec)
        if recs:
            df = pd.DataFrame(recs).dropna(subset=["close"]).drop_duplicates("date", keep="last")
            out[str(names[start]).strip()] = df.set_index("date").sort_index()
    return out


_CACHE: dict[str, pd.DataFrame] | None = None


def load_history_cached() -> dict[str, pd.DataFrame]:
    """Read HISTORY from the Sheet once per run; every engine shares the same copy."""
    global _CACHE
    if _CACHE is None:
        _CACHE = parse_history(fetch_values())
    return _CACHE
