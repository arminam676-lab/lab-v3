import numpy as np
import pandas as pd

from lab.scoring import decision_track, engine_track, new_weights, outcomes


def hist():
    idx = pd.bdate_range("2026-10-01", "2026-12-31")
    h = {"SPY": pd.DataFrame({"close": np.linspace(100, 110, len(idx))}, idx)}
    # A rises fastest, E falls: a perfect ranking is A > B > C > D > E
    for k, t in enumerate("ABCDE"):
        h[t] = pd.DataFrame({"close": np.linspace(100, 100 * (1.3 - 0.1 * k), len(idx))}, idx)
    return h


HOLD = [{"ticker": t, "price_ticker": t, "currency": "USD"} for t in "ABCDE"]


def test_outcomes_need_the_full_horizon():
    o = outcomes(hist(), HOLD, {"2026-11-02": "2026-10-30", "2026-12-30": "2026-12-29"}, set(), "T")
    assert {x["horizon_days"] for x in o} == {5, 20}
    assert all(x["date"] == "2026-11-02" for x in o)          # the late date has not matured yet
    a20 = next(x for x in o if x["ticker"] == "A" and x["horizon_days"] == 20)
    assert a20["excess_return_pct"] > 0 and a20["from_date"] == "2026-10-30"
    assert outcomes(hist(), HOLD, {"2026-11-02": "2026-10-30"}, {x["outcome_id"] for x in o}, "T") == []


def scores(day, good=True):
    vals = dict(zip("ABCDE", (90, 70, 50, 30, 10) if good else (10, 30, 50, 70, 90)))
    return [{"asof_date": day, "engine": e, "ticker": t, "status": "RAW", "raw_score": v,
             "prob_beat_spy_20d": None} for e in ("quant", "macro") for t, v in vals.items()]


def test_track_and_weights():
    days = {d.strftime("%Y-%m-%d"): (d - pd.offsets.BDay(1)).strftime("%Y-%m-%d")
            for d in pd.bdate_range("2026-10-05", "2026-11-20")}
    o = outcomes(hist(), HOLD, days, set(), "T")
    sc = [s for d in days for s in scores(d)]
    for s in sc:                                   # make macro backwards
        if s["engine"] == "macro":
            s["raw_score"] = 100 - s["raw_score"]
    t = {(r["who"], r["horizon_days"]): r for r in engine_track(sc, o, "2026-12-31", "T")}
    assert t[("quant", 20)]["avg_rank_corr"] == 1.0 and t[("macro", 20)]["avg_rank_corr"] == -1.0
    assert t[("news", 20)]["n_days"] == 0
    w = new_weights(list(t.values()), "2026-12-31", "T")
    assert w["quant"] > 0.25 > w["macro"] and abs(sum(w[e] for e in ("quant", "fundamental", "macro", "news")) - 1) < 1e-3
    assert 0 < w["evidence_share"] < 0.5


def test_no_evidence_keeps_equal_votes():
    w = new_weights([], "2026-12-07", "T")
    assert w["quant"] == w["news"] == 0.25 and w["evidence_share"] == 0


def test_decision_track():
    o = outcomes(hist(), HOLD, {"2026-11-02": "2026-10-30"}, set(), "T")
    dec = [{"role": "CIO", "stance": "UP", "decision_date": "2026-11-02", "ticker": "A"},
           {"role": "CIO", "stance": "DOWN", "decision_date": "2026-11-02", "ticker": "E"},
           {"role": "PM_A", "stance": "UP", "decision_date": "2026-11-02", "ticker": "E"}]
    t = {(r["who"], r["horizon_days"]): r for r in decision_track(dec, o, "2026-12-31", "T")}
    assert t[("CIO", 20)]["hit_rate_pct"] == 100.0 and t[("PM_A", 20)]["hit_rate_pct"] == 0.0


def test_backtest_days_count_half():
    live = {"who": "quant", "kind": "engine_live", "horizon_days": 20, "n_days": 0, "avg_rank_corr": None}
    bt = {"who": "quant", "kind": "engine_backtest", "horizon_days": 20, "n_days": 120, "avg_rank_corr": 0.1}
    bt["n_blocks"] = 24                        # 120 back-test days spaced 4 apart = 24 separate periods
    w = new_weights([live, bt], "d", "T")
    assert w["evidence_share"] == 0.5          # 24 back-test periods count as 12, the prior is 12
    assert w["quant"] == 0.625                 # half equal vote + half all-evidence (only quant has evidence)


