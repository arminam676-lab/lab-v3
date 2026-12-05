"""Tests for the back-test/calibration step, the learning-agent checks and the eToro cost gate.
Expected answers are worked out by hand (shown in comments) or come from how the data was made."""
import numpy as np
import pandas as pd
import pytest

from lab.learning.backtest import evaluate, replay, replay_days
from lab.learning.calibration import MIN_ROWS, Calibrator, live_calibrator, report, walk_forward
from lab.learning.outcomes import add_outcomes, outcome, usd_closes
from lab.learning.review import attribution, closet_check
from lab.toolkit.costs import round_trip_pct, trade_cost, worth_trading


# ---------- outcomes: did it beat SPY over 20 trading days? ----------

def _hist(n=30):
    days = pd.bdate_range("2026-01-05", periods=n)
    flat = pd.DataFrame({"close": 100.0}, index=days)
    up = pd.DataFrame({"close": np.linspace(100, 110, n)}, index=days)
    down = pd.DataFrame({"close": np.linspace(100, 90, n)}, index=days)
    pence = pd.DataFrame({"close": 1000.0}, index=days)                       # 10 pounds, never moves
    fx = pd.DataFrame({"close": np.linspace(1.25, 1.30, n)}, index=days)      # pound gains on the dollar
    return days, {"SPY": flat, "UP": up, "DOWN": down, "LON:UK": pence, "CURRENCY:GBPUSD": fx}


HOLD = [{"ticker": "UP", "price_ticker": "UP", "currency": "USD"},
        {"ticker": "DOWN", "price_ticker": "DOWN", "currency": "USD"},
        {"ticker": "UK.L", "price_ticker": "LON:UK", "currency": "GBX"}]


def test_outcome_by_hand():
    days, h = _hist()
    c = usd_closes(h, HOLD)
    d0 = days[0].strftime("%Y-%m-%d")
    beat, excess, known = outcome(c, "UP", d0)
    up20 = 100 + 10 * 20 / 29                                  # linspace value on day 20
    assert beat == 1 and excess == pytest.approx(up20 / 100 - 1)
    assert known == days[20].strftime("%Y-%m-%d")
    assert outcome(c, "DOWN", d0)[0] == 0
    # flat in pence, but the pound rose against the dollar, so it beat a flat SPY in dollars
    assert outcome(c, "UK.L", d0)[0] == 1


def test_outcome_is_empty_until_20_days_have_passed():
    days, h = _hist()
    c = usd_closes(h, HOLD)
    assert outcome(c, "UP", days[10].strftime("%Y-%m-%d")) == (None, None, None)
    assert outcome(c, "NOPE", days[0].strftime("%Y-%m-%d")) == (None, None, None)


# ---------- calibration: points -> tested probability ----------

def _engine_rows(informative: bool, n_days=320, per_day=6, seed=0, engine="e"):
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2025-01-01", periods=n_days)
    recs = []
    for i, d in enumerate(days):
        for k in range(per_day):
            s = rng.uniform(0, 100)
            p = s / 100 if informative else 0.5
            recs.append({"asof_date": d.strftime("%Y-%m-%d"), "engine": engine, "ticker": f"T{k}",
                         "raw_score": s, "beat": int(rng.random() < p),
                         "known_date": (d + pd.offsets.BDay(20)).strftime("%Y-%m-%d")})
    return pd.DataFrame(recs)


def test_good_engine_is_ready_and_well_calibrated():
    rep = report(walk_forward(_engine_rows(True))).iloc[0]
    assert rep["rows_checked"] >= MIN_ROWS
    assert rep["skill"] > 0.1 and rep["auc"] > 0.7
    assert rep["verdict"] == "READY"


def test_useless_engine_is_not_ready():
    rep = report(walk_forward(_engine_rows(False))).iloc[0]
    assert rep["verdict"].startswith("NOT READY")


def test_walk_forward_never_uses_the_future():
    rows = _engine_rows(True)
    a = walk_forward(rows)
    cut = "2025-09-01"
    poisoned = rows.copy()
    poisoned.loc[poisoned["known_date"] >= cut, "beat"] = 1 - poisoned["beat"]   # rewrite the future
    b = walk_forward(poisoned)
    early = a["asof_date"] <= cut
    pd.testing.assert_series_equal(a.loc[early, "prob_wf"], b.loc[early, "prob_wf"])


def test_no_probability_before_enough_known_results():
    wf = walk_forward(_engine_rows(True))
    assert wf.loc[wf["asof_date"] == wf["asof_date"].min(), "prob_wf"].isna().all()


def test_calibrator_maps_score_to_rate():
    rng = np.random.default_rng(1)
    s = rng.uniform(0, 100, 4000)
    y = (rng.random(4000) < s / 100).astype(int)
    cal = Calibrator(s, y)
    assert cal.kind == "isotonic"
    assert cal.predict([10, 50, 90]) == pytest.approx([10, 50, 90], abs=6)
    with pytest.raises(ValueError):
        Calibrator(s[:10], y[:10])
    assert live_calibrator(_engine_rows(True), "e") is not None
    assert live_calibrator(_engine_rows(True), "other") is None


# ---------- back-test runner with a stand-in engine ----------

