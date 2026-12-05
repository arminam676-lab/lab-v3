"""Manually sourced event context. Never a model input or a trading signal."""
from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlparse

from lab.universe import load_holdings

PATH = Path(__file__).resolve().parent.parent / "config" / "event_calendar.json"
BANKS = {"FED", "BOE", "ECB"}
KINDS = {"RATE_DECISION", "EARNINGS", "EX_DIVIDEND"}
STATUSES = {"ANNOUNCED", "TENTATIVE"}
FIELDS = {"date", "subject", "kind", "label", "status", "source_url"}
MAX_AGE_DAYS = 7
WINDOW_DAYS = 14
COVERAGE = "PARTIAL: unlisted events and holdings are unknown, not event-free."


def _day(value: str) -> date:
    result = date.fromisoformat(value)
    if result.isoformat() != value:
        raise ValueError("Dates must use YYYY-MM-DD")
    return result


def upcoming(day: str, tickers: set[str], path: Path = PATH) -> dict:
    """Calendar-day window [day, day+14), with explicit freshness and coverage.

    An unusable calendar does not change the engine health status. Never use a
    snapshot checked after the requested date, even for a historical inspection.
    """
    base = {"coverage": COVERAGE, "events": []}
    try:
        today = _day(day)
        data = json.loads(path.read_text(encoding="utf-8"))
        checked = _day(data["checked_on"])
        if checked > today:
            return {**base, "freshness": "UNAVAILABLE",
                    "note": "Snapshot was checked after the requested date."}
        seen, rows = set(), []
        for row in data["events"]:
            if (set(row) != FIELDS or any(not isinstance(v, str) or not v.strip()
                                          for v in row.values())):
                raise ValueError("Invalid event fields")
            event_day = _day(row["date"])
            kind, subject = row["kind"], row["subject"]
            if kind not in KINDS or row["status"] not in STATUSES:
                raise ValueError("Invalid event kind or status")
            if (subject in BANKS) != (kind == "RATE_DECISION"):
                raise ValueError("Rate decisions must use a central-bank subject")
            url = urlparse(row["source_url"])
            if url.scheme != "https" or not url.netloc:
                raise ValueError("An official HTTPS source is required")
            key = (row["date"], subject, kind)
            if key in seen:
                raise ValueError("Duplicate event")
            seen.add(key)
            # Non-holding corporate entries are not shown; the calendar never
            # changes the approved scoring universe.
            if (subject in BANKS or subject in tickers) and today <= event_day < today + timedelta(days=WINDOW_DAYS):
                rows.append(row)
        rows.sort(key=lambda r: (r["date"], r["subject"], r["kind"]))
        freshness = "STALE" if (today - checked).days > MAX_AGE_DAYS else "CURRENT"
        return {**base, "freshness": freshness, "checked_on": checked.isoformat(),
                "window_start": today.isoformat(),
                "window_end_exclusive": (today + timedelta(days=WINDOW_DAYS)).isoformat(),
                "events": rows}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {**base, "freshness": "UNAVAILABLE",
                "note": "Missing or invalid calendar; check the source file manually."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True)
    args = parser.parse_args()
    print(json.dumps(upcoming(args.date, {h["ticker"] for h in load_holdings()}),
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