def test_outcomes_start_at_the_next_open():
    h = hist()
    for t in h:                                          # opens 1% above the previous close
        h[t]["open"] = h[t]["close"].shift(1) * 1.01
    hold = HOLD + [{"ticker": "L", "price_ticker": "A", "currency": "USD", "market": "LSE"}]
    o = {(x["ticker"], x["horizon_days"]): x for x in outcomes(h, hold, {"2026-11-02": "2026-10-30"}, set(), "T")}
    a = o[("A", 20)]
    assert a["from_date"] == "2026-11-02" and a["outcome_id"].endswith("|v3")
    p0 = h["A"].loc["2026-11-02", "open"]
    to = h["A"].index[h["A"].index.get_loc(pd.Timestamp("2026-11-02")) + 19]
    assert a["to_date"] == to.strftime("%Y-%m-%d")
    assert abs(a["stock_return_pct"] - round(100 * (h["A"].loc[to, "close"] / p0 - 1), 3)) < 1e-9
    assert o[("L", 20)]["from_date"] == "2026-11-03"     # London fills at the next day's open


def test_london_benchmark_starts_when_the_stock_does():
    h = hist()
    for t in h:
        h[t]["open"] = h[t]["close"].shift(1) * 1.01
    hold = HOLD + [{"ticker": "L", "price_ticker": "A", "currency": "USD", "market": "LSE"}]
    o = {(x["ticker"], x["horizon_days"]): x for x in outcomes(h, hold, {"2026-11-02": "2026-10-30"}, set(), "T")}
    spy = h["SPY"]
    end = spy.index[spy.index.get_loc(pd.Timestamp("2026-11-02")) + 19]
    us = round(100 * (spy.loc[end, "close"] / spy.loc["2026-11-02", "open"] - 1), 3)
    uk = round(100 * (spy.loc[end, "close"] / spy.loc["2026-11-02", "close"] - 1), 3)
    assert o[("A", 20)]["spy_return_pct"] == us           # US: SPY from its open on the fill day
    assert o[("L", 20)]["spy_return_pct"] == uk           # London fills 3 Nov: SPY from its 2 Nov close
    assert o[("L", 20)]["to_date"] == o[("A", 20)]["to_date"]


def test_lagging_stock_prices_are_retried_not_stored_short():
    h = hist()
    h["A"] = h["A"].loc[:"2026-11-20"]                   # A's rows stop before the 20-day end (1 Dec)
    o = outcomes(h, HOLD, {"2026-11-02": "2026-10-30"}, set(), "T")
    assert ("A", 20) not in {(x["ticker"], x["horizon_days"]) for x in o}
    assert ("A", 5) in {(x["ticker"], x["horizon_days"]) for x in o}
    assert ("B", 20) in {(x["ticker"], x["horizon_days"]) for x in o}


def test_london_holiday_at_the_end_is_accepted():
    idx = pd.bdate_range("2026-10-01", "2026-12-31")
    h = hist()
    l_idx = idx[idx != pd.Timestamp("2026-12-25")]       # London closed (as is New York, in reality)
    h["LX"] = pd.DataFrame({"close": np.linspace(100, 120, len(l_idx))}, l_idx)
    hold = [{"ticker": "LX", "price_ticker": "LX", "currency": "USD", "market": "LSE"}]
    from lab.scoring import _end_is_current
    assert _end_is_current(h, hold[0], pd.Timestamp("2026-12-25"), "2026-12-24")
    gap = h["LX"].drop(pd.Timestamp("2026-12-23"))
    h["LX"] = gap
    assert not _end_is_current(h, hold[0], pd.Timestamp("2026-12-23"), "2026-12-22")


def test_old_method_outcomes_are_ignored():
    from lab.scoring import current_outcomes
    rows = [{"outcome_id": "2026-11-02|A|20|v2"}, {"outcome_id": "2026-11-02|A|20|v3"}]
    assert current_outcomes(rows) == rows[1:]


def test_overlapping_days_count_as_periods_not_days():
    days = {d.strftime("%Y-%m-%d"): (d - pd.offsets.BDay(1)).strftime("%Y-%m-%d")
            for d in pd.bdate_range("2026-10-05", "2026-11-20")}
    o = outcomes(hist(), HOLD, days, set(), "T")
    t = {(r["who"], r["horizon_days"]): r for r in engine_track([s for d in days for s in scores(d)], o, "2026-12-31", "T")}
    q = t[("quant", 20)]
    assert q["n_days"] > 20 and q["n_blocks"] <= 3 and "independent" in q["note"]
    live = new_weights([q], "2026-12-31", "T")
    assert live["evidence_share"] == round(q["n_blocks"] / (q["n_blocks"] + 12), 3)
