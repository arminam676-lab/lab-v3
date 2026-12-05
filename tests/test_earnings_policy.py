"""Regression tests: legacy earnings input cannot be used by the new model."""
from lab.earnings_policy import POLICY_SUFFIX, current_learning, current_scores
from lab.engines.fundamental import FundamentalEngine
from lab.run_learning import house_rows


def score(day, engine, version, run_id, ticker="A"):
    return dict(asof_date=day, engine=engine, engine_version=version, run_id=run_id, ticker=ticker)


def card(day, run_id):
    return house_rows([dict(asof_date=day, ticker="A", house_score=60, run_id=run_id)])[0]


def test_only_new_fundamental_and_matching_house_scores_are_eligible():
    old = score("2025-01-01", "fundamental", "0.2.0", "old")
    new = score("2025-01-02", "fundamental", FundamentalEngine.version, "new")
    missing_version = score("2025-01-03", "fundamental", "", "unknown")
    mixed_a = score("2025-01-04", "fundamental", FundamentalEngine.version, "mixed")
    mixed_b = score("2025-01-04", "fundamental", "0.2.0", "mixed", "B")
    quant = score("2025-01-01", "quant", "0.2.1", "old")
    mixed_run_a = score("2025-01-05", "fundamental", FundamentalEngine.version, "first")
    mixed_run_b = score("2025-01-05", "fundamental", FundamentalEngine.version, "second", "B")
    cards = [card("2025-01-01", "old"), card("2025-01-02", "new"),
             card("2025-01-02", "old"), card("2025-01-03", "unknown"),
             card("2025-01-04", "mixed"), card("2025-01-05", "first")]
    assert current_scores([old, new, missing_version, mixed_a, mixed_b, quant,
                           mixed_run_a, mixed_run_b], cards) == [new, quant, cards[1]]


def test_legacy_weights_and_calibration_cannot_be_loaded():
    for key in ("weights_id", "calibration_id"):
        legacy = {key: "2026-12-04"}
        current = {key: "2026-12-04" + POLICY_SUFFIX}
        assert current_learning([legacy, current, {}], key) == [current]
        assert current_learning([legacy], key) == []


def test_backtest_house_matches_replay_run_id():
    from lab.run_learning import backtest_house
    day = "2025-01-02"
    rows = [dict(score(day, "fundamental", FundamentalEngine.version, "replay", ticker=t),
                 status="RAW", raw_score=v, reason="accounts") for t, v in zip("ABC", [1, 2, 3])]
    cards = backtest_house(rows, [{"ticker": t} for t in "ABC"], "T")
    assert len(cards) == 3
    assert current_scores(rows, cards) == rows + cards


def test_learning_never_rewards_legacy_fundamental(monkeypatch):
    import numpy as np
    import pandas as pd
    from lab import run_learning
    from lab.scoring import OUTCOME_COLUMNS, WEIGHT_COLUMNS
    from tests.test_books import FakeClient

    days = pd.bdate_range("2025-01-01", "2025-03-31")
    tickers = "ABCDE"
    hist = {"SPY": pd.DataFrame({"close": np.linspace(100, 110, len(days))}, index=days)}
    for k, t in enumerate(tickers):
        hist[t] = pd.DataFrame({"close": np.linspace(100, 100 * (1.5 - k * 0.1), len(days))}, index=days)
    monkeypatch.setattr(run_learning, "load_holdings", lambda: [
        dict(ticker=t, price_ticker=t, currency="USD") for t in tickers])
    head = ["asof_date", "ticker", "engine", "engine_version", "run_id", "status",
            "raw_score", "prob_beat_spy_20d"]
    old = [["2025-01-02", t, "fundamental", "0.2.0", "old", "RAW", s, ""]
           for t, s in zip(tickers, [90, 70, 50, 30, 10])]
    cards = [["2025-01-02", t, s, "old"] for t, s in zip(tickers, [90, 70, 50, 30, 10])]
    tabs = {"ENGINE_SCORES": [head] + old, "CARDS": [["asof_date", "ticker", "house_score", "run_id"]] + cards,
            "DECISIONS": [["decision_id"]], "OUTCOMES": [OUTCOME_COLUMNS], "COMBINER_WEIGHTS": [WEIGHT_COLUMNS]}
    result = run_learning.run("2025-03-31", FakeClient(tabs), hist, "T", reweight=True)
    assert result["weights"]["evidence_share"] == 0
    assert result["weights"]["weights_id"].endswith(POLICY_SUFFIX)
    assert result["calibration"] is None
    assert all(r["n_forecasts"] == 0 for r in result["track"] if r["who"] in ("fundamental", "house"))
    assert tabs["ENGINE_SCORES"][1:] == old
