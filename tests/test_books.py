"""End-to-end book keeping on made-up data: decisions -> orders -> fills -> NAV."""
import re

import numpy as np
import pandas as pd

from lab import run_books
from lab.ledger import apply_fills, book_state, engines_only_decisions, fill_session, load_start
from lab.orders import ORDER_COLUMNS
from lab.ledger import NAV_COLUMNS

DAY = "2026-12-07"   # a Monday


def history():
    idx = pd.bdate_range("2026-11-02", "2026-12-08")
    h = {}
    for name, base in (("SPY", 700), ("LLY", 1400), ("PFE", 29), ("LON:BP", 560), ("NVDA", 140)):
        close = np.linspace(base, base * 1.05, len(idx))
        h[name] = pd.DataFrame({"open": close * 0.99, "high": close * 1.01, "low": close * 0.98,
                                "close": close, "volume": 1e6}, index=idx)
    h["CURRENCY:GBPUSD"] = pd.DataFrame({"close": 1.3}, index=idx)
    return h


class FakeClient:
    def __init__(self, tabs):
        self.tabs = tabs   # {tab: [header, rows...]}

    def get(self, a1):
        tab = a1.split("!")[0]
        grid = self.tabs.get(tab, [])
        m = re.match(r".*!A(\d+):([A-Z])(\d*)$", a1)
        if m and m.group(2) == "A" and m.group(1) == "2":
            return [[r[0]] for r in grid[1:]]
        return [list(r) for r in grid]


def cards():
    def c(t, hs, n, vol):
        return {"asof_date": DAY, "ticker": t, "house_score": hs, "engines_with_score": n, "vol_20d_pct": vol}
    return [c("LLY", 69.4, 3, 28.8), c("PFE", 19.5, 3, 22.2), c("BP.L", 34.6, 3, 20.8), c("NVDA", 63.8, 3, 137)]


def test_engines_only_rule():
    d = engines_only_decisions(cards())
    assert d == [{"ticker": "LLY", "action": "ADD", "conviction": 2}, {"ticker": "PFE", "action": "TRIM", "conviction": 2}]


def test_fill_sessions():
    h = history()
    assert fill_session(h, {"price_ticker": "LLY", "market": "US"}, DAY) == pd.Timestamp(DAY)
    assert fill_session(h, {"price_ticker": "LON:BP", "market": "LSE"}, DAY) == pd.Timestamp("2026-12-08")


def test_orders_then_fills_then_nav(monkeypatch):
    head_c = list(cards()[0].keys())
    decisions = [["decision_id", "decision_date", "role", "ticker", "action", "conviction"],
                 [f"{DAY}|CIO|LLY", DAY, "CIO", "LLY", "ADD", 3],
                 [f"{DAY}|CIO|BP.L", DAY, "CIO", "BP.L", "TRIM", 2]]
    tabs = {"CARDS": [head_c] + [list(c.values()) for c in cards()], "DECISIONS": decisions,
            "V3_ORDERS": [ORDER_COLUMNS]}
    h = history()
    orders = run_books.do_orders(DAY, FakeClient(tabs), h, "T")
    by = {(o["book"], o["ticker"]): o for o in orders}
    assert by[("COMMITTEE", "LLY")]["status"] == "PENDING_FILL"
    assert by[("COMMITTEE", "BP.L")]["status"] == "PENDING_FILL"
    assert by[("ENGINES_ONLY", "PFE")]["status"] == "PENDING_FILL"
    # only $681 cash: the LLY buy is funded by the same day's sale, or rejected for cash -- never overdrawn
    e = by[("ENGINES_ONLY", "LLY")]
    assert e["status"] == "PENDING_FILL" or "not enough cash" in e["reject_reason"]

    tabs["V3_ORDERS"] = [ORDER_COLUMNS] + [[o[c] if o[c] is not None else "" for c in ORDER_COLUMNS] for o in orders]
    filled, navs = run_books.do_fills_nav("2026-12-09", FakeClient(tabs), h, "T")
    f = {(o["book"], o["ticker"]): o for o in filled}
    assert f[("COMMITTEE", "LLY")]["fill_date"] == DAY
    assert f[("COMMITTEE", "BP.L")]["fill_date"] == "2026-12-08" and f[("COMMITTEE", "BP.L")]["units"] < 0
    n = {x["book"]: x for x in navs}
    assert set(n) == {"HOLD", "ENGINES_ONLY", "COMMITTEE", "YOU", "SPY_BENCHMARK"} and n["HOLD"]["vs_hold_usd"] == 0
    assert n["SPY_BENCHMARK"]["return_since_start_pct"] > 0      # SPY rises in the made-up data
    assert all(set(x) == set(NAV_COLUMNS) for x in navs)
    assert "IGLN.L" in n["HOLD"]["priced_at_start_price"]


def test_book_state_cash_moves_with_fills():
    start = load_start()
    o = [{"book": "COMMITTEE", "ticker": "LLY", "status": "FILLED", "units": 1.0, "fill_price_usd": 500.0,
          "est_cost_usd": 0.25}]
    units, cash = book_state("COMMITTEE", start, o)
    assert round(cash, 2) == round(681.41 - 500.25, 2) and units["LLY"] == start["LLY"]["units"] + 1
    assert book_state("HOLD", start, o)[1] == 681.41
