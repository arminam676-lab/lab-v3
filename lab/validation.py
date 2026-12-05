"""Honest testing helpers: purged walk-forward windows, independent periods, the locked holdout,
and the placebo (shuffled-answer) check.

Plain words:
- Every answer we learn from is a 20-day result, so Monday's and Tuesday's answers share 19
  days. If Monday is in training and Tuesday is in the test, the test is partly a repeat.
- PURGE: training must stop at least HORIZON trading days before a test window starts, so no
  training answer overlaps a test answer (Lopez de Prado 2018, "purged cross-validation").
- EMBARGO: a few extra days of gap, because prices carry momentum from day to day.
- WALK-FORWARD: we only ever train on the past and test on what came next.
- INDEPENDENT PERIODS: 60 overlapping daily results are only about 3 separate 20-day periods.
  Evidence is counted in those periods ("blocks"), not in days.
- LOCKED HOLDOUT: live results from config/holdout.json's window are for judging only. No
  tuning step (calibration, engine votes, any future nightly change) may learn from them.
- PLACEBO: give the model another stock's answers. Nothing real links them to the signals, so
  an honest test scores about 0.50 AUC. A clearly higher score means something is leaking.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

HOLDOUT_FILE = Path(__file__).resolve().parent.parent / "config" / "holdout.json"
EMBARGO_DAYS = 5
PLACEBO_ALERT_AUC = 0.58   # mean placebo AUC above this -> leak warning (honest runs on test data: 0.43-0.54;
                           # a deliberately leaky random split: 0.59-0.63)
_ORIGIN = np.datetime64("2000-01-03")


# ---------- trading-day positions and independent periods ----------

def day_number(d) -> int:
    """Business-day position of a date (Mon-Fri; holidays ignored, close enough for blocks)."""
    return int(np.busday_count(_ORIGIN, np.datetime64(pd.Timestamp(d).date())))


def block_of(d, horizon: int) -> int:
    """Which non-overlapping `horizon`-day period a date falls in."""
    return day_number(d) // horizon


def independent_periods(dates, horizon: int) -> int:
    """How many separate `horizon`-day periods a set of dates covers."""
    return len({block_of(d, horizon) for d in dates})


# ---------- the locked holdout ----------

def load_holdout(path: Path = HOLDOUT_FILE) -> tuple[str, str]:
    d = json.loads(path.read_text())
    return d["start"], d["end"]


def in_holdout(day: str, holdout: tuple[str, str] | None = None) -> bool:
    start, end = holdout or load_holdout()
    return start <= str(day)[:10] <= end


def tuning_rows(rows: list[dict], date_key: str = "asof_date", holdout: tuple[str, str] | None = None) -> list[dict]:
    """Forecast rows strictly before the holdout begins; also filter their outcomes."""
    h = holdout or load_holdout()
    # Freeze from the start until Armin explicitly replaces the policy. Merely
    # reaching the end date does not unlock the judged evidence.
    return [r for r in rows if str(r[date_key])[:10] < h[0]]


def mature_training_dates(calendar: pd.DatetimeIndex, horizon: int,
                          holdout: tuple[str, str] | None = None) -> pd.DatetimeIndex:
    """Feature dates whose forward label ends strictly before the lock starts.

    The full calendar can include recent observations for inference. Never use
    those observations to fit, select settings or validate the frozen model.
    """
    if horizon < 1:
        raise ValueError("horizon must be positive")
    start, _ = holdout or load_holdout()
    if not calendar.is_unique or not calendar.is_monotonic_increasing:
        raise ValueError("training calendar must be ordered and unique")
    eligible = calendar[calendar < pd.Timestamp(start)]
    return eligible[:max(0, len(eligible) - horizon)]


def tuning_outcomes(outcomes: list[dict], calendar: pd.DatetimeIndex, asof: str,
                    holdout: tuple[str, str] | None = None) -> list[dict]:
    """Only outcomes fully known before the decision and before the lock.

    The stock's last observed close can be stale. Also establish the actual
    benchmark endpoint using the same SPY session rule as scoring.outcomes.
    """
    start, _ = holdout or load_holdout()
    cutoff = pd.Timestamp(min(start, asof))
    cal = calendar[calendar < cutoff]
    safe = []
    for row in outcomes:
        try:
            decision = pd.Timestamp(row["date"])
            end = pd.Timestamp(row["to_date"])
            horizon = int(row["horizon_days"])
            i = cal.searchsorted(decision)
        except (KeyError, TypeError, ValueError):
            continue
        if (horizon > 0 and pd.notna(end) and decision < cutoff and end < cutoff
                and i + horizon <= len(cal)):
            safe.append(row)
    return safe


# ---------- purged walk-forward windows ----------

def walk_forward(label_dates: pd.DatetimeIndex, n_windows: int, window: int, report: int,
                 gap: int, min_train: int) -> tuple[list[tuple[pd.Timestamp, pd.DatetimeIndex]],
                                                     tuple[pd.Timestamp, pd.DatetimeIndex] | None]:
    """Split label-known dates (oldest first) into tuning windows and one later report window.

    Layout, oldest to newest:  [train ...] [tune 1][tune 2][tune 3] [gap] [report]
    Each window's training data ends `gap` trading days before the window starts (purge + embargo).
    The report window is never used to choose anything. Returns ([(train_end, window_dates)],
    (train_end, report_dates) or None). Uses fewer tuning windows, and drops the report window,
    when there is not enough history; returns ([], None) if even one tuning window does not fit.
    """
    n = len(label_dates)

    def fits(k: int, with_report: bool) -> bool:
        need = min_train + gap + k * window + ((gap + report) if with_report else 0)
        return n >= need

    for with_report in (True, False):
        for k in range(n_windows, 0, -1):
            if not fits(k, with_report):
                continue
            end = n - ((gap + report) if with_report else 0)       # tuning windows end here
            tunes = []
            for j in range(k, 0, -1):
                s = end - j * window
                tunes.append((label_dates[s - gap - 1], label_dates[s:s + window]))
            rep = None
            if with_report:
                s = n - report
                rep = (label_dates[s - gap - 1], label_dates[s:])
            return tunes, rep
    return [], None


# ---------- placebo ----------

def shuffled_answers(y: pd.Series, shift: int) -> pd.Series:
    """Give each stock another stock's whole answer series (rotate the stock list by `shift`).

    Keeps each answer series' own overlap and timing, so a test that leaks through overlapping
    windows still shows up; but no answer belongs to the signals it is paired with.
    """
    wide = y.unstack("instrument")
    cols = list(wide.columns)
    k = shift % len(cols) or 1
    rotated = wide[cols[k:] + cols[:k]]
    rotated.columns = wide.columns
    out = rotated.stack(future_stack=True).reorder_levels(y.index.names)
    return out.reindex(y.index)
