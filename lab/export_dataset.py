"""Export the lab's Sheet tabs as an anonymised dataset (docs/DATA_DICTIONARY.md, last section).

Every book starts from Armin's real portfolio, so every dollar amount and unit count would reveal
the account size. They are all rescaled to "per $100,000 at the 4 Dec 2026 start". Prices,
percentages, scores and dates are unchanged; any "$" figure inside free text (such as an order's
reject_reason) is replaced by "$[redacted]". The raw eToro snapshot, run links and eToro
timestamps are never exported; Bloomberg files are never read.

    python -m lab.export_dataset --out dataset
"""
from __future__ import annotations

import argparse
import csv
import re
from datetime import datetime, timezone
from pathlib import Path

from lab.ledger import load_start

BASE = 100_000.0
TABS = ["ENGINE_SCORES", "BACKTEST_SCORES", "CARDS", "NEWS_FORMS", "DECISIONS", "V3_ORDERS", "V3_NAV",
        "OUTCOMES", "ENGINE_TRACK", "COMBINER_WEIGHTS", "CALIBRATION", "ENGINE_REPORT", "CORP_ACTIONS", "RUN_LOG_V3"]
NEVER = {"ETORO_SNAPSHOT"}
MONEY = {"V3_ORDERS": ["trade_usd", "est_cost_usd", "units"],
         "V3_NAV": ["nav_usd", "cash_usd", "vs_hold_usd"]}
DROP = {"github_run_url", "etoro_asof_utc", "agent_run_id"}
DOLLARS = re.compile(r"\$\s?[\d,]+(?:\.\d+)?\s?[kKmM]?")   # dollar figures inside free text


def redact_dollars(text):
    """Free text (e.g. an old order's reject_reason) can quote raw cash; replace every $ figure."""
    return DOLLARS.sub("$[redacted]", text) if isinstance(text, str) else text


def start_value(start: dict[str, dict] | None = None) -> float:
    start = start or load_start()
    return sum(v["units"] * v["start_price"] for v in start.values())


def anonymise(tab: str, rows: list[dict], scale: float) -> list[dict]:
    if tab in NEVER:
        raise ValueError(f"{tab} is private and never exported")
    out = []
    for r in rows:
        r = {k: v for k, v in r.items() if k not in DROP}
        for col in MONEY.get(tab, []):
            if r.get(col) not in (None, ""):
                r[col] = round(float(r[col]) * scale, 6)
        for k, v in r.items():
            if k not in MONEY.get(tab, []):
                r[k] = redact_dollars(v)
        out.append(r)
    return out


def write_csv(path: Path, rows: list[dict]) -> None:
    cols = list(rows[0]) if rows else []
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def export(client, out: Path, now: str) -> dict[str, int]:
    from lab.run_books import read_tab
    out.mkdir(parents=True, exist_ok=True)
    scale = BASE / start_value()
    counts = {}
    for tab in TABS:
        rows = anonymise(tab, read_tab(client, tab), scale)
        write_csv(out / f"{tab}.csv", rows)
        counts[tab] = len(rows)
    lines = [f"# Lab v3 dataset (exported {now})", "",
             "Column meanings: docs/DATA_DICTIONARY.md in the lab repo. Paper simulation, not financial advice.",
             f"Money and units are per ${BASE:,.0f} of the 4 Dec 2026 starting portfolio.", "",
             "| Tab | Rows |", "|---|---|"] + [f"| {t} | {n} |" for t, n in counts.items()]
    (out / "README.md").write_text("\n".join(lines) + "\n")
    return counts


def main(argv=None) -> int:
    from lab.sheet_writer import SheetsClient
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="dataset")
    a = p.parse_args(argv)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for tab, n in export(SheetsClient(), Path(a.out), now).items():
        print(f"{tab:18s} {n} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
