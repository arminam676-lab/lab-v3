"""Research boundaries checked without fetching data or fitting real regimes."""
import numpy as np
import pandas as pd
import pytest

from lab.engines.macro import MacroEngine
from lab.research.macro_baseline import (
    bootstrap, forecast_dates, historical_mean, metrics, outcome_table,
)


def prices(n=200):
    cal = pd.bdate_range("2022-01-03", periods=n)
    history = {}
    for j, t in enumerate(("SPY", "A", "B", "C")):
        p = 100 * np.exp(np.arange(n) * (j + 1) / 1000)
        history[t] = pd.DataFrame({"open": p * 1.01, "high": p * 1.02,
                                   "low": p * .99, "close": p, "volume": 1000}, index=cal)
    holdings = [{"ticker": t, "price_ticker": t, "currency": "USD"} for t in ("A", "B", "C")]
    return cal, history, holdings


def test_baseline_mature_labels_and_future_data_do_not_change_scores():
    cal, history, holdings = prices()
    vix = pd.Series(20., index=cal)
    cutoff = cal[150]
    base, counts = historical_mean(history, holdings, cutoff, vix)
    assert set(counts.values()) == {131}  # positions 0..130, endpoints 20..150
    for b in history.values():
        b.loc[b.index > cutoff, "close"] *= 10
    again, _ = historical_mean(history, holdings, cutoff, vix)
    assert again == base
    insufficient, _ = historical_mean(history, holdings, cal[138], vix)
    assert insufficient == {}


def test_existing_engine_ranking_matches_baseline_for_constant_regime(monkeypatch):
    cal, history, holdings = prices()
    monkeypatch.setattr("lab.engines.macro.mood_model",
                        lambda v, fit_before: (pd.Series(.4, index=v.index), "normal"))
    vix = pd.Series(20., index=cal)
    factors = {k: (vix if k == "VIXCLS" else pd.Series(index=pd.DatetimeIndex([]), dtype=float))
               for k in ("VIXCLS", "DGS10", "DCOILBRENTEU", "DTWEXBGS", "BAMLH0A0HYM2")}
    # Empty descriptive factors must leave rankings intact and never fetch anything.
    monkeypatch.setattr("lab.engines.macro.fetch_series", lambda *a: pytest.fail("network call"))
    cutoff = cal[150]
    rows = MacroEngine(history=history, macro=factors).score(str(cal[151].date()), holdings)
    baseline, _ = historical_mean(history, holdings, cutoff, vix)
    points = {r["ticker"]: r["raw_score"] for r in rows}
    assert all(r["status"] == "RAW" for r in rows)
    assert sorted(points, key=points.get) == sorted(baseline, key=baseline.get)


def test_next_open_labels_and_missing_outcome_path():
    cal, history, _ = prices()
    result = outcome_table(history)
    expected = history["A"].close.iloc[20] / history["A"].open.iloc[1] - history["SPY"].close.iloc[20] / history["SPY"].open.iloc[1]
    assert result.loc[cal[0], "A"] == pytest.approx(expected)
    assert result.iloc[-20:].isna().all().all()
    history["A"].loc[cal[10], "volume"] = 0
    assert np.isnan(outcome_table(history).loc[cal[0], "A"])


def test_period_paths_are_disjoint_and_never_enter_holdout():
    cal = pd.bdate_range("2022-01-03", "2027-02-01")
    dates = forecast_dates(cal)
    paths = [set(cal[cal.get_loc(d) + 1:cal.get_loc(d) + 21]) for d in dates]
    assert dates[0] == pd.Timestamp("2023-01-02")
    for previous, following in zip(paths, paths[1:]):
        assert previous.isdisjoint(following)
    assert max(set.union(*paths)) < pd.Timestamp("2026-12-07")


def test_paired_bootstrap_preserves_identical_models_and_ranking_ties():
    frame = pd.DataFrame({"macro_rho": [.1, -.2, .3, .4], "baseline_rho": [.1, -.2, .3, .4]})
    assert bootstrap(frame)["delta_rho_ci95"] == [0., 0.]
    rho, auc = metrics({"A": 0, "B": 0, "C": 1}, {"A": -.2, "B": .1, "C": .2})
    assert rho == pytest.approx(np.sqrt(.75))
    assert auc == .75
