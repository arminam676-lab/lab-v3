"""Reviewed public annual statements. No connection to the research staging Sheet.

Amounts are normalized to individual units of the stated reporting currency.
A row represents the figures from the dated original report, not later restatements.
"""
from __future__ import annotations

import csv
import math
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from lab.data.bloomberg import AMOUNTS, COLUMNS as ACCOUNT_COLUMNS, values_from_rows

FOLDER = Path(__file__).resolve().parents[2] / "data" / "issuer_accounts"
COLUMNS = ACCOUNT_COLUMNS + ["amount_unit", "source_type", "source_url", "basis_notes"]
SOURCE_TYPES = {"issuer_results", "issuer_report", "sec_20f"}


def check_row(row: dict) -> str:
    if set(row) != set(COLUMNS) or any(not isinstance(v, str) for v in row.values()):
        return "invalid columns"
    try:
        period = date.fromisoformat(row["fiscal_year_end"])
        announced = date.fromisoformat(row["announced"])
        if period.isoformat() != row["fiscal_year_end"] or announced.isoformat() != row["announced"]:
            return "invalid date format"
        if not 0 < (announced - period).days <= 400:
            return "invalid report date"
        numbers = {k: float(row[k]) if row[k] else None for k in AMOUNTS}
        if any(v is not None and not math.isfinite(v) for v in numbers.values()):
            return "nonfinite amounts"
        if numbers["total_assets"] is None or numbers["total_assets"] <= 0 or numbers["net_income"] is None:
            return "missing/invalid required amounts"
        if numbers["cost_of_revenue"] is not None and numbers["cost_of_revenue"] < 0:
            return "cost of revenue must be a positive expense"
        rev, cost, gross = (numbers[n] for n in ("revenue", "cost_of_revenue", "gross_profit"))
        if all(v is not None for v in (rev, cost, gross)) and not math.isclose(rev - cost, gross, rel_tol=1e-7, abs_tol=1):
            return "inconsistent gross profit"
        if not re.fullmatch(r"[A-Z]{3}", row["currency"]) or row["amount_unit"] != "currency_units":
            return "invalid reporting currency/units"
        link = urlparse(row["source_url"])
        if link.scheme != "https" or not link.netloc or not row["basis_notes"].strip() or row["source_type"] not in SOURCE_TYPES:
            return "missing/invalid source evidence"
    except (TypeError, ValueError, OverflowError):
        return "bad dates, amounts or source"
    return ""


def load_issuer_accounts(known: set[str], folder: Path = FOLDER) -> tuple[dict[str, list[dict]], list[str]]:
    """Reject an affected issuer on invalid/duplicate rows or mixed currencies.

    Later files may not replace original figures. Do not learn from a later restatement
    by rewriting its date to the original annual results date.
    """
    rows: dict[str, list[dict]] = {}
    bad: set[str] = set()
    problems = []
    keys = set()
    for path in sorted(folder.glob("*.csv")):
        with path.open(newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != COLUMNS:
                problems.append(f"{path.name}: incorrect header; entire issuer snapshot ignored")
                continue
            for i, row in enumerate(reader, 2):
                t = row.get("ticker")
                if t not in known:
                    continue
                why = check_row(row)
                key = (t, row.get("fiscal_year_end"))
                if key in keys:
                    why = "duplicate period; review rather than replace"
                keys.add(key)
                if why:
                    bad.add(t)
                    problems.append(f"{path.name}:{i} {t}: {why}")
                else:
                    rows.setdefault(t, []).append(row)
    for t, group in rows.items():
        if len({r["currency"] for r in group}) != 1:
            bad.add(t)
            problems.append(f"{t}: mixed reporting currency")
    return {t: group for t, group in rows.items() if t not in bad}, problems


def public_values(rows: list[dict], cutoff: date) -> dict[str, dict[date, float]]:
    # The original-announcement cutoff is enforced by the shared account mapper.
    return values_from_rows(rows, cutoff)
