"""Read-only reconciliation of the approved cohort, broker/Sheet and feeds.

Manual: python -m lab.holdings_audit --sheet
Offline: python -m lab.holdings_audit --input audit_inputs.json
No writes, remapping, portfolio changes or data imports.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from lab.ledger import load_start
from lab.universe import is_non_holding, load_holdings, mapping_errors

OHLCV = {"date", "open", "high", "low", "close", "volume"}
LIVE_COLUMNS = ["eToro ticker", "Google ticker", "units (eToro)", "price (local)", "currency"]


def history_fields(grid: list[list]) -> tuple[dict[str, set[str]], list[str]]:
    if len(grid) < 2 or not grid[0]:
        return {}, ["HISTORY headers missing"]
    names, fields = grid[:2]
    starts = [i for i, value in enumerate(names) if str(value).strip()]
    out, problems = {}, []
    for n, j in enumerate(starts):
        symbol = str(names[j]).strip()
        end = starts[n + 1] if n + 1 < len(starts) else len(fields)
        if symbol in out:
            problems.append(f"Duplicate HISTORY block: {symbol}")
        labels = [str(f).strip().lower() for f in fields[j:end] if str(f).strip()]
        if len(labels) != len(set(labels)):
            problems.append(f"Duplicate HISTORY field: {symbol}")
        out[symbol] = set(labels)
    return out, problems


def audit(holdings, start, live_book, history, broker_symbols=None) -> dict:
    """Mapping/coverage checks only. Real account changes need owner review."""
    errors = mapping_errors(holdings)
    review, limitations = [], {}
    universe = {h["ticker"]: h for h in holdings}
    base = {t for t in start if not is_non_holding(t)}
    for t in sorted(base - universe.keys()):
        errors.append(f"{t}: starting holding not in approved cohort")
    for t in sorted(universe.keys() - base):
        errors.append(f"{t}: approved cohort not in starting holdings")
    live = {}
    if not live_book or live_book[0][:5] != LIVE_COLUMNS:
        errors.append("LIVE_BOOK header mismatch")
    else:
        for row in live_book[1:]:
            if not row or not str(row[0]).strip():
                continue
            t = str(row[0])
            if is_non_holding(t):
                continue
            if t in live:
                errors.append(f"Duplicate LIVE_BOOK ticker: {t}")
            if len(row) < 5:
                errors.append(f"{t}: incomplete LIVE_BOOK mapping")
                continue
            live[t] = (str(row[1] or ""), str(row[4] or ""))
        for t in sorted(universe.keys() & live.keys()):
            h = universe[t]
            if live[t] != (h["price_ticker"], h["currency"]):
                errors.append(f"{t}: LIVE_BOOK price ticker/currency differs from approved mapping")
        for t in sorted(live.keys() - universe.keys()):
            review.append(f"{t}: LIVE_BOOK only; review new holding or alias, do not auto-add")
        for t in sorted(universe.keys() - live.keys()):
            review.append(f"{t}: absent from LIVE_BOOK; review, do not auto-remove")
    feeds, feed_errors = history_fields(history)
    errors.extend(feed_errors)
    for t, h in universe.items():
        src = h["price_ticker"]
        fields = feeds.get(src, set())
        tradeable = start.get(t, {}).get("tradeable", False)
        if not {"date", "close"} <= fields:
            limitations[t] = "no daily close feed"
        elif not OHLCV <= fields:
            limitations[t] = "incomplete OHLCV: " + ", ".join(sorted(OHLCV - fields))
        if tradeable and not OHLCV <= fields:
            errors.append(f"{t}: paper-tradeable but HISTORY has no full OHLCV block")
    for ref in ("SPY", "CURRENCY:GBPUSD"):
        if not {"date", "close"} <= feeds.get(ref, set()):
            errors.append(f"{ref}: required reference feed missing")
    mapped = {h["price_ticker"] for h in holdings if h["price_ticker"]}
    # Other feed blocks can exist, but are not members of the live cohort.
    extras = sorted(set(feeds) - mapped)
    broker = {"status": "not checked"}
    if broker_symbols is not None:
        if any(not isinstance(t, str) or not t.strip() for t in broker_symbols):
            errors.append("Broker snapshot contains an unresolved/blank symbol")
        counts = Counter(t for t in broker_symbols if isinstance(t, str) and t.strip())
        for t, n in counts.items():
            if n != 1:
                errors.append(f"Duplicate broker symbol: {t}")
        actual = {t for t in counts if not is_non_holding(t)}
        new, missing = sorted(actual - universe.keys()), sorted(universe.keys() - actual)
        for t in new:
            review.append(f"{t}: broker only; verify identity before changing cohort")
        for t in missing:
            review.append(f"{t}: no longer in broker snapshot; do not alter frozen cohort")
        broker = {"status": "matches" if not new and not missing else "review",
                  "count": len(actual), "broker_only": new, "cohort_only": missing}
    return {"status": "FAILED" if errors else "REVIEW" if review else "OK",
            "cohort_count": len(universe), "starting_count": len(base), "live_book_count": len(live),
            "broker": broker, "mapping_errors": errors, "review": review,
            "feed_limitations": limitations, "other_history_series_not_live_holdings": extras}


def sheet_inputs(client) -> dict:
    from lab.ledger import complete_snapshots
    from lab.run_books import read_tab
    complete = complete_snapshots(read_tab(client, "ETORO_SNAPSHOT"))
    latest = max((r["date"] for r in complete), default=None)
    symbols = [r["symbol"] for r in complete if r["date"] == latest] if latest else None
    return {"live_book": client.get("LIVE_BOOK!A1:E60"),
            "history": client.get("HISTORY!A1:FZ2"), "broker_symbols": symbols}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--sheet", action="store_true", help="read existing Sheet, never write")
    src.add_argument("--input", type=Path, help="local JSON with live_book/history grids and optional broker_symbols")
    args = p.parse_args(argv)
    if args.sheet:
        from lab.sheet_writer import SheetsClient
        inputs = sheet_inputs(SheetsClient())
    else:
        inputs = json.loads(args.input.read_text())
    result = audit(load_holdings(), load_start(), inputs["live_book"], inputs["history"],
                   inputs.get("broker_symbols"))
    print(json.dumps(result, indent=2))
    return int(result["status"] != "OK")


if __name__ == "__main__":
    raise SystemExit(main())
