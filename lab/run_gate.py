"""Should this daily-engines start actually run? (Several timers can start it each morning.)

  python -m lab.run_gate --runs runs.json --event schedule --run-id 123 [--force]

runs.json = GitHub's list of this workflow's successful runs on main. A live start (schedule or
workflow_dispatch) is skipped when another live start already succeeded today (London date), so the
backup timers do nothing on a normal day. Tests on push/PR always run. --force always runs.
A failed earlier start does not count, so a backup retries it (forecast writes keep the first copy).
Prints RUN or SKIP and, inside GitHub Actions, sets the step output run=true/false.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

LIVE_EVENTS = {"schedule", "workflow_dispatch"}
LONDON = ZoneInfo("Europe/London")


def london_date(ts: str) -> str:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(LONDON).date().isoformat()


def should_run(runs: list[dict], event: str, run_id: int, today: str, force: bool = False) -> tuple[bool, str]:
    if event not in LIVE_EVENTS:
        return True, f"{event}: tests only, always run"
    if force:
        return True, "forced by hand"
    for r in runs:
        if (r.get("id") != run_id and r.get("event") in LIVE_EVENTS and r.get("head_branch") == "main"
                and r.get("conclusion") == "success" and london_date(r["created_at"]) == today):
            return False, f"already ran OK today: {r.get('html_url', r.get('id'))}"
    return True, "no successful live run yet today"


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--runs", required=True)
    p.add_argument("--event", required=True)
    p.add_argument("--run-id", type=int, required=True)
    p.add_argument("--force", action="store_true")
    a = p.parse_args(argv)
    with open(a.runs) as f:
        runs = json.load(f).get("workflow_runs", [])
    today = datetime.now(LONDON).date().isoformat()
    go, why = should_run(runs, a.event, a.run_id, today, a.force)
    print(f"{'RUN' if go else 'SKIP'}: {why}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"run={'true' if go else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
