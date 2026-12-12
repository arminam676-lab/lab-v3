"""Which parts of the Saturday weekly report still need to run? (Several timers can start it.)

  python -m lab.weekly_guard [--date YYYY-MM-DD] [--force]

Reads the Sheet and decides, per part, whether it is already done for this report week:
  report     ENGINE_REPORT has rows for the report date
  human      HUMAN_REPORT has rows for the report date
  postmortem RUN_LOG_V3 has an OK 'postmortem' row for the report date
The report week is the Saturday itself; a start that GitHub delays past midnight (Sunday) counts the
Saturday as done too. A part that is done is skipped, so a second start the same week does nothing and a
half-failed start only repeats what is missing. --force runs everything.
Inside GitHub Actions it sets the step outputs report=, human=, postmortem= (true = still to run).
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date, datetime, timedelta, timezone


def week_days(day: str) -> set[str]:
    """The dates whose rows count as this week's report: the day itself, plus Saturday when day is a Sunday."""
    d = date.fromisoformat(day)
    days = {d.isoformat()}
    if d.weekday() == 6:
        days.add((d - timedelta(days=1)).isoformat())
    return days


def pending(day: str, report_dates: set[str], human_dates: set[str], log_rows: list[dict],
            force: bool = False) -> dict[str, bool]:
    """True = this part still has to run."""
    if force:
        return {"report": True, "human": True, "postmortem": True}
    days = week_days(day)
    pm_done = any(str(r.get("step")) == "postmortem" and str(r.get("status")) == "OK" and str(r.get("date")) in days
                  for r in log_rows)
    return {"report": not (days & report_dates), "human": not (days & human_dates), "postmortem": not pm_done}


def _dates(client, tab: str) -> set[str]:
    return {str(r[1]).strip() for r in (client.get(f"{tab}!A2:B") or []) if len(r) > 1}


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--date", default=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    p.add_argument("--force", action="store_true")
    a = p.parse_args(argv)
    todo = {"report": True, "human": True, "postmortem": True}
    if not a.force:
        try:
            from lab.sheet_writer import SheetsClient
            client = SheetsClient()
            log = [{"step": r[2], "status": r[3], "date": r[1]}
                   for r in (client.get("RUN_LOG_V3!A2:D") or []) if len(r) > 3]
            todo = pending(a.date, _dates(client, "ENGINE_REPORT"), _dates(client, "HUMAN_REPORT"), log)
        except Exception as exc:      # cannot tell: run everything (all three writers are safe to repeat)
            print(f"guard could not read the Sheet ({type(exc).__name__}); running everything")
    print(f"{a.date}: " + ", ".join(f"{k} {'RUN' if v else 'already done'}" for k, v in todo.items()))
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            for k, v in todo.items():
                f.write(f"{k}={'true' if v else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
