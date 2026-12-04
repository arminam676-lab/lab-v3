"""Check that every data connection works. Prints OK/FAIL only; never prints keys.

Reads: FRED (one series), Alpha Vantage (one call of the 25 a day), the lab Sheet (HISTORY header).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request

SHEET_ID = "1gc2JbgAA8K1rLSeurSlKhzizz3kpRO_zx266AsQplC4"


def _get_json(url: str, headers: dict | None = None) -> dict:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def check_fred() -> str:
    key = os.environ.get("FRED_API_KEY", "")
    if not key:
        return "FAIL: FRED_API_KEY secret is missing"
    q = urllib.parse.urlencode({"series_id": "DGS10", "api_key": key, "file_type": "json",
                                "sort_order": "desc", "limit": 1})
    d = _get_json(f"https://api.stlouisfed.org/fred/series/observations?{q}")
    obs = d.get("observations") or []
    return f"OK: latest US 10-year yield {obs[0]['value']}% on {obs[0]['date']}" if obs else "FAIL: no data"


def check_alpha_vantage() -> str:
    key = os.environ.get("ALPHAVANTAGE_API_KEY", "")
    if not key:
        return "FAIL: ALPHAVANTAGE_API_KEY secret is missing"
    q = urllib.parse.urlencode({"function": "EARNINGS", "symbol": "MSFT", "apikey": key})
    d = _get_json(f"https://www.alphavantage.co/query?{q}")
    if "quarterlyEarnings" in d:
        return f"OK: MSFT has {len(d['quarterlyEarnings'])} quarters of earnings history"
    msg = d.get("Information") or d.get("Note") or ""
    if "rate limit" in msg.lower():
        return "LIMIT: key recognised, but today's 25 calls are already used; resets daily"
    return "FAIL: " + (d.get("Note") or d.get("Information") or d.get("Error Message") or "unexpected reply")[:120]


def check_sheet() -> str:
    token = os.environ.get("GOOGLE_ACCESS_TOKEN", "")
    if not token:
        return "FAIL: no Google login token"
    rng = urllib.parse.quote("HISTORY!A1:E3")
    d = _get_json(f"https://sheets.googleapis.com/v4/spreadsheets/{SHEET_ID}/values/{rng}",
                  {"Authorization": f"Bearer {token}"})
    vals = d.get("values") or []
    return f"OK: read {len(vals)} rows from HISTORY" if vals else "FAIL: HISTORY came back empty"


def main() -> int:
    failed = False
    for name, fn in [("FRED", check_fred), ("Alpha Vantage", check_alpha_vantage), ("Google Sheet", check_sheet)]:
        try:
            result = fn()
        except Exception as exc:
            result = f"FAIL: {type(exc).__name__}: {str(exc)[:120]}"
        failed |= result.startswith("FAIL")
        print(f"{name}: {result}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
