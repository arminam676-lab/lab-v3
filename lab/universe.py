"""The explicitly approved live scoring universe, never a research watchlist.

The portfolio and pricing identifiers are different namespaces. Keep the
frozen 4 Dec cohort explicit; adding a broker holding or a research series
does not authorize changing the scoring universe.
"""
from __future__ import annotations

import csv
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config" / "holdings.csv"
REFERENCE_SERIES = {"SPY", "CURRENCY:GBPUSD", "NYSEARCA:GLD"}
NON_HOLDINGS = {"CASH", "COPY_SLEEVE", "TOTAL", "_COMPLETE"}
MARKETS = {"US", "LSE", "CRYPTO", "OTHER"}
CURRENCIES = {"USD", "GBX"}


def is_non_holding(ticker: str) -> bool:
    return ticker in NON_HOLDINGS or ticker.startswith("COPY (")


def mapping_errors(rows: list[dict]) -> list[str]:
    """Fail closed for ambiguous or reference-only live mappings."""
    problems, seen, sources = [], set(), {}
    if not rows:
        problems.append("Holdings list is empty")
    for h in rows:
        t, src = h.get("ticker", ""), h.get("price_ticker", "")
        if not isinstance(t, str) or not t or t != t.strip() or t != t.upper():
            problems.append(f"Invalid canonical ticker: {t!r}")
            continue
        if t in seen:
            problems.append(f"Duplicate holding: {t}")
        seen.add(t)
        if is_non_holding(t) or t in REFERENCE_SERIES:
            problems.append(f"{t}: accounting/reference instrument is not a live holding")
        if h.get("market") not in MARKETS or h.get("currency") not in CURRENCIES:
            problems.append(f"{t}: invalid market or currency")
        if h.get("currency") == "GBX" and h.get("market") != "LSE":
            problems.append(f"{t}: GBX requires LSE")
        if not isinstance(src, str) or src != src.strip():
            problems.append(f"{t}: invalid price mapping")
            continue
        if not src:
            if h.get("market") != "OTHER":
                problems.append(f"{t}: missing price mapping; must be explicitly reviewed")
            continue
        if src in REFERENCE_SERIES:
            problems.append(f"{t}: reference/research series {src} cannot price a live holding")
        if src in sources and sources[src] != t:
            problems.append(f"{t}: price mapping {src} also used by {sources[src]}")
        sources[src] = t
    return problems


def load_holdings(path: Path = DEFAULT_PATH) -> list[dict]:
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    problems = mapping_errors(rows)
    if problems:
        raise ValueError("; ".join(problems))
    return rows
