"""Write one OK/FAILED line per GitHub job to the Sheet's RUN_LOG_V3 tab.

Usage (last step of every workflow, runs even when earlier steps failed):
  python -m lab.health --step daily --status success|failure|cancelled --date YYYY-MM-DD
The committee task reads today's lines and reports any FAILED or missing step first.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone

COLUMNS = ["log_id", "date", "step", "status", "detail", "github_run_url", "created_utc"]


def make_row(step: str, status: str, day: str, detail: str, url: str, now: str) -> dict:
    return {"log_id": f"{day}|{step}", "date": day, "step": step,
            "status": "OK" if status == "success" else "FAILED",
            "detail": detail or ("" if status == "success" else f"job ended: {status}"),
            "github_run_url": url, "created_utc": now}


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--step", required=True)
    p.add_argument("--status", required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--detail", default="")
    a = p.parse_args(argv)
    url = f"{os.environ.get('GITHUB_SERVER_URL', '')}/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    from lab.sheet_writer import write_rows
    write_rows("RUN_LOG_V3", COLUMNS, [make_row(a.step, a.status, a.date, a.detail, url, now)], "log_id")
    print(f"RUN_LOG_V3: {a.step} {a.status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
