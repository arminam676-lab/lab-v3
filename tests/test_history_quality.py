"""Bad bars must be visible without poisoning training, fills or outcomes."""
from datetime import date

import numpy as np
import pandas as pd

from lab.data.history import parse_history, quality_summary, quarantined, serial_to_date
from lab.engines.quant import build_panel
from lab.ledger import usd_bar, trend_signal
from lab.scoring import outcomes
from lab.combiner import volatility_20d

FIELDS = ["Date", "Open", "High", "Low", "Close", "Volume"]


def serial(d):
    return (pd.Timestamp(d).date() - date(1899, 12, 30)).days + .667


def grid(rows, ticker="A"):
    return [[ticker], FIELDS] + rows


def test_bad_fields_are_quarantined_and_valid_dates_preserved():
    d = "2026-03-02"
    rows = [[serial(d), 131.2, 120.3, 107.2, 114.7, 8629626],
            [serial("2026-03-03"), 115, 119, 110, 115, 100],
            [serial("2026-03-04"), 1, 2, 1, "#N/A", 100],
            [serial("2026-03-05"), 1, 2, 1, 1, -100],
            [serial("2026-03-06"), 1, 2, 0, 1, 100],
            [serial("2026-03-09"), 1, 2, 1, 1, ""],
            [float("inf"), 1, 2, 1, 1, 100]]
    issues = []
    h = parse_history(grid(rows), issues)
    assert len(h["A"]) == 6
    assert h["A"].loc[d].isna().all() and quarantined(h["A"], d)
    assert h["A"].loc["2026-03-03", "close"] == 115
    assert quality_summary(h, issues)["quarantined_bars"] == 5
    assert serial_to_date(float("inf")) is None and serial_to_date(1e100) is None
    assert serial_to_date(serial(d)) == date(2026, 3, 2)


def test_conflicting_duplicates_do_not_choose_last_and_identical_dedupe():
    a = [serial("2026-03-02"), 10, 11, 9, 10, 100]
    b = [serial("2026-03-03"), 20, 21, 19, 20, 100]
    wrong = b.copy(); wrong[4] = 21
    issues = []
    h = parse_history(grid([a, a, b, wrong]), issues)["A"]
    assert h.loc["2026-03-02", "close"] == 10
    assert h.loc["2026-03-03"].isna().all()
    assert {i["kind"] for i in issues} == {"notice", "quarantine"}


def test_close_only_and_big_moves_are_not_fabricated_or_removed():
    issues = []
    h = parse_history([["CURRENCY:ETHUSD"], ["Date", "Close"],
                       [serial("2026-03-02"), 100], [serial("2026-03-03"), 150]], issues)
    eth = h["CURRENCY:ETHUSD"]
    assert eth.open.isna().all() and eth.volume.isna().all()
    assert eth.close.tolist() == [100, 150]
    assert [x["kind"] for x in issues] == ["review"]


def test_ambiguous_duplicate_headers_are_not_silently_overwritten():
    issues = []
    h = parse_history([["A", "", "A", ""], ["Date", "Close", "Date", "Close"],
                       [serial("2026-03-02"), 1, serial("2026-03-02"), 10]], issues)
    assert "A" not in h and issues
    h = parse_history([["A"], ["Date", "Open", "Close"], [serial("2026-03-02"), 10, 10]], issues)
    assert "A" not in h


def make_history(bad_entry=None, bad_spy=None, bad_fx=None):
    days = pd.bdate_range("2026-10-01", "2026-12-31")
    def bars(bad):
        return [[serial(d), 100, 101, 99, 100, 1000] if str(d.date()) != bad
                else [serial(d), 150, 101, 99, 100, 1000] for d in days]
    hist = {}
    for t, bad in [("SPY", bad_spy), ("A", bad_entry)]:
        hist.update(parse_history(grid(bars(bad), t)))
    fx = [["CURRENCY:GBPUSD"], ["Date", "Close"]]
    fx += [[serial(d), 1.3 if str(d.date()) != bad_fx else 0.0] for d in days]
    hist.update(parse_history(fx))
    return hist


def test_no_invented_entry_or_end_and_no_nan_benchmark():
    hold = [{"ticker": "A", "price_ticker": "A", "market": "US", "currency": "USD"}]
    ds = {"2026-11-02": "2026-10-30"}
    assert outcomes(make_history(bad_entry="2026-11-02"), hold, ds, set(), "T") == []
    assert outcomes(make_history(bad_spy="2026-11-02"), hold, ds, set(), "T") == []
    good = outcomes(make_history(), hold, ds, set(), "T")
    assert len(good) == 2
    end = next(o["to_date"] for o in good if o["horizon_days"] == 5)
    res = outcomes(make_history(bad_entry=end), hold, ds, set(), "T")
    assert [o["horizon_days"] for o in res] == [20]
    assert all(np.isfinite(o["excess_return_pct"]) for o in res)


def test_bad_fx_never_becomes_nan_fill_and_bad_panel_bar_not_forward_filled():
    h = make_history(bad_entry="2026-11-02", bad_fx="2026-11-03")
    hold = {"ticker": "A", "price_ticker": "A", "market": "LSE", "currency": "GBX"}
    assert usd_bar(h, hold, pd.Timestamp("2026-11-03"), "open") is None
    assert outcomes(h, [hold], {"2026-11-02": "2026-10-30"}, set(), "T") == []
    day = pd.Timestamp("2026-11-02")
    _, panel, skipped = build_panel(h, [hold], day)
    assert "A" in skipped and not panel
    _, panel, _ = build_panel(h, [hold], pd.Timestamp("2026-11-04"))
    assert pd.isna(panel["A"].loc[day, "open"])
    assert pd.isna(panel["A"].loc["2026-11-03", "close"])
    assert volatility_20d(h, hold, "2026-11-04") is None
    assert trend_signal(h, hold, day)[0] is None
