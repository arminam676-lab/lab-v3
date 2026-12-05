import numpy as np
import pandas as pd

from lab.scoring import engine_track, outcomes

HOLD = [{"ticker": t, "price_ticker": t, "currency": "USD"} for t in "ABCDE"]


def hist(drop_last_for=None):
    idx = pd.bdate_range("2026-10-01", "2026-12-31")
    h = {"SPY": pd.DataFrame({"close": np.linspace(100, 110, len(idx))}, idx)}
    for k, t in enumerate("ABCDE"):
        h[t] = pd.DataFrame({"close": np.linspace(100, 100 * (1.3 - 0.1 * k), len(idx))}, idx)
    if drop_last_for:
        t, day = drop_last_for
        h[t] = h[t].drop(pd.Timestamp(day))
    return h


def one(rows, t, h):
    return next(x for x in rows if x["ticker"] == t and x["horizon_days"] == h)


def test_missing_end_close_cuts_spy_to_the_same_day_then_is_revised():
    full = outcomes(hist(), HOLD, {"2026-11-02": "2026-10-30"}, set(), "T")
    end = one(full, "A", 20)["to_date"]
    short = outcomes(hist(("A", end)), HOLD, {"2026-11-02": "2026-10-30"}, set(), "T")
    a = one(short, "A", 20)
    assert a["to_date"] < end                                  # stock ended a day early ...
    spy = hist()["SPY"]["close"]
    spy_to_same_day = 100 * (float(spy.loc[a["to_date"]]) / float(spy.loc[a["from_date"]]) - 1)
    assert abs(a["spy_return_pct"] - round(spy_to_same_day, 3)) < 1e-6   # ... and so did the S&P 500
    # later the missing close arrives: the same row id is recomputed with the full window
    stored = {x["outcome_id"]: x for x in short}
    revised = outcomes(hist(), HOLD, {"2026-11-02": "2026-10-30"}, stored, "T")
    assert [x["ticker"] for x in revised] == ["A"] and one(revised, "A", 20)["to_date"] == end
    # complete rows are never touched again
    assert outcomes(hist(), HOLD, {"2026-11-02": "2026-10-30"}, {x["outcome_id"]: x for x in full}, "T") == []


def test_20_day_chance_not_judged_at_5_days():
    days = {"2026-11-02": "2026-10-30"}
    o = outcomes(hist(), HOLD, days, set(), "T")
    sc = [{"asof_date": "2026-11-02", "engine": "quant", "ticker": t, "status": "OK", "raw_score": 50,
           "prob_beat_spy_20d": 60} for t in "ABCDE"]
    t = {r["horizon_days"]: r for r in engine_track(sc, o, "2026-12-31", "T") if r["who"] == "quant"}
    assert t[5]["brier"] is None and t[20]["brier"] is not None
