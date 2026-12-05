"""Combine step tests. With a 'no edge' start the Black-Litterman answer for one stock is a
weighted average of 0 and the views, each weighted by 1 / its uncertainty, worked out by hand below."""
import csv
import io
from contextlib import redirect_stdout

import numpy as np
import pandas as pd
import pytest

from lab import combine as cmb
from lab.schema import make_row_id

DAY = "2026-12-04"
HOLD = [{"ticker": "AAA", "price_ticker": "AAA", "currency": "USD", "market": "US", "note": ""},
        {"ticker": "BBB", "price_ticker": "BBB", "currency": "USD", "market": "US", "note": ""},
        {"ticker": "UKX.L", "price_ticker": "LON:UKX", "currency": "GBX", "market": "LSE", "note": ""},
        {"ticker": "NEW", "price_ticker": "", "currency": "USD", "market": "US", "note": ""}]


def _history(n=300, seed=1):
    rng = np.random.default_rng(seed)
    days = pd.bdate_range(end="2026-12-03", periods=n)
    walk = lambda sd: pd.DataFrame({"close": 100 * np.exp(np.cumsum(rng.normal(0, sd, n)))}, index=days)
    return {"SPY": walk(0.01), "AAA": walk(0.02), "BBB": walk(0.015), "LON:UKX": walk(0.012),
            "CURRENCY:GBPUSD": pd.DataFrame({"close": 1.27}, index=days)}


def _cal(engine, slope=0.001, var=0.004, version="0.1.0"):
    # linear: score 50 -> 0%, every point above 50 -> +0.1% expected over 20 days
    return {"engine": engine, "engine_version": version,
            "excess": {"kind": "linear", "slope": slope, "intercept": -50 * slope, "residual_var": var}}


def _row(engine, ticker, status="OK", raw=70.0, version="0.1.0"):
    return {"row_id": make_row_id(DAY, engine, ticker), "engine": engine, "ticker": ticker, "status": status,
            "raw_score": raw, "engine_version": version}


def _sigma20(h, t):
    c = h[t]["close"].tail(cmb.COV_DAYS + 1).pct_change().iloc[1:]
    s = h["SPY"]["close"].tail(cmb.COV_DAYS + 1).pct_change().iloc[1:]
    return np.var((c - s).to_numpy(), ddof=1) * 20


def test_nothing_tested_yet_means_no_data_and_no_price_download():
    rows = cmb.combine(DAY, [_row("quant", "AAA")], HOLD, cals={}, history=None)   # would fail if it loaded
    assert [r["status"] for r in rows] == ["NO_DATA"] * 4
    assert all(r["expected_excess_20d_pct"] == "" for r in rows)


def test_one_view_by_hand():
    h = _history()
    rows = {r["ticker"]: r for r in cmb.combine(DAY, [_row("macro", "AAA", raw=70.0)], HOLD,
                                                {"macro": _cal("macro")}, h)}
    q, w = 0.02, 0.004                                    # (70-50) * 0.1% = +2%
    prior_var = 0.05 * _sigma20(h, "AAA")
    expected = (q / w) / (1 / prior_var + 1 / w)
    assert rows["AAA"]["status"] == "OK"
    assert rows["AAA"]["expected_excess_20d_pct"] == pytest.approx(round(100 * expected, 2))
    assert 0 < expected < q                               # pulled from 0 towards the view, not all the way
    unc = np.sqrt(1 / (1 / prior_var + 1 / w))
    assert rows["AAA"]["uncertainty_20d_pct"] == pytest.approx(round(100 * unc, 2))
    assert rows["BBB"]["status"] == "NO_DATA"


def test_two_engines_by_hand_and_surer_engine_counts_more():
    h = _history()
    cals = {"macro": _cal("macro", var=0.004), "news": _cal("news", slope=-0.001, var=0.001)}
    rows = {r["ticker"]: r for r in cmb.combine(DAY, [_row("macro", "AAA", raw=70.0), _row("news", "AAA", raw=70.0)],
                                                HOLD, cals, h)}
    prior_var = 0.05 * _sigma20(h, "AAA")
    expected = (0.02 / 0.004 + -0.02 / 0.001) / (1 / prior_var + 1 / 0.004 + 1 / 0.001)
    assert rows["AAA"]["expected_excess_20d_pct"] == pytest.approx(round(100 * expected, 2))
    assert expected < 0                                   # news (4x surer) wins the argument
    assert rows["AAA"]["engines_used"] == "macro,news"


def test_only_ok_rows_of_the_tested_version_count():
    h = _history()
    rows = [_row("macro", "AAA", status="RAW"), _row("macro", "BBB", version="0.2.0"),
            _row("macro", "UKX.L", raw=None), _row("fundamental", "AAA")]
    out = cmb.combine(DAY, rows, HOLD, {"macro": _cal("macro")}, h)
    assert [r["status"] for r in out] == ["NO_DATA"] * 4


def test_view_without_price_history_is_reported_not_guessed():
    out = {r["ticker"]: r for r in cmb.combine(DAY, [_row("macro", "NEW")], HOLD, {"macro": _cal("macro")}, _history())}
    assert out["NEW"]["status"] == "NO_DATA" and "not enough price history" in out["NEW"]["reason"]


def test_several_stocks_and_costs():
    h = _history()
    rows = [_row("macro", "AAA", raw=90.0), _row("macro", "UKX.L", raw=55.0)]
    out = {r["ticker"]: r for r in cmb.combine(DAY, rows, HOLD, {"macro": _cal("macro")}, h)}
    assert out["UKX.L"]["round_trip_cost_pct"] == 0.7      # 0.1% + 0.5% stamp duty + 0.1%
    assert out["AAA"]["round_trip_cost_pct"] == 0.1
    assert out["UKX.L"]["beats_cost"] is False             # small edge can't pay for stamp duty
    assert out["AAA"]["expected_excess_20d_pct"] > out["UKX.L"]["expected_excess_20d_pct"] > 0


def test_rows_read_back_from_csv_still_work():
    # the daily run passes rows read from the ENGINE_SCORES csv, where every value is text
    h = _history()
    text_rows = [{k: ("" if v is None else str(v)) for k, v in _row("macro", "AAA").items()}]
    out = cmb.combine(DAY, text_rows, HOLD, {"macro": _cal("macro")}, h)
    assert out[0]["status"] == "OK"


def test_daily_run_keeps_engine_scores_even_if_combine_breaks(tmp_path, monkeypatch):
    from lab import run_daily
    monkeypatch.setattr(run_daily, "OUT_DIR", tmp_path / "scores")
    monkeypatch.setattr(run_daily.run, "__defaults__", (tmp_path / "scores", None, tmp_path / "no_cal"))
    monkeypatch.setattr(cmb, "OUT_DIR", tmp_path / "combined")
    monkeypatch.setattr(cmb.write, "__defaults__", (tmp_path / "combined",))
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert run_daily.main(["--date", DAY]) == 0
    combined = list(csv.DictReader(open(tmp_path / "combined" / f"{DAY}.csv")))
    assert len(combined) == 28 and {r["status"] for r in combined} == {"NO_DATA"}

    def broken(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(cmb, "combine", broken)
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert run_daily.main(["--date", DAY]) == 0
    assert "WARNING combine step skipped" in buf.getvalue()
    assert (tmp_path / "scores" / f"{DAY}.csv").exists()