class _Follower:
    """Stand-in engine: scores each stock by its last 5-day move (no future data)."""
    name = "follower"

    def __init__(self, history):
        self.h = history

    def score(self, day, holdings):
        out = []
        for hh in holdings:
            px = self.h[hh["price_ticker"]]["close"]
            past = px[px.index < pd.Timestamp(day)]
            raw = float(np.clip(50 + 1000 * (past.iloc[-1] / past.iloc[-6] - 1), 0, 100))
            out.append({"asof_date": day, "engine": self.name, "ticker": hh["ticker"], "raw_score": raw,
                        "data_cutoff": past.index[-1].strftime("%Y-%m-%d")})
        return out


def test_replay_and_evaluate_end_to_end():
    days, h = _hist(80)
    dates = replay_days(h, days[10].strftime("%Y-%m-%d"), days[-1].strftime("%Y-%m-%d"), every=5)
    assert len(dates) == 14
    scores = replay([_Follower(h)], dates, HOLD)
    assert len(scores) == 14 * 3
    wf, rep, rel = evaluate(scores, h, HOLD)
    assert wf["beat"].notna().sum() > 0
    assert rep.iloc[0]["verdict"].startswith("NOT READY")   # far too few rows to trust


# ---------- learning agent: attribution ----------

def test_attribution_all_allocation():
    # lab 80% tech / 20% energy vs comparison 50/50; one stock per group, so no selection effect
    # active = (0.8*0.10 + 0.2*-0.05) - (0.5*0.10 + 0.5*-0.05) = 0.07 - 0.025 = 0.045
    s = attribution({"NVDA": .8, "BP.L": .2}, {"NVDA": .5, "BP.L": .5},
                    {"NVDA": .10, "BP.L": -.05}, {"NVDA": "tech", "BP.L": "energy"})
    assert s["total_active_return"] == pytest.approx(0.045)
    assert s["total_selection"] == pytest.approx(0.0)
    assert s["total_allocation"] + s["total_interaction"] == pytest.approx(0.045)


def test_attribution_all_selection():
    # same group weights; inside tech the lab picked NVDA (+10%) over AMD (0%)
    # active = 0.5*0.10 - 0.25*0.10 = 0.025, all from selection
    s = attribution({"NVDA": .5, "BP.L": .5}, {"NVDA": .25, "AMD": .25, "BP.L": .5},
                    {"NVDA": .10, "AMD": 0.0, "BP.L": 0.0},
                    {"NVDA": "tech", "AMD": "tech", "BP.L": "energy"})
    assert s["total_active_return"] == pytest.approx(0.025)
    assert s["total_allocation"] == pytest.approx(0.0)
    assert s["total_selection"] == pytest.approx(0.025)


def test_attribution_rejects_bad_weights():
    with pytest.raises(ValueError):
        attribution({"A": .7}, {"A": 1.0}, {"A": .1}, {"A": "x"})


# ---------- learning agent: is the lab just copying SPY? ----------

def test_closet_check():
    rng = np.random.default_rng(5)
    spy = rng.normal(0.0004, 0.01, 500)
    copy = spy + rng.normal(0, 0.0005, 500)
    own = 0.001 + 1.2 * spy + rng.normal(0, 0.01, 500)
    c = closet_check(copy, spy)
    assert c["copying_spy"] and c["r_squared"] > 0.99
    o = closet_check(own, spy)
    assert not o["copying_spy"]
    assert o["beta"] == pytest.approx(1.2, abs=0.15)
    assert o["alpha_per_period"] == pytest.approx(0.001, abs=0.0007)
    with pytest.raises(ValueError):
        closet_check(spy[:10], spy[:10])


# ---------- CIO: eToro trading costs ----------

US = {"ticker": "NVDA", "market": "US", "note": ""}
UK = {"ticker": "BP.L", "market": "LSE", "note": ""}
UK_ETF = {"ticker": "IGLN.L", "market": "LSE", "note": "gold ETF; no free price feed yet"}
CRYPTO = {"ticker": "ETH", "market": "CRYPTO", "note": ""}


def test_trade_costs_by_hand():
    assert trade_cost(US, "buy", 10_000)["total"] == pytest.approx(5.0)        # half of 0.10% spread
    uk = trade_cost(UK, "buy", 10_000)
    assert uk["stamp_duty"] == pytest.approx(50.0) and uk["total"] == pytest.approx(60.0)
    assert trade_cost(UK, "sell", 10_000)["stamp_duty"] == 0.0                # no stamp duty on selling
    assert trade_cost(UK_ETF, "buy", 10_000)["stamp_duty"] == 0.0             # ETFs exempt
    assert trade_cost(CRYPTO, "buy", 10_000)["total"] == pytest.approx(100.0)


def test_round_trips_and_gate():
    assert round_trip_pct(US) == pytest.approx(0.0010)
    assert round_trip_pct(UK) == pytest.approx(0.0070)       # 0.1% spread + 0.5% stamp + 0.1% spread
    assert round_trip_pct(CRYPTO) == pytest.approx(0.02)
    ok, why = worth_trading(UK, expected_gain=0.01)          # needs > 1.4%
    assert not ok and "not worth it" in why
    assert worth_trading(US, expected_gain=0.01)[0]          # needs > 0.2%
