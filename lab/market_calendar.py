"""Market holidays (exchange_calendars). The lab decides only on days the New York exchange is open.

  python -m lab.market_calendar --date YYYY-MM-DD
prints OPEN or CLOSED and, inside GitHub Actions, sets the step output open=true/false.
London-only holidays need nothing special: London orders simply fill at the next London session.
"""
from __future__ import annotations

import argparse
import os
import sys


def us_open(day: str) -> bool:
    import exchange_calendars as xc
    return bool(xc.get_calendar("XNYS").is_session(day))


def uk_open(day: str) -> bool:
    import exchange_calendars as xc
    return bool(xc.get_calendar("XLON").is_session(day))


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--date", required=True)
    a = p.parse_args(argv)
    is_open = us_open(a.date)
    print(f"{a.date}: New York {'OPEN' if is_open else 'CLOSED'}, London {'OPEN' if uk_open(a.date) else 'CLOSED'}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"open={'true' if is_open else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
