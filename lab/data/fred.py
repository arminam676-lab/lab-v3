"""Daily macro series from FRED (free; needs FRED_API_KEY)."""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

import pandas as pd

SERIES = {
    "VIXCLS": "market fear (VIX)",
    "DGS10": "US 10-year yield",
    "DCOILBRENTEU": "oil (Brent)",
    "DTWEXBGS": "the dollar",
    "BAMLH0A0HYM2": "credit stress (high-yield spread)",
}


def fetch_series(series_id: str, start: str, end: str, key: str | None = None) -> pd.Series:
    key = key or os.environ.get("FRED_API_KEY", "")
    if not key:
        raise RuntimeError("FRED_API_KEY missing")
    q = urllib.parse.urlencode({"series_id": series_id, "api_key": key, "file_type": "json",
                                "observation_start": start, "observation_end": end})
    with urllib.request.urlopen(f"https://api.stlouisfed.org/fred/series/observations?{q}", timeout=60) as r:
        obs = json.load(r)["observations"]
    s = pd.Series({pd.Timestamp(o["date"]): float(o["value"]) for o in obs if o["value"] not in (".", "")},
                  name=series_id, dtype="float64")
    return s.sort_index()
