"""Append-only registry of external research attempts; no Sheet or trading access.

Register a hypothesis before running it, including the number of variants.
Add a result afterward, even when the attempt fails or is abandoned. Use a
new ID for each additional attempt. Commit entries with their research PR.
The initial history is a conservative lower bound, not a complete audit.
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

REGISTER = Path(__file__).resolve().parent.parent / "config" / "research_experiments.jsonl"
STATUSES = {"no_edge", "positive", "negative", "failed", "blocked", "abandoned"}


def validate(records: list[dict]) -> dict:
    registered, finished = {}, set()
    for row in records:
        ident = row.get("id")
        if not isinstance(ident, str) or not ident.strip():
            raise ValueError("experiment ID required")
        date.fromisoformat(row["date"])
        if row.get("event") == "register":
            n = row.get("comparisons")
            if ident in registered or type(n) is not int or n < 1:
                raise ValueError(f"{ident}: duplicate registration or invalid comparison count")
            if not all(isinstance(row.get(k), str) and row[k].strip() for k in ("question", "source")):
                raise ValueError(f"{ident}: question and source required")
            registered[ident] = row
        elif row.get("event") == "result":
            if ident not in registered or ident in finished or row.get("status") not in STATUSES:
                raise ValueError(f"{ident}: invalid or duplicate result")
            if row["date"] < registered[ident]["date"] or not isinstance(row.get("evidence"), str) or not row["evidence"].strip():
                raise ValueError(f"{ident}: result needs dated evidence")
            finished.add(ident)
        else:
            raise ValueError(f"{ident}: invalid event")
    return {"attempts": len(registered), "comparisons": sum(r["comparisons"] for r in registered.values()),
            "pending": sorted(set(registered) - finished)}


def load(path: Path = REGISTER) -> list[dict]:
    records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    validate(records)
    return records


def append(row: dict, path: Path = REGISTER) -> None:
    records = load(path)
    validate(records + [row])
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def count_comparisons(path: Path = REGISTER) -> int:
    return validate(load(path))["comparisons"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("summary")
    reg = sub.add_parser("register")
    reg.add_argument("id")
    reg.add_argument("--question", required=True)
    reg.add_argument("--source", required=True)
    reg.add_argument("--comparisons", type=int, required=True)
    end = sub.add_parser("result")
    end.add_argument("id")
    end.add_argument("--status", choices=sorted(STATUSES), required=True)
    end.add_argument("--evidence", required=True)
    args = parser.parse_args(argv)
    if args.command != "summary":
        row = vars(args).copy()
        row["event"] = row.pop("command")
        row["date"] = date.today().isoformat()
        append(row)
    print(json.dumps(validate(load()), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
