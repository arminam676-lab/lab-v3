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


# ---------- calibration files: save, reload, apply in the daily run ----------

import json  # noqa: E402

from lab.learning.apply import apply_calibrations, load_calibrations  # noqa: E402
from lab.learning.backtest import save_calibrations  # noqa: E402
from lab.learning.calibration import build_calibration, excess_model, expected_excess, predict_from_dict  # noqa: E402
from lab.schema import make_row_id, validate_rows  # noqa: E402


@pytest.mark.parametrize("n,kind", [(4000, "isotonic"), (300, "logistic")])
def test_saved_calibration_gives_exactly_the_same_answers(n, kind):
    rng = np.random.default_rng(2)
    s = rng.uniform(0, 100, n)
    y = (rng.random(n) < s / 100).astype(int)
    cal = Calibrator(s, y)
    assert cal.kind == kind
    grid = np.linspace(-10, 110, 241)
    assert np.array_equal(predict_from_dict(json.loads(json.dumps(cal.to_dict())), grid), cal.predict(grid))


def test_saved_constant_calibration():
    cal = Calibrator(np.arange(150), np.ones(150))
    assert np.array_equal(predict_from_dict(cal.to_dict(), [0, 50]), cal.predict([0, 50]))


def test_excess_model_learns_the_slope():
    rng = np.random.default_rng(4)
    s = rng.uniform(0, 100, 300)
    ex = 0.0004 * (s - 50) + rng.normal(0, 0.05, 300)        # +1 point = +0.04% expected
    d = excess_model(s, ex)
    assert d["kind"] == "linear" and d["slope"] == pytest.approx(0.0004, abs=0.0002)
    assert d["residual_var"] == pytest.approx(0.05 ** 2, rel=0.25)
    big = excess_model(np.repeat(s, 2), np.repeat(ex, 2))
    assert big["kind"] == "isotonic" and np.all(np.diff(expected_excess(big, [10, 50, 90])) >= 0)


def _wf_ready(version="0.1.0"):
    rows = _engine_rows(True, engine="macro")
    rows["engine_version"] = version
    rows["excess_20d"] = np.where(rows["beat"] == 1, 0.03, -0.03)
    return rows


def test_build_calibration_only_for_ready_single_version():
    wf = walk_forward(_wf_ready())
    rep = report(wf)
    cal = build_calibration(wf, rep.iloc[0].to_dict())
    assert cal["engine"] == "macro" and cal["engine_version"] == "0.1.0" and cal["rows"] > 1000
    assert build_calibration(wf, dict(rep.iloc[0].to_dict(), verdict="NOT READY: x")) is None
    mixed = wf.copy()
    mixed.loc[mixed.index[:10], "engine_version"] = "0.0.9"
    assert build_calibration(mixed, rep.iloc[0].to_dict()) is None


def test_backtest_writes_files_only_for_ready_engines(tmp_path):
    useless = _engine_rows(False, engine="news", seed=9)
    useless["engine_version"], useless["excess_20d"] = "0.1.0", 0.0
    wf = walk_forward(pd.concat([_wf_ready(), useless], ignore_index=True))
    assert save_calibrations(wf, report(wf), tmp_path) == ["macro"]
    assert [f.name for f in (tmp_path / "calibration").iterdir()] == ["macro.json"]


def _row(engine, status, raw, version="0.1.0", ticker="AAA", prob=None):
    return {"row_id": make_row_id("2026-12-04", engine, ticker), "asof_date": "2026-12-04", "ticker": ticker,
            "engine": engine, "engine_version": version, "status": status, "raw_score": raw,
            "prob_beat_spy_20d": prob, "horizon_days": 20, "reason": "points", "data_cutoff": "2026-12-03",
            "run_id": "r", "created_utc": "t"}


def test_apply_only_changes_raw_rows_of_the_same_version(tmp_path):
    wf = walk_forward(_wf_ready())
    save_calibrations(wf, report(wf), tmp_path)
    cals = load_calibrations(tmp_path / "calibration")
    rows = [_row("macro", "RAW", 80.0), _row("macro", "RAW", 80.0, version="0.2.0", ticker="BBB"),
            _row("macro", "NO_DATA", None, ticker="CCC"), _row("quant", "OK", 60.0, prob=60.0),
            _row("news", "RAW", 80.0)]
    out = apply_calibrations(rows, cals)
    assert out[0]["status"] == "OK" and 70 < out[0]["prob_beat_spy_20d"] < 90
    assert out[0]["raw_score"] == 80.0 and "tested probability" in out[0]["reason"]
    assert out[1:] == rows[1:]                                 # everything else untouched
    assert rows[0]["status"] == "RAW"                          # input rows are not modified
    problems = validate_rows(out[:1], ["AAA"], "2026-12-04")
    assert [p for p in problems if "have no row" not in p] == []  # converted row passes the shared checks


def test_no_files_means_nothing_changes(tmp_path):
    rows = [_row("macro", "RAW", 80.0)]
    assert apply_calibrations(rows, load_calibrations(tmp_path / "missing")) == rows
    assert load_calibrations(tmp_path) == {}


def test_file_name_must_match_engine(tmp_path):
    (tmp_path / "macro.json").write_text(json.dumps({"engine": "news"}))
    with pytest.raises(ValueError):
        load_calibrations(tmp_path)
