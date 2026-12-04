"""The list of stocks to score. For now a file copied from LIVE_BOOK; later read live from the Sheet."""
from __future__ import annotations

import csv
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config" / "holdings.csv"


def load_holdings(path: Path = DEFAULT_PATH) -> list[dict]:
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    tickers = [r["ticker"] for r in rows]
    if len(tickers) != len(set(tickers)):
        raise ValueError("holdings.csv has a duplicate ticker")
    return rows
