import numpy as np
import pandas as pd

from lab.human_calls import HUMAN_REPORT_COLUMNS, engine_calls, judged_calls, normalise_call, passes, report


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
    # "right" = beat the average holding, so saying UP to everything is a coin flip, not skill
    assert 40 < you["hit_rate_pct"] < 60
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
    outs = [{"date": "2026-12-07", "ticker": "A", "horizon_days": 20, "stock_return_pct": 1.0},
            {"date": "2026-12-07", "ticker": "B", "horizon_days": 20, "stock_return_pct": -1.0}]
    assert len(judged_calls(calls, outs, {}, 20)) == 1


def test_fair_test_does_not_reward_saying_up_in_a_rising_market():
    """Engines rank well; Armin mostly says UP in a rising market. His hit rate can look higher,
    but the fair test (UP picks minus DOWN picks) must side with the engines."""
    calls, outs, cards = world(you_skill=0.0, eng_skill=0.8, seed=7)
    rng = np.random.default_rng(1)
    for c in calls:
        c["call"] = "UP" if rng.random() < 0.85 else "DOWN"
    rows = report(calls, outs, cards, "d", "T")
    assert cell(rows, "engines_same_calls")["verdict"] == "beats the comparison"
    assert cell(rows, "you_vs_engines")["verdict"] == "worse than the comparison"


def test_committee_is_judged_on_beating_the_sp500_where_it_took_a_view():
    calls = [{"date": "2026-12-07", "ticker": "A", "call": "UP", "status": "ON_TIME"},
             {"date": "2026-12-07", "ticker": "B", "call": "UP", "status": "ON_TIME"}]
    outs = [{"date": "2026-12-07", "ticker": "A", "horizon_days": 20, "stock_return_pct": 3.0, "excess_return_pct": -1.0},
            {"date": "2026-12-07", "ticker": "B", "horizon_days": 20, "stock_return_pct": 2.0, "excess_return_pct": 1.0}]
    decisions = [{"decision_date": "'2026-12-07", "role": "CIO", "ticker": "A", "stance": "DOWN"},
                 {"decision_date": "2026-12-07", "role": "CIO", "ticker": "HOLD", "stance": ""},
                 {"decision_date": "2026-12-07", "role": "PM_A", "ticker": "B", "stance": "DOWN"}]
    com = cell(report(calls, outs, [], "d", "T", decisions), "you_vs_committee")
    assert com["n_calls"] == 1                           # only A: the CIO's view; PM rows and HOLD ignored
    assert com["hit_rate_pct"] == 0.0 and com["compare_hit_rate_pct"] == 100.0


def test_five_point_labels_and_no_call():
    assert normalise_call({"call": "Strong UP"}) == ("UP", True)
    assert normalise_call({"call": "DOWN", "confidence": "STRONG"}) == ("DOWN", True)
    assert normalise_call({"call": "UP", "confidence": "NORMAL"}) == ("UP", False)
    assert normalise_call({"call": "No call"}) == ("NO_CALL", False)
    assert normalise_call({"call": "NO_CALL"}) == ("NO_CALL", False)
    assert normalise_call({"call": ""}) == ("", False)


def test_right_means_better_or_worse_than_the_average_holding():
    """Everything rose; A rose least. DOWN on A is right even though A went up."""
    calls = [{"date": "2026-12-07", "ticker": "A", "call": "DOWN", "status": "ON_TIME"},
             {"date": "2026-12-07", "ticker": "B", "call": "No call", "status": "ON_TIME"}]
    outs = [{"date": "2026-12-07", "ticker": t, "horizon_days": 5, "stock_return_pct": r}
            for t, r in [("A", 1.0), ("B", 3.0), ("C", 5.0)]]
    j = judged_calls(calls, outs, {}, 5)
    assert len(j) == 1 and j[0]["you_right"] is True
    assert passes(calls) == 1


def test_more_than_three_strong_calls_count_as_normal():
    day = [{"date": "2026-12-07", "ticker": t, "call": "Strong UP", "status": "ON_TIME"} for t in "ABCD"]
    ok = [{"date": "2026-12-08", "ticker": t, "call": "Strong DOWN", "status": "ON_TIME"} for t in "ABC"]
    outs = [{"date": d, "ticker": t, "horizon_days": 5, "stock_return_pct": r}
            for d in ("2026-12-07", "2026-12-08") for t, r in zip("ABCDE", (1, 2, 3, 4, -9))]
    j = judged_calls(day + ok, outs, {}, 5)
    assert not any(r["strong"] for r in j if r["date"] == "2026-12-07")
    assert all(r["strong"] for r in j if r["date"] == "2026-12-08")


def test_strong_and_normal_groups_and_5_day_headline_first():
    calls, outs, cards = world(0.5, 0.0)
    for i, c in enumerate(calls):
        c["confidence"] = "STRONG" if i % 10 < 3 else "NORMAL"
    rows = report(calls, outs, cards, "d", "T")
    assert rows[0]["group"] == "you_vs_engines" and rows[0]["horizon_days"] == 5
    assert cell(rows, "you_strong")["n_calls"] > 0 and cell(rows, "you_normal")["n_calls"] > 0


def test_decision_filter_helps_when_the_human_adds_information():
    """Engines are weakly right, Armin is right more often: agreeing calls should rank better."""
    calls, outs, cards = world(you_skill=0.7, eng_skill=0.3, seed=11)
    f = cell(report(calls, outs, cards, "d", "T"), "decision_filter", h=5)
    assert f["n_calls"] > 0 and f["verdict"] == "beats the comparison"


def test_decision_filter_fresh_ignores_the_learning_period():
    calls, outs, cards = world(you_skill=0.7, eng_skill=0.3, seed=11)   # all dates in 2025-26
    f = cell(report(calls, outs, cards, "d", "T"), "decision_filter_fresh", h=5)
    assert f["n_calls"] == 0 and f["verdict"] == "no evidence yet"
