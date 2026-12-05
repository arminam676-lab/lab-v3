"""Validate the news reader's handoff using the existing RUN_LOG_V3 table.

A receipt is a self-reported, machine-checked completion record, not independent
proof of source searches. Missing/partial/late receipts never authorize scoring.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.parse import urlparse

LONDON = ZoneInfo("Europe/London")
STEP = "news_reader"
RUN_ID = re.compile(r"NEWS-\d{8}-\d{4}")
FORM_COLUMNS = ["form_id", "published_utc", "ticker", "headline", "source_url",
                "event_type", "direction", "magnitude", "novelty", "already_priced",
                "confidence", "one_line_why", "agent_run_id", "filled_utc"]


def utc_time(value) -> datetime | None:
    """Reject missing timezone or date-only values rather than guessing midnight."""
    try:
        s = str(value).strip()
        if "T" not in s and " " not in s:
            return None
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None
    except (TypeError, ValueError):
        return None


def rows_from_grid(grid: list[list], columns: list[str], tab: str) -> list[dict]:
    if not grid or list(grid[0]) != columns:
        raise RuntimeError(f"{tab} header mismatch")
    return [dict(zip(columns, list(r) + [""] * (len(columns) - len(r))))
            for r in grid[1:] if any(v != "" for v in r)]


def completion(logs: list[dict], day: date, tickers: set[str],
               now: datetime) -> tuple[dict | None, str]:
    """Find the most recent auditable receipt available before the forecast deadline."""
    end = min(now, datetime.combine(day, time(8, 7), LONDON))
    todays = [r for r in logs if r.get("step") == STEP and r.get("date") == day.isoformat()]
    if not todays:
        return None, "news reader receipt missing"
    timed = [(utc_time(r.get("created_utc")), r) for r in todays]
    available = [(t, r) for t, r in timed if t is not None and t <= end
                 and t.astimezone(LONDON).date() == day]
    if not available:
        return None, "news reader receipt late or invalid"
    newest_time = max(t for t, _ in available)
    latest = [r for t, r in available if t == newest_time]
    if len(latest) != 1:
        return None, "news reader receipt ambiguous"
    row = latest[0]
    if row.get("status") != "OK":
        status = row.get("status")
        return None, "news reader " + (status.lower() if status in ("PARTIAL", "FAILED") else "invalid status")
    try:
        detail = json.loads(row["detail"])
        run = detail["run_id"]
        started = datetime.strptime(run, "NEWS-%Y%m%d-%H%M").replace(tzinfo=timezone.utc)
        searched = detail["searched_tickers"]
        added = detail["rows_added"]
        start = utc_time(detail["window_start_utc"])
        finish = utc_time(detail["window_end_utc"])
        if (not isinstance(run, str) or RUN_ID.fullmatch(run) is None
                or row.get("log_id") != f"{day.isoformat()}|{STEP}|{run}"
                or started.astimezone(LONDON).date() != day or started > newest_time
                or not isinstance(searched, list) or not all(isinstance(t, str) for t in searched)
                or len(searched) != len(tickers) or set(searched) != tickers
                or type(added) is not int or added < 0
                or start is None or finish is None
                or not start < finish <= newest_time
                or finish < datetime.combine(day, time.min, timezone.utc)
                or finish - start < timedelta(hours=96 if day.weekday() == 0 else 48)):
            return None, "news reader receipt incomplete or invalid"
    except (KeyError, TypeError, ValueError):
        return None, "news reader receipt malformed"
    return {"run_id": run, "rows_added": added, "completed": newest_time}, ""


def form_available(form: dict, completed: datetime) -> bool:
    """A form must already have been written, with an explicit public timestamp."""
    published = utc_time(form.get("published_utc"))
    filled = utc_time(form.get("filled_utc"))
    try:
        source = urlparse(str(form.get("source_url", "")))
    except ValueError:
        return False
    return bool(published and filled and published <= filled <= completed
                and isinstance(form.get("agent_run_id"), str)
                and RUN_ID.fullmatch(form["agent_run_id"])
                and form.get("form_id") and source.scheme in ("https", "http") and source.netloc)
