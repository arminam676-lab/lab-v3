"""Locked holdout and the no-look-ahead confirmations (A-C of the 5 Dec leak check)."""
from datetime import date

import pandas as pd

from lab.validation import in_holdout, independent_periods, load_holdout, tuning_rows


def test_holdout_window_is_locked_from_7_december():
    start, end = load_holdout()
    assert start == "2026-12-07" and end > start
    assert in_holdout("2026-12-07") and not in_holdout("2026-12-04")
    rows = [{"asof_date": "2026-12-04"}, {"asof_date": "2026-12-08"}, {"asof_date": "2025-06-02"}]
    assert tuning_rows(rows) == [rows[0], rows[2]]


def test_sixty_overlapping_days_are_three_periods():
    days = pd.bdate_range("2026-01-05", periods=60)
    assert independent_periods(days, 20) in (3, 4)          # 3, or 4 if the days straddle a period edge


def test_holdout_results_never_move_the_votes_or_calibration(monkeypatch):
    """A perfect live record inside the holdout changes judging rows but not the votes."""
    import numpy as np

    from lab import run_learning
    from lab.scoring import OUTCOME_COLUMNS, TRACK_COLUMNS, WEIGHT_COLUMNS
    from tests.test_books import FakeClient
    idx = pd.bdate_range("2026-11-01", "2027-02-26")
    hist = {"SPY": pd.DataFrame({"close": np.linspace(100, 110, len(idx))}, idx)}
    hold = [{"ticker": t, "price_ticker": t, "currency": "USD"} for t in "ABCDE"]
    for k, t in enumerate("ABCDE"):
        hist[t] = pd.DataFrame({"close": np.linspace(100, 100 * (1.3 - 0.1 * k), len(idx))}, idx)
    monkeypatch.setattr(run_learning, "load_holdings", lambda: hold)
    head = ["row_id", "asof_date", "ticker", "engine", "status", "raw_score", "prob_beat_spy_20d"]
    rows = [[f"{d:%Y-%m-%d}|quant|{t}", f"{d:%Y-%m-%d}", t, "quant", "OK", v, v]
            for d in pd.bdate_range("2026-12-08", "2027-01-29") for t, v in zip("ABCDE", (90, 70, 50, 30, 10))]
    tabs = {"ENGINE_SCORES": [head] + rows, "CARDS": [["card_id", "asof_date", "ticker", "house_score"]],
            "DECISIONS": [["decision_id", "decision_date", "role", "ticker", "stance"]],
            "OUTCOMES": [OUTCOME_COLUMNS], "COMBINER_WEIGHTS": [WEIGHT_COLUMNS], "ENGINE_TRACK": [TRACK_COLUMNS]}
    r = run_learning.run("2027-02-26", FakeClient(tabs), hist, "T", reweight=True)
    judged = {(x["who"], x["horizon_days"]): x for x in r["track"]}
    assert judged[("quant", 20)]["avg_rank_corr"] == 1.0          # judged: perfect
    assert r["weights"]["quant"] == 0.25 and r["weights"]["evidence_share"] == 0   # but no tuning from it


def test_macro_mood_uses_only_data_up_to_the_cutoff():
    """(A) The mood model is fitted per scoring day on VIX up to that day: extra future VIX changes nothing."""
    from lab.data.history import parse_history
    from lab.engines.macro import MacroEngine
    from tests.test_macro import fake_macro
    from tests.test_quant import HOLD, fake_history_grid
    grid, days = fake_history_grid()
    hist = parse_history(grid)
    asof = days[-60].strftime("%Y-%m-%d")
    full, _, _ = fake_macro(days[-1])
    cut = {k: v.loc[:days[-61]] for k, v in full.items()}
    a = MacroEngine(history=hist, macro=full).score(asof, HOLD)
    b = MacroEngine(history=hist, macro=cut).score(asof, HOLD)
    assert [(r["ticker"], r["raw_score"], r["reason"]) for r in a] == [(r["ticker"], r["raw_score"], r["reason"]) for r in b]


def test_earnings_known_by_the_decision_morning_only():
    """(B) A result reported on the day before the decision counts (public by the morning; the
    outcome now starts at the next open, after the reaction); one reported on the decision day does not."""
    from lab.engines.fundamental import earnings_surprise
    q = [{"reportedDate": "2026-12-04", "surprisePercentage": "5.0"}]
    assert earnings_surprise(q, date(2026, 12, 4)) == 5.0       # decision 5 Dec, cutoff 4 Dec
    assert earnings_surprise(q, date(2026, 12, 3)) is None      # decision 4 Dec: not yet known
