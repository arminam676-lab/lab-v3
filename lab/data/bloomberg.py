"""Annual accounts exported by hand from a Bloomberg Terminal (Imperial library), for companies
that do not file with the US SEC (London-only holdings).

Armin saves one CSV per session into data/bloomberg/ (any name ending .csv) with EXACTLY these
columns (one row per company per financial year; amounts in the company's reporting currency,
in the same units within a row - ratios do not care which currency):

    ticker            our ticker, e.g. RR.L (must be in config/holdings.csv)
    fiscal_year_end   YYYY-MM-DD      Bloomberg: the period end date of the annual report
    announced         YYYY-MM-DD      Bloomberg ANNOUNCEMENT_DT: the day the results became public
    total_assets      BS_TOT_ASSET
    net_income        NET_INCOME
    revenue           SALES_REV_TURN
    cost_of_revenue   IS_COGS_TO_FE_AND_PP_AND_G     (blank allowed if gross_profit given)
    gross_profit      GROSS_PROFIT                   (blank allowed)
    cfo               CF_CASH_FROM_OPER              (cash from operations)
    currency          e.g. GBP

"announced" matters most: the engine only uses a year's accounts from the day after they were
public, so it never peeks at the future. Rows failing the checks are skipped and reported.

Known limit: a normal Bloomberg export gives the LATEST (possibly restated) figures for each year,
not the figures as first announced, unlike the SEC EDGAR path, which keeps the first-filed value.
A later restatement can therefore leak into older scores of London-only companies. Where the
terminal offers as-reported fields (e.g. with the "AS_REPORTED" override), export those instead.
"""
from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BLOOMBERG_DIR = ROOT / "data" / "bloomberg"
COLUMNS = ["ticker", "fiscal_year_end", "announced", "total_assets", "net_income", "revenue",
           "cost_of_revenue", "gross_profit", "cfo", "currency"]
AMOUNTS = {"total_assets": "assets", "net_income": "net_income", "revenue": "revenue",
           "cost_of_revenue": "cost_of_revenue", "gross_profit": "gross_profit", "cfo": "cfo"}


def _num(x: str) -> float | None:
    x = (x or "").strip().replace(",", "")
    if x in ("", "#N/A", "N/A", "#N/A N/A"):
        return None
    return float(x)


def check_row(r: dict, known: set[str]) -> str:
    """'' if the row is usable, else the reason it is skipped."""
    if r.get("ticker", "").strip() not in known:
        return f"unknown ticker {r.get('ticker')!r}"
    try:
        end, ann = date.fromisoformat(r["fiscal_year_end"].strip()), date.fromisoformat(r["announced"].strip())
    except (KeyError, ValueError):
        return "dates must be YYYY-MM-DD"
    if ann <= end:
        return "announced on or before the year end"
    if (ann - end).days > 400:
        return "announced more than 400 days after the year end"
    try:
        vals = {k: _num(r.get(k, "")) for k in AMOUNTS}
    except ValueError:
        return "an amount is not a number"
    if vals["total_assets"] is None or vals["total_assets"] <= 0:
        return "total_assets missing or not positive"
    if vals["net_income"] is None:
        return "net_income missing"
    return ""


def load_accounts(known: set[str], folder: Path = BLOOMBERG_DIR) -> tuple[dict[str, list[dict]], list[str]]:
    """({ticker: [rows]}, problems). Later files win for the same ticker and year."""
    rows: dict[tuple[str, str], dict] = {}
    problems: list[str] = []
    for f in sorted(folder.glob("*.csv")):
        with open(f, newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
            if missing:
                problems.append(f"{f.name}: missing columns {missing}")
                continue
            for i, r in enumerate(reader, start=2):
                why = check_row(r, known)
                if why:
                    problems.append(f"{f.name} line {i}: {why}")
                    continue
                rows[(r["ticker"].strip(), r["fiscal_year_end"].strip())] = r
    out: dict[str, list[dict]] = {}
    for (t, _), r in rows.items():
        out.setdefault(t, []).append(r)
    return out, problems


def values_from_rows(rows: list[dict], cutoff: date) -> dict[str, dict[date, float]]:
    """Same shape as the SEC path: {concept: {year end: value}}, only years public by the cutoff."""
    v: dict[str, dict[date, float]] = {c: {} for c in AMOUNTS.values()}
    for r in rows:
        if date.fromisoformat(r["announced"].strip()) > cutoff:
            continue
        end = date.fromisoformat(r["fiscal_year_end"].strip())
        for col, concept in AMOUNTS.items():
            x = _num(r.get(col, ""))
            if x is not None:
                v[concept][end] = x
    return v
