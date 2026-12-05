import pandas as pd

from lab.corporate import resolve
from lab.ledger import book_state, load_start, you_orders_from_snapshots


def hist():
    idx = pd.bdate_range("2026-12-01", "2026-12-31")
    return {"LON:BP": pd.DataFrame({"close": 560.0}, idx),          # pence
            "CURRENCY:GBPUSD": pd.DataFrame({"close": 1.3}, idx),
            "PFE": pd.DataFrame({"close": 29.0}, idx)}


HOLD = {"BP.L": {"ticker": "BP.L", "price_ticker": "LON:BP", "market": "LSE"},
        "PFE": {"ticker": "PFE", "price_ticker": "PFE", "market": "US"}}


def test_london_dividend_units():
    ev = [{"ticker": "BP.L", "kind": "DIVIDEND", "date": "2026-12-10", "amount_local": 6.0, "market": "LSE"},
          {"ticker": "BP.L", "kind": "DIVIDEND", "date": "2026-12-11", "amount_local": 0.06, "market": "LSE"},
          {"ticker": "PFE", "kind": "DIVIDEND", "date": "2026-12-12", "amount_local": 0.43, "market": "US"}]
    r = {x["date"]: x for x in resolve(ev, HOLD, hist(), "T")}
    assert round(r["2026-12-10"]["amount_usd"], 4) == round(0.06 * 1.3, 4) and "pence" in r["2026-12-10"]["note"]
    assert round(r["2026-12-11"]["amount_usd"], 4) == round(0.06 * 1.3, 4) and "pounds" in r["2026-12-11"]["note"]
    assert r["2026-12-12"]["amount_usd"] == 0.43


def test_split_and_dividend_in_books():
    start = load_start()
    corp = [{"ticker": "PFE", "kind": "DIVIDEND", "date": "2026-12-10", "amount_usd": 0.5, "factor": None},
            {"ticker": "PFE", "kind": "SPLIT", "date": "2026-12-15", "factor": 2.0, "amount_usd": None}]
    u, c = book_state("HOLD", start, [], corp, "2026-12-20")
    assert u["PFE"] == start["PFE"]["units"] * 2
    assert round(c, 4) == round(681.41 + start["PFE"]["units"] * 0.5, 4)
    u2, _ = book_state("HOLD", start, [], corp, "2026-12-12")              # split not reached yet
    assert u2["PFE"] == start["PFE"]["units"]


def test_split_is_not_a_you_trade():
    start = {k: v for k, v in load_start().items() if k in ("PFE", "CASH")}
    snaps = [{"date": "2026-12-16", "symbol": "PFE", "units": start["PFE"]["units"] * 2, "value_usd": 4600},
             {"date": "2026-12-16", "symbol": "_COMPLETE", "units": 1, "value_usd": 0}]
    corp = [{"ticker": "PFE", "kind": "SPLIT", "date": "2026-12-15", "factor": 2.0}]
    assert you_orders_from_snapshots(snaps, start, "T", corp) == []
    assert len(you_orders_from_snapshots(snaps, start, "T", [])) == 1      # without the split it looks like a buy
