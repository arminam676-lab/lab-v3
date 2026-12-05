import numpy as np
import pandas as pd

from lab import run_learning
from lab.engines.quant import QuantEngine
from lab.scoring import OUTCOME_COLUMNS, TRACK_COLUMNS, WEIGHT_COLUMNS
from tests.test_books import FakeClient


def test_learning_step_end_to_end(monkeypatch):
    idx = pd.bdate_range("2026-10-01", "2026-12-31")
    hist = {"SPY": pd.DataFrame({"close": np.linspace(100, 110, len(idx))}, idx)}
    hold = [{"ticker": t, "price_ticker": t, "currency": "USD"} for t in "ABCDE"]
    for k, t in enumerate("ABCDE"):
        hist[t] = pd.DataFrame({"close": np.linspace(100, 100 * (1.3 - 0.1 * k), len(idx))}, idx)
    monkeypatch.setattr(run_learning, "load_holdings", lambda: hold)
    head = ["row_id", "asof_date", "ticker", "engine", "status", "raw_score", "prob_beat_spy_20d", "engine_version", "run_id", "created_utc", "data_cutoff"]
    rows = [[f"2026-11-02|quant|{t}", "2026-11-02", t, "quant", "OK", v, v, QuantEngine.version, "run", "2026-11-02T06:15:00Z", "2026-10-30"] for t, v in zip("ABCDE", (90, 70, 50, 30, 10))]
    tabs = {"ENGINE_SCORES": [head] + rows, "CARDS": [["card_id", "asof_date", "ticker", "house_score"]],
            "DECISIONS": [["decision_id", "decision_date", "role", "ticker", "stance"],
                          ["x", "2026-11-02", "CIO", "A", "UP"]],
            "OUTCOMES": [OUTCOME_COLUMNS], "COMBINER_WEIGHTS": [WEIGHT_COLUMNS],
            "ENGINE_TRACK": [TRACK_COLUMNS]}
    r = run_learning.run("2026-12-31", FakeClient(tabs), hist, "T", reweight=False)
    assert len(r["outcomes"]) == 10
    t = {(x["who"], x["horizon_days"]): x for x in r["track"]}
    assert t[("quant", 20)]["avg_rank_corr"] == 1.0 and t[("quant", 20)]["brier"] is not None
    assert t[("CIO", 20)]["hit_rate_pct"] == 100.0
    assert r["weights"] is not None            # first run ever writes a weights row
    assert all(set(TRACK_COLUMNS) <= set(x) for x in r["track"])


def test_original_and_replay_not_counted_twice(monkeypatch):
    from tests.test_earnings_policy import cohort, cards, DAY, TICKERS
    from lab.earnings_policy import VERSIONS
    from lab.schema import COLUMNS
    from lab.combiner import CARD_COLUMNS
    from lab.scoring import engine_track

    hold = [{"ticker": t, "price_ticker": t, "currency": "USD"} for t in sorted(TICKERS)]
    rows = [r for e in VERSIONS for r in cohort(e)]
    replay = [dict(r, run_id="replay") for r in rows if r["engine"] != "news"]
    grid = lambda cols, rs: [cols] + [[r.get(c, "") for c in cols] for r in rs]
    tabs = {"ENGINE_SCORES": grid(COLUMNS, rows), "BACKTEST_SCORES": grid(COLUMNS, replay),
            "CARDS": grid(CARD_COLUMNS, cards()), "OUTCOMES": [OUTCOME_COLUMNS]}
    monkeypatch.setattr(run_learning, "load_holdings", lambda: hold)
    captured = {}
    def spy(scores, *args, **kwargs):
        if kwargs.get("source") == "backtest":
            captured["backtest"] = scores
        return engine_track(scores, *args, **kwargs)
    monkeypatch.setattr(run_learning, "engine_track", spy)
    idx = pd.bdate_range("2025-01-01", "2025-03-31")
    hist = {t: pd.DataFrame({"close": np.linspace(100, 110, len(idx))}, idx)
            for t in sorted(TICKERS | {"SPY"})}
    run_learning.run("2025-03-31", FakeClient(tabs), hist, "T", reweight=True)
    assert captured["backtest"] == []
