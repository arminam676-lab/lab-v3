"""Unit checks for the isolated, frozen seven-issuer research diagnostic."""
import numpy as np
import pandas as pd

from lab.research.fundamental_diagnostic import (FX, LAST, START, TICKERS, evaluate, price)
from lab.universe import load_holdings


def fake_inputs():
    # Fixed synthetic calendar, not actual return evidence.
    days = pd.bdate_range("2026-04-01", LAST + pd.Timedelta(days=30))
    holdings = [h for h in load_holdings() if h["ticker"] in TICKERS]
    histories = {}
    for i, t in enumerate(["SPY"] + [h["price_ticker"] for h in holdings]):
        values = np.linspace(100, 110 + 2*i, len(days)) + np.sin(np.arange(len(days))/(i+2))
        histories[t] = pd.DataFrame({"open": values, "close": values + 0.1}, index=days)
    fxdays = pd.date_range(days[0], days[-1])
    histories[FX] = pd.DataFrame({"close": 1.25}, index=fxdays)
    return histories, holdings


def test_fixed_nonoverlapping_windows_and_holdout_exclusion():
    history, holdings = fake_inputs()
    result = evaluate(history, holdings)
    periods = result["periods"]
    assert len(periods) >= 4
    assert pd.Timestamp(periods[0]["start"]) == START
    assert all(pd.Timestamp(p["end"]) <= LAST for p in periods)
    assert all(a["end"] < b["start"] for a, b in zip(periods, periods[1:]))
    assert result["matched_observations"] == len(periods)*len(TICKERS)
    assert result["verdict"].startswith("diagnostic only")
    # Change post-cutoff prices to enormous values; the result must not move.
    for series in history.values():
        series.loc[series.index > LAST] *= 1000
    assert evaluate(history, holdings) == result


def test_missing_exact_price_skips_entire_period_without_reschedule():
    history, holdings = fake_inputs()
    original = evaluate(history, holdings)
    t = holdings[0]["price_ticker"]
    history[t].loc[START, "open"] = np.nan
    result = evaluate(history, holdings)
    assert result["matured_nonoverlapping_periods"] == original["matured_nonoverlapping_periods"] - 1
    assert result["skipped"][0]["start"] == START.date().isoformat()
    assert result["periods"] == original["periods"][1:]


def test_uk_open_uses_prior_fx_close_not_future_same_day_fx():
    history, holdings = fake_inputs()
    t = next(h["price_ticker"] for h in holdings if h["currency"] == "GBX")
    history[FX].loc[START, "close"] = 999
    assert np.isclose(price(history, t, START, "open", True), history[t].loc[START, "open"] * 1.25 / 100)
    history[FX] = history[FX].drop(START - pd.Timedelta(days=1))
    assert price(history, t, START, "open", True) is None
