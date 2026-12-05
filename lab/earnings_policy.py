"""Do not carry old, potentially unverified earnings-based evidence into the accounts-only model.

The current policy intentionally has no earnings-surprise scoring input and includes
reviewed annual issuer reports. The expanded rank universe changes the model inputs. Old forecasts remain
in the historical tables; they are not evidence for the new fundamental or house score.
"""
from lab.engines.fundamental import FundamentalEngine

POLICY_SUFFIX = "|earnings-paused-v2"


def current_scores(scores: list[dict], house: list[dict]) -> list[dict]:
    """Keep independent engines; keep fundamental and house only on accounts-only days.

    Require a complete version declaration for all fundamental rows and the same run ID
    for house rows, so an old card cannot be matched to a later replay of the day's scores.
    """
    by_day = {}
    for row in scores:
        if row["engine"] == "fundamental":
            by_day.setdefault(str(row["asof_date"]), []).append(row)
    eligible = {}
    for day, rows in by_day.items():
        ids = {r.get("run_id") for r in rows}
        if (all(r.get("engine_version") == FundamentalEngine.version for r in rows)
                and len(ids) == 1 and None not in ids and "" not in ids):
            eligible[day] = next(iter(ids))
    return [r for r in scores if r["engine"] != "fundamental"
            or str(r["asof_date"]) in eligible] + [
        r for r in house if str(r["asof_date"]) in eligible
        and r.get("run_id") == eligible[str(r["asof_date"])]
    ]


def current_learning(rows: list[dict], id_key: str) -> list[dict]:
    """Legacy weights/calibrations belong to a different input policy."""
    return [r for r in rows if str(r.get(id_key, "")).endswith(POLICY_SUFFIX)]
