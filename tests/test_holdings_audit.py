"""Prevent cross-namespace mapping errors without changing the frozen cohort."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from lab.holdings_audit import LIVE_COLUMNS, audit, history_fields, sheet_inputs
from lab.ledger import complete_snapshots, load_start, you_orders_from_snapshots
from lab.universe import load_holdings, mapping_errors


def inputs():
    holdings = [
        dict(ticker="A", price_ticker="A", market="US", currency="USD"),
        dict(ticker="IGLN.L", price_ticker="LON:IGLN", market="LSE", currency="USD"),
        dict(ticker="ANT", price_ticker="", market="OTHER", currency="USD"),
        dict(ticker="ETH", price_ticker="CURRENCY:ETHUSD", market="CRYPTO", currency="USD"),
    ]
    start = {h["ticker"]: {"tradeable": h["ticker"] == "A", "units": 1, "start_price": 10}
             for h in holdings}
    start["CASH"] = {"tradeable": False, "units": 10, "start_price": 1}
    start["COPY_SLEEVE"] = {"tradeable": False, "units": 1, "start_price": 10}
    live = [LIVE_COLUMNS] + [[h["ticker"], h["price_ticker"], "", "", h["currency"]] for h in holdings]
    live += [["COPY (someone)"], ["CASH"], ["TOTAL"]]
    fields = ["Date", "Open", "High", "Low", "Close", "Volume"]
    history = [["A", "", "", "", "", "", "SPY", "", "", "", "", "",
                "CURRENCY:GBPUSD", "", "CURRENCY:ETHUSD", "", "NYSEARCA:GLD", "", "", "", "", ""],
               fields + fields + ["Date", "Close"] * 2 + fields]
    return holdings, start, live, history


def test_actual_configs_agree_and_mappings_are_valid():
    holdings = load_holdings()
    assert len(holdings) == 28 and mapping_errors(holdings) == []
    assert set(load_start()) - {"CASH", "COPY_SLEEVE"} == {h["ticker"] for h in holdings}
    assert not any(r["price_ticker"] == "NYSEARCA:GLD" for r in holdings)


def test_audit_known_missing_feeds_are_not_fake_prices():
    holdings, start, live, history = inputs()
    r = audit(holdings, start, live, history, ["A", "IGLN.L", "ANT", "ETH"])
    assert r["status"] == "OK" and r["cohort_count"] == 4
    assert r["broker"]["status"] == "matches"
    assert set(r["feed_limitations"]) == {"IGLN.L", "ANT", "ETH"}
    assert "NYSEARCA:GLD" in r["other_history_series_not_live_holdings"]


def test_proxy_mapping_duplicate_price_and_accounting_symbols_rejected():
    holdings, *_ = inputs()
    rows = deepcopy(holdings)
    rows[1]["price_ticker"] = "NYSEARCA:GLD"
    assert any("reference/research" in x for x in mapping_errors(rows))
    rows[1]["price_ticker"] = "A"
    assert any("also used" in x for x in mapping_errors(rows))
    rows[1]["ticker"] = "CASH"
    assert any("not a live holding" in x for x in mapping_errors(rows))
    assert mapping_errors(holdings + [holdings[0]])


def test_mismatch_and_unapproved_new_holdings_flagged_without_mutating():
    holdings, start, live, history = inputs()
    r = audit(holdings, start, live, history, ["A.US", "IGLN.L", "ANT", "ETH", "NEW"])
    assert r["status"] == "REVIEW"
    assert r["broker"]["broker_only"] == ["A.US", "NEW"] and r["broker"]["cohort_only"] == ["A"]
    assert len(holdings) == 4
    live[1][1] = "A.US"
    assert audit(holdings, start, live, history)["status"] == "FAILED"
    start["ETH"]["tradeable"] = True
    assert any("paper-tradeable" in x for x in audit(holdings, start, live, history)["mapping_errors"])


def test_duplicate_history_bad_broker_symbols_and_unmatched_start_flagged():
    holdings, start, live, history = inputs()
    history[0][6] = "A"
    assert history_fields(history)[1]
    assert audit(holdings, start, live, history)["status"] == "FAILED"
    start["NEW"] = {"tradeable": False}
    r = audit(holdings, start, live, history, ["A", "A", None, "ETH"])
    assert any("starting holding" in x for x in r["mapping_errors"])
    assert any("Duplicate broker" in x for x in r["mapping_errors"])
    assert any("blank symbol" in x for x in r["mapping_errors"])


def test_duplicate_book_start_is_rejected():
    with TemporaryDirectory() as folder:
        p = Path(folder) / "book.csv"
        p.write_text("ticker,units,start_price_usd,tradeable\nA,1,10,yes\nA,2,10,yes\n")
        try:
            load_start(p)
        except ValueError as exc:
            assert "Duplicate" in str(exc)
        else:
            raise AssertionError("duplicate start rows must not silently overwrite")


def test_bad_snapshot_markers_cannot_create_fake_trades():
    d = "2026-12-07"
    a = {"date": d, "symbol": "A", "units": 1, "value_usd": 10}
    marker = {"date": d, "symbol": "_COMPLETE", "units": 1}
    assert complete_snapshots([a, marker]) == [a]
    for batch in ([a, a, dict(marker, units=2)], [a, marker, marker],
                  [a, dict(marker, units=1.5)], [a, dict(marker, units="oops")],
                  [dict(a, symbol=" "), marker]):
        assert complete_snapshots(batch) == []
        assert you_orders_from_snapshots(batch, {"A": {"units": 1, "start_price": 10}}, "T") == []


def test_sheet_audit_reads_only_and_reports_broker_not_checked():
    holdings, start, live, history = inputs()
    class Client:
        def get(self, a1):
            if a1 == "LIVE_BOOK!A1:E60":
                return live
            if a1 == "HISTORY!A1:FZ2":
                return history
            assert a1 == "ETORO_SNAPSHOT!A1:Z"
            return [["snapshot_id", "date", "symbol"]]
    data = sheet_inputs(Client())
    assert data["broker_symbols"] is None
    r = audit(holdings, start, **data)
    assert r["broker"]["status"] == "not checked"
