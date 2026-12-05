import numpy as np
import pandas as pd

from lab.human_calls import HUMAN_REPORT_COLUMNS, engine_calls, judged_calls, report


def world(you_skill: float, eng_skill: float, n_days=300, tickers=10, seed=0, status="ON_TIME"):
    """Each stock has a true direction; Armin and the engines see it with some skill."""
    rng = np.random.default_rng(seed)
    calls, outs, cards = [], [], []
    for d in pd.bdate_range("2025-01-02", periods=n_days)[::3]:
        ds = d.strftime("%Y-%m-%d")
        for t in range(tickers):
            ret = rng.normal(0.5, 5)                      # a gently rising market
            up = ret > 0
            you_up = up if rng.random() < you_skill else rng.random() < 0.5
            house = (70 if up else 30) if rng.random() < eng_skill else rng.uniform(0, 100)
            calls.append({"date": f"'{ds}", "ticker": f"T{t}", "call": "UP" if you_up else "DOWN",
                          "confidence": "2", "status": status})
            cards.append({"asof_date": ds, "ticker": f"T{t}", "house_score": house + t * 0.01})
            for h in (5, 20):
                outs.append({"date": ds, "ticker": f"T{t}", "horizon_days": h, "stock_return_pct": ret})
    return calls, outs, cards


def cell(rows, group, h=20):
    return next(r for r in rows if r["group"] == group and r["horizon_days"] == h)


def test_skilled_human_beats_always_up():
    calls, outs, cards = world(you_skill=0.5, eng_skill=0.0)
    rows = report(calls, outs, cards, "2026-12-12", "T")
    you = cell(rows, "you")
    assert you["verdict"] == "beats the comparison" and you["edge_pct"] > 0
    assert set(you) == set(HUMAN_REPORT_COLUMNS)
    assert cell(rows, "disagree")["hit_rate_pct"] > cell(rows, "disagree")["compare_hit_rate_pct"]


def test_always_up_guesser_gets_no_credit_in_a_rising_market():
    calls, outs, cards = world(you_skill=0.0, eng_skill=0.0, seed=3)
    for c in calls:
        c["call"] = "UP"
    you = cell(report(calls, outs, cards, "d", "T"), "you")
    assert you["hit_rate_pct"] > 50                      # looks good on its own...
    assert abs(you["edge_pct"]) < 0.01                   # ...but no better than always UP
    assert you["verdict"] != "beats the comparison"


def test_late_calls_and_unmatured_outcomes_are_not_judged():
    calls, outs, cards = world(0.5, 0.5, status="LATE")
    rows = report(calls, outs, cards, "d", "T")
    assert cell(rows, "you")["n_calls"] == 0 and cell(rows, "you")["verdict"] == "no evidence yet"
    calls, _, cards = world(0.5, 0.5)
    assert cell(report(calls, [], cards, "d", "T"), "you")["n_calls"] == 0


def test_engine_calls_split_each_day_at_the_middle():
    cards = [{"asof_date": "2026-12-07", "ticker": t, "house_score": v} for t, v in
             [("A", 80), ("B", 60), ("C", 40), ("D", 20), ("E", "")]]
    e = engine_calls(cards)
    assert e[("2026-12-07", "A")] == "UP" and e[("2026-12-07", "D")] == "DOWN" and ("2026-12-07", "E") not in e


def test_few_periods_give_no_verdict():
    calls, outs, cards = world(0.9, 0.0, n_days=30)
    you = cell(report(calls, outs, cards, "d", "T"), "you")
    assert you["n_periods"] < 6 and you["verdict"] == "no evidence yet"


def test_duplicate_calls_count_once():
    calls = [{"date": "2026-12-07", "ticker": "A", "call": "UP", "status": "ON_TIME"}] * 2
    outs = [{"date": "2026-12-07", "ticker": "A", "horizon_days": 20, "stock_return_pct": 1.0}]
    assert len(judged_calls(calls, outs, {}, 20)) == 1
