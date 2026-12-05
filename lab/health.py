"""Operational receipts and read-only checks, using the existing RUN_LOG_V3 table.

The existing GitHub daily/orders jobs call this module. A successful process is
not proof that all its engines had data. Audit the original published batches,
not a rerun's local artifacts. Never repair forecasts or write test receipts.
Manual read-only inspection: python -m lab.health --audit --date YYYY-MM-DD
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

COLUMNS = ["log_id", "date", "step", "status", "detail", "github_run_url", "created_utc"]
LONDON = ZoneInfo("Europe/London")
# Explicit, known data limitations in the current lab. Do not exempt other names.
KNOWN_UNAVAILABLE = {"IGLN.L", "ETH", "ANT"}
GOOD = {"OK", "RAW"}


def make_row(step: str, status: str, day: str, detail: str, url: str, now: str,
             run_key: str = "") -> dict:
    return {"log_id": f"{day}|{step}" + (f"|{run_key}" if run_key else ""),
            "date": day, "step": step,
            "status": {"success": "OK", "partial": "PARTIAL"}.get(status, "FAILED"),
            "detail": detail or ("" if status == "success" else f"job ended: {status}"),
            "github_run_url": url, "created_utc": now}


def _rows(client, tab, columns, last_col):
    from lab.news_receipts import rows_from_grid
    return rows_from_grid(client.get(f"{tab}!A:{last_col}"), columns, tab)


def _on_day(rows, day, key, id_key):
    # Include inconsistent ID/date rows, rather than hiding them from validation.
    return [r for r in rows if str(r.get(key)) == day
            or str(r.get(id_key, "")).startswith(day + "|")]


def inspect_daily(client, day: str, tickers: set[str]) -> tuple[str, dict]:
    """Return health of the actual immutable score/card publication for a day."""
    from lab.combiner import CARD_COLUMNS
    from lab.news_receipts import utc_time
    from lab.schema import COLUMNS as SCORE_COLUMNS, ENGINES, make_row_id, validate_rows
    scores = _on_day(_rows(client, "ENGINE_SCORES", SCORE_COLUMNS, "M"), day, "asof_date", "row_id")
    cards = _on_day(_rows(client, "CARDS", CARD_COLUMNS, "U"), day, "asof_date", "card_id")
    expected = {make_row_id(day, e, t) for e in ENGINES for t in tickers}
    expected_cards = {f"{day}|{t}" for t in tickers}
    failures, warnings = [], []
    if len(scores) != len(expected) or {str(r["row_id"]) for r in scores} != expected:
        failures.append("missing, unexpected or duplicate score rows")
    if len(cards) != len(expected_cards) or {str(r["card_id"]) for r in cards} != expected_cards:
        failures.append("missing, unexpected or duplicate cards")
    if any(r["asof_date"] != day or r["card_id"] != f"{day}|{r['ticker']}" for r in cards):
        failures.append("card ID/date mismatch")
    runs = {str(r["run_id"] or "").strip() for r in scores + cards}
    if len(runs) != 1 or "" in runs:
        failures.append("score/card run IDs missing or mixed")
    deadline = datetime.combine(date.fromisoformat(day), time(8, 7), LONDON)
    for row in scores + cards:
        created = utc_time(row.get("created_utc"))
        if created is None or created.astimezone(LONDON).date().isoformat() != day or created >= deadline:
            failures.append("original forecast timestamps absent, late or on another date")
            break
    try:
        problems = validate_rows(scores, sorted(tickers), day)
        if problems:
            failures.append(f"{len(problems)} invalid score rows or schema violations")
    except (TypeError, ValueError):
        failures.append("invalid score value or date")
    # All scored rows must be strictly earlier than forecast date.
    if any(r["status"] in GOOD and str(r["data_cutoff"]) >= day for r in scores):
        failures.append("score uses same-day or future cutoff")

    coverage = {}
    for e in ENGINES:
        rows = [r for r in scores if r["engine"] == e]
        counts = Counter(r["status"] for r in rows)
        missing = sorted(r["ticker"] for r in rows if r["status"] not in GOOD)
        coverage[e] = {"scored": counts["OK"] + counts["RAW"], "no_data": counts["NO_DATA"],
                       "error": counts["ERROR"], "not_built": counts["NOT_BUILT"],
                       "unscored": missing}
        if counts["ERROR"] or counts["NOT_BUILT"]:
            warnings.append(f"{e}: {counts['ERROR']} errors, {counts['NOT_BUILT']} not built")
        if e == "news":
            # A completed search with no eligible articles is a valid handoff.
            # Missing or bad receipts/forms are not the same as quiet news.
            bad_news = [r for r in rows if r["status"] == "NO_DATA"
                        and not str(r["reason"]).startswith("news reader completed ")]
            if bad_news:
                warnings.append("news: incomplete handoff or invalid forms")
        else:
            if coverage[e]["scored"] < 3:
                warnings.append(f"{e}: fewer than three scores, cannot form ranks")
            unknown = sorted(set(missing) - KNOWN_UNAVAILABLE)
            if unknown:
                warnings.append(f"{e}: unexpected missing coverage: {', '.join(unknown)}")
    detail = {"expected_scores": len(expected), "actual_scores": len(scores),
              "expected_cards": len(expected_cards), "actual_cards": len(cards),
              "forecast_run_id": next(iter(runs)) if len(runs) == 1 else None,
              "coverage": coverage, "problems": failures, "warnings": warnings}
    return ("FAILED" if failures else "PARTIAL" if warnings else "OK"), detail


def inspect_weekly(client, day):
    from lab.report_card import REPORT_COLUMNS, HORIZONS
    from lab.schema import ENGINES
    rows = _on_day(_rows(client, "ENGINE_REPORT", REPORT_COLUMNS, "P"), day, "date", "report_id")
    expected = {f"{day}|{who}|{src}|{h}" for who in ENGINES + ["house"]
                for src in ("live", "backtest") for h in HORIZONS}
    if not rows:
        return "MISSING", "no report rows"
    if len(rows) != len(expected) or {r["report_id"] for r in rows} != expected:
        return "PARTIAL", f"{len(rows)}/{len(expected)} report rows; check IDs"
    return "OK", f"{len(rows)} report rows (verdicts may still lack mature evidence)"


def audit_day(client, day: str, tickers: set[str], now: datetime, market_open: bool) -> dict:
    """Read-only: distinguish expected, pending, missing, degraded and verified outputs."""
    from lab.news_receipts import completion, utc_time
    d = date.fromisoformat(day)
    logs = _rows(client, "RUN_LOG_V3", COLUMNS, "G")

    def due(hour, minute, tz):
        return now >= datetime.combine(d, time(hour, minute), tz)

    def receipt(step, late):
        matches = [(utc_time(r["created_utc"]), r) for r in logs
                   if r["step"] == step and r["date"] == day]
        matches = [(t, r) for t, r in matches if t is not None and t <= now]
        if not matches:
            return {"status": "MISSING" if late else "PENDING", "detail": "no completion receipt"}
        t = max(t for t, _ in matches)
        latest = [r for at, r in matches if at == t]
        if len(latest) != 1:
            return {"status": "PARTIAL", "detail": "ambiguous latest completion receipts"}
        r = latest[0]
        return {k: r[k] for k in ("status", "detail", "created_utc", "github_run_url")}

    out = {"date": day}
    if d.weekday() < 5:
        news, why = completion(logs, d, tickers, now)
        news_status = "OK" if news else "PENDING"
        if not news and "missing" not in why:
            news_status = "PARTIAL"
        elif not news and due(8, 7, LONDON):
            news_status = "MISSING"
        out["news_reader"] = {"status": news_status,
                              "detail": "complete receipt; source search not independently proven" if news else why}
        out["daily"] = receipt("daily", due(8, 7, LONDON))
        out["orders"] = receipt("orders", due(8, 55, timezone.utc))
        # Weekday market closures should have logged a deliberate skip.
        if not market_open:
            out["daily"]["market"] = "CLOSED"
            out["orders"]["market"] = "CLOSED"
        elif due(8, 7, LONDON) or out["daily"]["status"] not in ("PENDING", "MISSING"):
            try:
                status, detail = inspect_daily(client, day, tickers)
            except Exception as exc:
                status, detail = "FAILED", {"problems": [f"published batch could not be verified: {type(exc).__name__}"]}
            out["daily"]["published_status"] = status
            out["daily"]["published_detail"] = detail
    else:
        for step in ("news_reader", "daily", "orders"):
            out[step] = {"status": "NOT_SCHEDULED"}
    if d.weekday() == 5:
        status, detail = inspect_weekly(client, day)
        if status == "MISSING" and not due(8, 45, timezone.utc):
            status = "PENDING"
        out["weekly_report"] = {"status": status, "detail": detail}
    else:
        out["weekly_report"] = {"status": "NOT_SCHEDULED"}
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--step")
    p.add_argument("--status")
    p.add_argument("--date", required=True)
    p.add_argument("--detail", default="")
    p.add_argument("--audit", action="store_true", help="read-only day check; never writes")
    a = p.parse_args(argv)
    from lab.sheet_writer import SheetsClient, write_rows
    from lab.universe import load_holdings
    client = SheetsClient()
    now = datetime.now(timezone.utc)
    tickers = {h["ticker"] for h in load_holdings()}
    if a.audit:
        from lab.market_calendar import us_open
        print(json.dumps(audit_day(client, a.date, tickers, now, us_open(a.date)), indent=2))
        return 0
    if not a.step or not a.status:
        p.error("--step and --status required for recording")
    url = f"{os.environ.get('GITHUB_SERVER_URL', '')}/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    run_key = f"{run_id}|{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}" if run_id else ""
    status, detail = a.status, a.detail
    if a.step == "daily" and status == "success" and "MARKET_CLOSED" not in detail:
        try:
            measured, evidence = inspect_daily(client, a.date, tickers)
            status = {"OK": "success", "PARTIAL": "partial", "FAILED": "failure"}[measured]
            # Informational only: do not change the published batch's measured status.
            from lab.event_calendar import upcoming
            evidence["event_calendar"] = upcoming(a.date, tickers)
            detail = json.dumps(evidence, separators=(",", ":"))
        except Exception as exc:
            status, detail = "failure", f"published batch could not be verified: {type(exc).__name__}"
    row = make_row(a.step, status, a.date, detail, url, now.strftime("%Y-%m-%dT%H:%M:%SZ"), run_key)
    write_rows("RUN_LOG_V3", COLUMNS, [row], "log_id", client)
    print(f"RUN_LOG_V3: {a.step} {row['status']}: {row['detail']}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"### Lab health: {a.step} — {row['status']}\n\n{row['detail']}\n")
    if row["status"] == "PARTIAL":
        print("::warning::Lab output is incomplete; check RUN_LOG_V3 coverage")
    # Make bad/missing publication visible in Actions even if previous steps succeeded.
    return 1 if row["status"] == "FAILED" else 0


if __name__ == "__main__":
    sys.exit(main())
