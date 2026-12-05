import numpy as np
import pandas as pd

from lab.ledger import trend_orders, trend_signal

RULES = {"version": "V3.0", "size": {"min_trade_pct": 0.5},
         "costs": {}}


def hist(up=True):
    idx = pd.bdate_range("2026-01-01", periods=260)
    c = np.linspace(100, 150, 260) if up else np.linspace(150, 100, 260)
    return pd.DataFrame({"open": c, "close": c}, idx)


def setup(monkeypatch):
    import lab.orders
    monkeypatch.setattr(lab.orders, "cost_pct", lambda m, s, r: 0.1)
    start = {"AAA": {"units": 10, "start_price": 100.0, "tradeable": True},
             "BBB": {"units": 10, "start_price": 100.0, "tradeable": True},
             "CASH": {"units": 100.0, "start_price": 1.0, "tradeable": False}}
    holdings = {"AAA": {"ticker": "AAA", "price_ticker": "AAA", "market": "US"},
                "BBB": {"ticker": "BBB", "price_ticker": "BBB", "market": "US"}}
    return start, holdings


def test_signal_needs_200_days():
    h = {"x": hist()}
    assert trend_signal(h, {"price_ticker": "x"}, h["x"].index[150])[0] is None
    assert trend_signal(h, {"price_ticker": "x"}, h["x"].index[-1])[0] is True


def test_exit_below_and_buy_back_above(monkeypatch):
    start, holdings = setup(monkeypatch)
    history = {"AAA": hist(up=False), "BBB": hist(up=True)}
    upto = history["AAA"].index[-1]
    # AAA held and falling -> EXIT; BBB not held and rising -> BUY back, paid by AAA's sale
    out = trend_orders("2027-01-05", start, {"AAA": 10, "BBB": 0}, 0.0, 2100.0, history, holdings, upto, RULES, "T")
    by = {o["ticker"]: o for o in out}
    assert by["AAA"]["action"] == "EXIT" and by["AAA"]["trade_usd"] == -1000.0
    assert by["BBB"]["action"] == "BUY" and by["BBB"]["status"] == "PENDING_FILL"
    assert 0 < by["BBB"]["trade_usd"] + by["BBB"]["est_cost_usd"] <= 1000.0 - by["AAA"]["est_cost_usd"] + 1e-6


def test_nothing_when_rule_already_met(monkeypatch):
    start, holdings = setup(monkeypatch)
    history = {"AAA": hist(up=True), "BBB": hist(up=False)}
    out = trend_orders("2027-01-05", start, {"AAA": 10, "BBB": 0}, 100.0, 2100.0, history, holdings,
                       history["AAA"].index[-1], RULES, "T")
    assert out == []
