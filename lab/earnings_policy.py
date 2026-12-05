"""Only comparable, traceable forecasts may count as current-engine evidence.

Keep historical scores intact. A previous engine version, incomplete cohort or
late live test is not evidence for the current engine or the combined score.
"""
from datetime import date, time

from lab.combiner import VERSION as COMBINER_VERSION
from lab.engines import ALL_ENGINES
from lab.news_receipts import LONDON, utc_time

VERSIONS = {e.name: e.version for e in ALL_ENGINES}
# Include model versions so a later upgrade also invalidates incompatible learning.
POLICY_SUFFIX = "|cohort-v1|" + "|".join(
    [f"{name}={version}" for name, version in sorted(VERSIONS.items())]
    + [f"house={COMBINER_VERSION}"]
)


def _complete(rows, tickers):
    return bool(tickers) and len(rows) == len(tickers) and {r.get("ticker") for r in rows} == tickers


def _valid_stamp(row, day):
    created = utc_time(row.get("created_utc"))
    if created is None:
        return False
    local = created.astimezone(LONDON)
    return local.date() == day and local.time() < time(8, 7)


def _valid_cutoff(row, day):
    if row.get("status") not in ("OK", "RAW"):
        return True
    try:
        return date.fromisoformat(str(row.get("data_cutoff"))) < day
    except ValueError:
        return False


def current_scores(scores: list[dict], house: list[dict], *, source: str,
                   tickers: set[str]) -> list[dict]:
    """One current-version cohort per engine/day, from one run for the date.

    Live scores must be dated before the committee's 08:07 London cutoff on
    their own weekday (the publisher also enforces the exchange calendar). Replays are historical (not live) and may have later
    creation times. Missing-data/error rows still count towards coverage,
    but scoring itself ignores them. A house needs all its underlying engine
    cohorts and its own matching, current-combiner run.
    """
    if source not in ("live", "backtest"):
        raise ValueError("source must be live or backtest")
    required = set(VERSIONS) if source == "live" else set(VERSIONS) - {"news"}
    by_day, cards_by_day = {}, {}
    for row in scores:
        by_day.setdefault(str(row["asof_date"]), []).append(row)
    for row in house:
        cards_by_day.setdefault(str(row["asof_date"]), []).append(row)
    eligible, eligible_house = [], []
    for ds, rows in by_day.items():
        try:
            day = date.fromisoformat(ds)
        except ValueError:
            continue
        runs = {str(r.get("run_id") or "") for r in rows}
        if len(runs) != 1 or not next(iter(runs)).strip():
            continue
        run_id = next(iter(runs))
        if source == "live":
            if day.weekday() >= 5 or not all(_valid_stamp(r, day) for r in rows):
                continue
        good = set()
        for engine in required:
            cohort = [r for r in rows if r.get("engine") == engine]
            if _complete(cohort, tickers) and all(
                    r.get("engine_version") == VERSIONS[engine] and _valid_cutoff(r, day)
                    for r in cohort):
                good.add(engine)
        eligible.extend(r for r in rows if r.get("engine") in good)
        cards = cards_by_day.get(ds, [])
        if (good == required and {r.get("engine") for r in rows} == required
                and _complete(cards, tickers)
                and all(r.get("run_id") == run_id and r.get("combiner_version") == COMBINER_VERSION
                        and (source == "backtest" or _valid_stamp(r, day)) for r in cards)):
            eligible_house.extend(cards)
    return eligible + eligible_house


def current_learning(rows: list[dict], id_key: str) -> list[dict]:
    """Legacy weights/calibrations belong to a different input policy."""
    return [r for r in rows if str(r.get(id_key, "")).endswith(POLICY_SUFFIX)]
