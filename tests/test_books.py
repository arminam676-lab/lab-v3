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
    assert set(n) == {"HOLD", "ENGINES_ONLY", "COMMITTEE", "YOU", "TREND_200D", "SPY_BENCHMARK"} and n["HOLD"]["vs_hold_usd"] == 0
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


def test_you_trades_from_etoro_snapshots():
    from lab.ledger import snapshot_prices, you_orders_from_snapshots
    start = load_start()
    snaps = [{"date": "2026-12-07", "symbol": "LLY", "units": start["LLY"]["units"], "value_usd": 11500},
             {"date": "2026-12-07", "symbol": "PFE", "units": start["PFE"]["units"] + 10, "value_usd": (start["PFE"]["units"] + 10) * 29},
             {"date": "2026-12-07", "symbol": "COPY_SLEEVE", "units": 1, "value_usd": 14800},
             {"date": "2026-12-07", "symbol": "_COMPLETE", "units": 3, "value_usd": 0},
             {"date": "2026-12-08", "symbol": "PFE", "units": start["PFE"]["units"] + 10, "value_usd": (start["PFE"]["units"] + 10) * 30},
             {"date": "2026-12-08", "symbol": "_COMPLETE", "units": 1, "value_usd": 0},
             {"date": "2026-12-09", "symbol": "PFE", "units": 1, "value_usd": 1}]   # no marker: ignored
    # 7 Dec: PFE +10 units; every other start holding is missing from that day's snapshot -> sold
    o = {x["order_id"]: x for x in you_orders_from_snapshots(snaps[:4], {k: v for k, v in start.items() if k in ("LLY", "PFE", "CASH")}, "T")}
    assert o["2026-12-07|YOU|PFE"]["units"] == 10 and o["2026-12-07|YOU|PFE"]["fill_price_usd"] == 29
    assert "2026-12-07|YOU|LLY" not in o and all(x["status"] == "FILLED" for x in o.values())
    p = snapshot_prices(snaps, pd.Timestamp("2026-12-09"))
    assert p["PFE"] == 30 and p["COPY_SLEEVE"] == 14800       # 9 Dec has no marker, so 8 Dec counts


def test_start_value_is_frozen_even_if_history_is_split_adjusted():
    """GOOGLEFINANCE back-adjusts old closes after a split; the 4 Dec start value must not move."""
    start = load_start()
    frozen = sum(v["units"] * v["start_price"] for v in start.values())
    tabs = {"V3_ORDERS": [ORDER_COLUMNS]}
    h = history()
    _, navs = run_books.do_fills_nav("2026-12-09", FakeClient(tabs), h, "T", corp=[])
    hold = next(x for x in navs if x["book"] == "HOLD")
    want = round(100 * (hold["nav_usd"] / frozen - 1), 3)
    assert abs(hold["return_since_start_pct"] - want) < 0.002
    h2 = history()
    h2["LLY"].loc[:, ["open", "high", "low", "close"]] /= 4          # a 4-for-1 split, back-adjusted
    split = [{"date": "2026-12-08", "ticker": "LLY", "kind": "SPLIT", "factor": "4", "amount_usd": ""}]
    _, navs2 = run_books.do_fills_nav("2026-12-09", FakeClient(tabs), h2, "T", corp=split)
    hold2 = next(x for x in navs2 if x["book"] == "HOLD")
    assert abs(hold2["return_since_start_pct"] - hold["return_since_start_pct"]) < 0.01
