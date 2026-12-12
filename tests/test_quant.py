"""Quant engine tests on made-up prices shaped exactly like the Sheet's HISTORY tab."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from lab.data.history import parse_history
from lab.engines.quant import QuantEngine
from lab.schema import validate_rows

HOLD = [
    {"ticker": "AAA", "price_ticker": "AAA", "currency": "USD"},
    {"ticker": "BBB", "price_ticker": "BBB", "currency": "USD"},
    {"ticker": "CCC", "price_ticker": "CCC", "currency": "USD"},
    {"ticker": "DDD", "price_ticker": "DDD", "currency": "USD"},
    {"ticker": "RR.L", "price_ticker": "LON:RR", "currency": "GBX"},
    {"ticker": "ETH", "price_ticker": "CURRENCY:ETHUSD", "currency": "USD"},
    {"ticker": "ANT", "price_ticker": "", "currency": "USD"},
]


def fake_history_grid(n_days=500, seed=1):
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2024-12-02", periods=n_days)
    serials = [(d.date() - date(1899, 12, 30)).days + 0.667 for d in days]
    blocks, names = [], ["SPY", "AAA", "BBB", "CCC", "DDD", "LON:RR"]
    for _ in names:
        close = 100 * np.exp(np.cumsum(rng.normal(0, 0.015, n_days)))
        op = close * (1 + rng.normal(0, 0.003, n_days))
        hi, lo = np.maximum(op, close) * 1.005, np.minimum(op, close) * 0.995
        vol = rng.integers(1e5, 1e6, n_days)
        blocks.append(list(zip(serials, op, hi, lo, close, vol)))
    eth = 3000 * np.exp(np.cumsum(rng.normal(0, 0.03, n_days)))
    fx = 1.27 + np.cumsum(rng.normal(0, 0.002, n_days))
    head1 = sum([[n, "", "", "", "", ""] for n in names], []) + ["CURRENCY:ETHUSD", "", "", "CURRENCY:GBPUSD", ""]
    head2 = ["Date", "Open", "High", "Low", "Close", "Volume"] * len(names) + ["Date", "Close", "", "Date", "Close"]
    rows = [head1, head2]
    for i in range(n_days):
        r = []
        for b in blocks:
            r += list(b[i])
        r += [serials[i], eth[i], "", serials[i], fx[i]]
        rows.append(r)
    return rows, days


def test_parse_history_reads_blocks():
    grid, days = fake_history_grid(n_days=50)
    h = parse_history(grid)
    assert set(h) == {"SPY", "AAA", "BBB", "CCC", "DDD", "LON:RR", "CURRENCY:ETHUSD", "CURRENCY:GBPUSD"}
    assert len(h["AAA"]) == 50 and h["AAA"].index[0] == days[0]
    assert h["CURRENCY:ETHUSD"]["open"].isna().all()


@pytest.fixture(scope="module")
def scored():
    grid, days = fake_history_grid()
    asof = (days[-1] + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    return asof, days, QuantEngine(history=parse_history(grid)).score(asof, HOLD)


def test_quant_scores_full_history_stocks_and_skips_others(scored):
    asof, days, rows = scored
    by = {r["ticker"]: r for r in rows}
    for t in ("AAA", "BBB", "CCC", "DDD", "RR.L"):
        assert by[t]["status"] == "OK", by[t]["reason"]
        assert 0 <= by[t]["prob_beat_spy_20d"] <= 100
        assert by[t]["data_cutoff"] == days[-1].strftime("%Y-%m-%d")
        assert "AUC" in by[t]["reason"]
    assert by["ETH"]["status"] == "NO_DATA" and by["ETH"]["prob_beat_spy_20d"] is None
    assert by["ANT"]["status"] == "NO_DATA"


def test_quant_rows_pass_the_shared_checks(scored):
    asof, _, rows = scored
    other = [dict(r, engine=e, row_id=f"{asof}|{e}|{r['ticker']}", status="NOT_BUILT", prob_beat_spy_20d=None, raw_score=None)
             for e in ("fundamental", "macro", "news") for r in rows]
    full = [dict(r, run_id="r", created_utc="x") for r in rows + other]
    assert validate_rows(full, [h["ticker"] for h in HOLD], asof) == []


def test_quant_never_uses_the_scoring_day_itself():
    grid, days = fake_history_grid()
    asof = days[-1].strftime("%Y-%m-%d")  # scoring the last day: its own close must not be used
    rows = QuantEngine(history=parse_history(grid)).score(asof, HOLD[:1])
    assert rows[0]["data_cutoff"] == days[-2].strftime("%Y-%m-%d")


def test_stale_history_gives_no_score():
    grid, days = fake_history_grid(n_days=300)
    asof = (days[-1] + pd.Timedelta(days=30)).strftime("%Y-%m-%d")
    rows = QuantEngine(history=parse_history(grid)).score(asof, HOLD[:2])
    assert all(r["status"] == "NO_DATA" and "stale" in r["reason"] for r in rows)


# ---------- honest checking (v0.2) ----------

def test_quant_reports_untouched_check_and_placebo(scored):
    asof, days, rows = scored
    r = next(x for x in rows if x["ticker"] == "AAA")["reason"]
    assert "untouched check AUC" in r and "placebo" in r and "within-day" in r
    assert "separate 20-day periods" in r and len(r) <= 300 and r.rstrip().endswith(")")


def test_describe_fit_states_how_few_periods_back_the_check():
    from lab.engines.quant import describe_fit
    fit = {"report_auc": 0.47, "report_within_day_auc": 0.52, "report_periods": 2, "report_days": 40,
           "placebo_auc": 0.49, "leak_warning": False, "tune_auc": 0.55, "tune_windows": 3}
    line = describe_fit(fit)
    assert "0.47 pooled, within-day 0.52" in line
    assert "only 2 separate 20-day periods: too few to tell from chance" in line
    assert "optimistic" in line


def test_within_day_auc_ignores_whole_group_timing():
    """A score that only says 'today everyone wins' gets a perfect pooled AUC but 0.50 within each day."""
    from lab.engines.quant import _auc, within_day_auc
    days = pd.bdate_range("2025-01-01", periods=10)
    idx = pd.MultiIndex.from_product([days, ["A", "B", "C", "D"]], names=["datetime", "instrument"])
    good_day = np.repeat(np.arange(10) % 2 == 0, 4)
    inst = np.tile([0, 1, 2, 3], 10)
    # good days: A, B, C beat the S&P and D does not; bad days: only A does
    y = pd.Series(np.where(good_day, (inst < 3), (inst == 0)).astype(float), idx)
    p_timing = np.where(good_day, 0.9, 0.1)     # knows which days are good, nothing about which stock
    assert _auc(y, p_timing) > 0.5
    wd, n = within_day_auc(y, p_timing)
    assert n == 10 and wd == pytest.approx(0.5)
    wd, _ = within_day_auc(y, np.where(y == 1, 0.8, 0.2))
    assert wd == pytest.approx(1.0)


def test_fit_honestly_keeps_report_window_out_of_training():
    from lab.engines.quant import HORIZON, REPORT_DAYS, TUNE_DAYS, TUNE_WINDOWS
    from lab.validation import EMBARGO_DAYS, walk_forward
    label_known = pd.bdate_range("2025-01-01", periods=480)
    tunes, report = walk_forward(label_known, TUNE_WINDOWS, TUNE_DAYS, REPORT_DAYS, HORIZON + EMBARGO_DAYS, 120)
    assert len(tunes) == TUNE_WINDOWS and len(report[1]) == REPORT_DAYS
    pos = {d: i for i, d in enumerate(label_known)}
    for train_end, win in tunes + [report]:
        assert pos[win[0]] - pos[train_end] > HORIZON + EMBARGO_DAYS   # purge + embargo before every window
    assert tunes[-1][1][-1] < report[1][0]                              # tuning never touches the report window


def test_short_history_drops_report_window_then_gives_up():
    from lab.validation import walk_forward
    tunes, report = walk_forward(pd.bdate_range("2025-01-01", periods=200), 3, 30, 40, 25, 120)
    assert tunes and report is None
    assert walk_forward(pd.bdate_range("2025-01-01", periods=150), 3, 30, 40, 25, 120) == ([], None)


def _overlapping_panel(seed=0, n=500, k=8):
    """Smooth signals + overlapping 20-day answers, nothing truly predictable."""
    rng = np.random.default_rng(seed)
    days, frames = pd.bdate_range("2024-01-02", periods=n), []
    for i in range(k):
        s = pd.Series(rng.normal(0, 0.01, n), days)
        f = pd.DataFrame({"m20": s.rolling(20).sum(), "m60": s.rolling(60).sum(), "v20": s.rolling(20).std()})
        f["y"] = (s[::-1].rolling(20).sum()[::-1].shift(-1) > 0).astype(float)
        f.iloc[-21:, -1] = np.nan
        f["instrument"] = f"S{i}"
        f.index.name = "datetime"
        frames.append(f.reset_index())
    d = pd.concat(frames).set_index(["datetime", "instrument"]).sort_index().dropna(subset=["m60"])
    return d.drop(columns="y"), d["y"]


def test_placebo_catches_a_leaky_split_and_passes_an_honest_one():
    from lab.engines.quant import placebo_auc
    from lab.validation import PLACEBO_ALERT_AUC
    X, y = _overlapping_panel()
    dates = X.index.get_level_values("datetime")
    rng = np.random.default_rng(0)
    shuffled = rng.random(len(X)) < 0.7                     # the classic mistake: random rows, not time order
    leaky = placebo_auc(X, y, shuffled, ~shuffled, rounds=100)
    u = sorted(set(dates[y.notna().to_numpy()]))
    honest = placebo_auc(X, y, dates <= u[-66], dates >= u[-40], rounds=100)   # walk-forward with a 25-day gap
    assert leaky > PLACEBO_ALERT_AUC > honest
