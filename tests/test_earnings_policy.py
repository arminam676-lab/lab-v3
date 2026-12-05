"""Regression tests: only current-version, traceable evidence counts."""
from lab.combiner import VERSION
from lab.earnings_policy import POLICY_SUFFIX, VERSIONS, current_learning, current_scores
from lab.run_learning import house_rows

DAY = "2025-01-02"
TICKERS = {"A", "B"}
BT = set(VERSIONS) - {"news"}


def cohort(engine, day=DAY, run_id="run", **changes):
    return [dict(asof_date=day, engine=engine, engine_version=VERSIONS[engine],
                 run_id=run_id, ticker=t, created_utc=day + "T06:15:00Z",
                 status="RAW", raw_score=60, reason="test", data_cutoff="2025-01-01") | changes for t in sorted(TICKERS)]


def cards(day=DAY, run_id="run", **changes):
    return house_rows([dict(asof_date=day, ticker=t, house_score=60, run_id=run_id,
                            combiner_version=VERSION, created_utc=day + "T06:15:00Z") | changes
                      for t in sorted(TICKERS)])


def check(rows, house, source="live"):
    return current_scores(rows, house, source=source, tickers=TICKERS)


def test_each_engine_must_be_current_for_house():
    for engine in VERSIONS:
        good = [r for e in VERSIONS if e != engine for r in cohort(e)]
        for version in ("old", "", None):
            assert check(good + cohort(engine, engine_version=version), cards()) == good
    all_rows = [r for e in VERSIONS for r in cohort(e)]
    assert check(all_rows, cards()) == all_rows + cards()


def test_duplicate_missing_and_mixed_rows():
    quant, macro = cohort("quant"), cohort("macro")
    for wrong in (quant[:1], quant + quant[:1], [quant[0], dict(quant[1], ticker="C")],
                  [quant[0], dict(quant[1], engine_version="old")]):
        assert check(wrong + macro, cards()) == macro
    assert check(quant + cohort("macro", run_id="another"), cards()) == []
    assert check(cohort("quant", run_id=""), cards()) == []
    all_rows = [r for e in VERSIONS for r in cohort(e)]
    assert check(all_rows, cards(run_id="another")) == all_rows
    assert check(all_rows, cards(combiner_version="old")) == all_rows
    assert check(all_rows, cards()[:1]) == all_rows
    assert check(all_rows, cards() + cards()[:1]) == all_rows


def test_live_timestamp_and_cutoff_and_summer_clock():
    for stamp in ("2025-01-02T08:07:00Z", "2025-01-03T06:15:00Z",
                  "2025-01-02T06:15:00", "", "2025-01-01T06:15:00Z"):
        assert check(cohort("quant", created_utc=stamp), []) == []
    for cutoff in ("", DAY, "2025-01-03"):
        assert check(cohort("quant", data_cutoff=cutoff), []) == []
    assert check(cohort("quant", day="2025-01-04"), []) == []
    summer = "2025-07-01"
    assert check(cohort("quant", day=summer, created_utc=summer + "T07:06:59Z"), [])
    assert check(cohort("quant", day=summer, created_utc=summer + "T07:07:00Z"), []) == []
    all_rows = [r for e in VERSIONS for r in cohort(e)]
    assert check(all_rows, cards(created_utc=DAY + "T08:07:00Z")) == all_rows


def test_backtest_house_matches_replay_run_id():
    from lab.run_learning import backtest_house
    rows = [r for e in BT for r in cohort(e, created_utc="2026-12-05T17:00:00Z")]
    house = backtest_house(rows, [{"ticker": t} for t in sorted(TICKERS)], "T")
    assert len(house) == len(TICKERS)
    assert check(rows, house, "backtest") == rows + house
    assert check(rows, house, "live") == []
    assert check(rows + cohort("news"), house, "backtest") == rows


def test_legacy_weights_and_calibration_cannot_be_loaded():
    for key in ("weights_id", "calibration_id"):
        legacy = {key: "2026-12-04"}
        previous = {key: "2026-12-04|earnings-paused-v2"}
        current = {key: "2026-12-04" + POLICY_SUFFIX}
        assert current_learning([legacy, previous, current, {}], key) == [current]
        assert current_learning([legacy, previous], key) == []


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
