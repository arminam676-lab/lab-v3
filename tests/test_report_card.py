import numpy as np
import pandas as pd

from lab.report_card import REPORT_COLUMNS, deflated_sharpe, report


def make(skill: float, n_days=400, tickers=10, seed=0, every=5, who="quant"):
    """Scores every `every` business days; outcomes = skill x score + noise."""
    rng = np.random.default_rng(seed)
    rows, outs = [], []
    for d in pd.bdate_range("2024-01-02", periods=n_days)[::every]:
        ds = d.strftime("%Y-%m-%d")
        for t in range(tickers):
            s = rng.uniform(0, 100)
            rows.append({"asof_date": ds, "ticker": f"T{t}", "engine": who, "status": "OK", "raw_score": s})
            for h in (5, 20):
                outs.append({"date": ds, "ticker": f"T{t}", "horizon_days": h,
                             "excess_return_pct": skill * (s - 50) / 10 + rng.normal(0, 3)})
    return rows, outs


def cell(rows, who="quant", h=20, src="backtest"):
    return next(r for r in rows if r["who"] == who and r["horizon_days"] == h and r["source"] == src)


def test_real_skill_is_helping():
    rows, outs = make(skill=1.0)
    r = cell(report({"backtest": rows}, outs, "2026-12-05", "T"))
    assert r["verdict"] == "helping" and r["avg_ic"] > 0.3 and r["top_minus_bottom_pct"] > 0
    assert set(r) == set(REPORT_COLUMNS)


def test_noise_is_no_evidence_and_backwards_is_hurting():
    rows, outs = make(skill=0.0, seed=4)
    assert cell(report({"backtest": rows}, outs, "d", "T"))["verdict"] == "no evidence yet"
    rows, outs = make(skill=-1.0, seed=5)
    assert cell(report({"backtest": rows}, outs, "d", "T"))["verdict"] == "hurting"


def test_few_periods_give_no_verdict_even_with_skill():
    rows, outs = make(skill=1.0, n_days=80, every=1)       # 80 overlapping days = about 4 periods
    r = cell(report({"backtest": rows}, outs, "d", "T"))
    assert r["verdict"] == "no evidence yet" and "need 6+" in r["note"] and r["n_periods"] <= 5
    assert r["n_days"] == 80


def test_more_tries_make_the_bar_higher():
    x = np.random.default_rng(1).normal(0.15, 0.3, 30)
    assert deflated_sharpe(x, 1, 0.2) > deflated_sharpe(x, 50, 0.2)


def test_rows_for_every_engine_house_and_horizon():
    rows, outs = make(skill=0.5)
    out = report({"backtest": rows, "live": []}, outs, "d", "T")
    assert len(out) == 2 * 5 * 2
    assert cell(out, "news", 5, "live")["note"] == "no matured results yet"


def test_run_reads_the_sheet_tabs(monkeypatch):
    from lab import report_card, run_learning
    from lab.scoring import OUTCOME_COLUMNS
    from tests.test_books import FakeClient
    rows, outs = make(skill=1.0, n_days=200)
    head = ["row_id", "asof_date", "ticker", "engine", "status", "raw_score", "prob_beat_spy_20d"]
    bt = [head] + [[f"{r['asof_date']}|{r['ticker']}", r["asof_date"], r["ticker"], "quant", "OK", r["raw_score"], ""]
                   for r in rows]
    oc = [OUTCOME_COLUMNS] + [[f"{o['date']}|{o['ticker']}|{o['horizon_days']}|v3", o["date"], o["ticker"],
                               o["horizon_days"], "", "", "", "", o["excess_return_pct"], "T"] for o in outs]
    monkeypatch.setattr(run_learning, "backtest_house", lambda *a: [])
    monkeypatch.setattr("lab.universe.load_holdings", lambda: [])
    tabs = {"ENGINE_SCORES": [head], "CARDS": [["card_id", "asof_date", "ticker", "house_score"]],
            "BACKTEST_SCORES": bt, "OUTCOMES": oc}
    out = report_card.run("2026-12-05", FakeClient(tabs), "T")
    assert cell(out)["verdict"] == "helping" and cell(out, src="live")["n_periods"] == 0


def test_registered_tries_raise_the_bar_even_when_only_one_cell_has_results():
    rows, outs = make(skill=0.3, seed=2)
    few = cell(report({"backtest": rows}, outs, "d", "T"))
    many = cell(report({"backtest": rows}, outs, "d", "T", extra_trials=200))
    assert many["n_trials"] > few["n_trials"]
    assert many["prob_real_pct"] < few["prob_real_pct"]
