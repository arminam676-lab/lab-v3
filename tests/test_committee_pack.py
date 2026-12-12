"""Committee evidence pack on made-up data: no network, no real Sheet."""
import json
import re
import urllib.error

import numpy as np
import pandas as pd
import pytest

from lab import committee_pack as cp
from lab.combiner import CARD_COLUMNS
from lab.health import COLUMNS as LOG_COLUMNS
from lab.ledger import NAV_COLUMNS
from lab.news_receipts import FORM_COLUMNS
from lab.orders import ORDER_COLUMNS
from lab.schema import COLUMNS as SCORE_COLUMNS
from lab.scoring import CALIBRATION_COLUMNS, TRACK_COLUMNS

DAY = "2026-12-11"   # Friday
HOLDINGS = [{"ticker": "TSM", "price_ticker": "TSM", "market": "US", "currency": "USD"},
            {"ticker": "BP.L", "price_ticker": "LON:BP", "market": "LSE", "currency": "GBX"},
            {"ticker": "ANT", "price_ticker": "", "market": "OTHER", "currency": "USD"}]
START = {"TSM": {"units": 10.0, "start_price": 100.0, "tradeable": True},
         "BP.L": {"units": 100.0, "start_price": 7.0, "tradeable": True},
         "ANT": {"units": 1.0, "start_price": 100.0, "tradeable": False},
         "CASH": {"units": 300.0, "start_price": 1.0, "tradeable": False}}


def history():
    idx = pd.bdate_range("2025-12-01", "2026-12-11")
    h = {}
    for name, base, slope in (("SPY", 600, 0.10), ("TSM", 100, 0.30), ("LON:BP", 500, 0.0)):
        close = np.linspace(base, base * (1 + slope), len(idx))
        h[name] = pd.DataFrame({"open": close, "high": close * 1.01, "low": close * 0.99,
                                "close": close, "volume": 1e6}, index=idx)
    h["CURRENCY:GBPUSD"] = pd.DataFrame({"close": 1.3}, index=idx)
    return h


def grid(columns, rows):
    return [list(columns)] + [[r.get(c, "") for c in columns] for r in rows]


def receipt(day, run, start, end, created, status="OK", tickers=("TSM", "BP.L", "ANT"), added=1):
    return {"log_id": f"{day}|news_reader|{run}", "date": day, "step": "news_reader", "status": status,
            "detail": json.dumps({"run_id": run, "searched_tickers": list(tickers), "rows_added": added,
                                  "window_start_utc": start, "window_end_utc": end}),
            "github_run_url": "", "created_utc": created}


def form(fid, ticker, published, run, filled, headline="h"):
    return {"form_id": fid, "published_utc": published, "ticker": ticker, "headline": headline,
            "source_url": "https://example.com/x", "event_type": "EARNINGS", "direction": "GOOD",
            "magnitude": 2, "novelty": "NEW", "already_priced": "PARTLY", "confidence": "HIGH",
            "one_line_why": "beat", "agent_run_id": run, "filled_utc": filled}


def tabs(pack=None):
    cards = [{"card_id": f"{DAY}|TSM", "asof_date": DAY, "ticker": "TSM", "house_score": 81.5,
              "engines_with_score": 3, "disagreement": 12.3, "quant_rank": 90, "fundamental_rank": 70,
              "macro_rank": 85, "news_rank": ""},
             {"card_id": f"{DAY}|BP.L", "asof_date": DAY, "ticker": "BP.L", "house_score": 20,
              "engines_with_score": 2, "quant_rank": 10, "fundamental_rank": 30}]
    scores = [{"row_id": f"{DAY}|macro|TSM", "asof_date": DAY, "ticker": "TSM", "engine": "macro",
               "status": "RAW", "reason": "points 85/100; mood calm (stress chance 12%); " + "x" * 400},
              {"row_id": f"{DAY}|quant|TSM", "asof_date": DAY, "ticker": "TSM", "engine": "quant",
               "status": "OK", "reason": "momentum strong"}]
    orders = [
        {"order_id": "2026-12-10|COMMITTEE|TSM", "decision_date": "2026-12-10", "book": "COMMITTEE",
         "ticker": "TSM", "action": "ADD", "conviction": 2, "status": "FILLED", "trade_usd": 100,
         "est_cost_usd": 0, "fill_date": "2026-12-10", "fill_price_usd": 100, "units": 1},
        {"order_id": "2026-12-09|COMMITTEE|TSM", "decision_date": "2026-12-09", "book": "COMMITTEE",
         "ticker": "TSM", "action": "ADD", "conviction": 2, "status": "REJECTED",
         "reject_reason": "size below min"},
        {"order_id": f"{DAY}|COMMITTEE|TSM", "decision_date": DAY, "book": "COMMITTEE", "ticker": "TSM",
         "action": "ADD", "conviction": 3, "status": "PENDING_FILL", "trade_usd": 50},   # same day: not seen
        {"order_id": "2026-11-01|COMMITTEE|TSM", "decision_date": "2026-11-01", "book": "COMMITTEE",
         "ticker": "TSM", "action": "TRIM", "conviction": 1, "status": "FILLED", "trade_usd": -100,
         "est_cost_usd": 0, "fill_date": "2026-11-02", "fill_price_usd": 100, "units": -1},       # too old for recent
    ]
    navs = [{"nav_id": f"{DAY}|{b}", "date": DAY, "book": b, "nav_usd": 2000 + i, "return_since_start_pct": i / 10}
            for i, b in enumerate(cp.NAV_BOOKS)]
    navs.append({"nav_id": "2026-12-10|COMMITTEE", "date": "2026-12-10", "book": "COMMITTEE", "nav_usd": 1,
                 "return_since_start_pct": -99})
    track = [{"track_id": f"{DAY}|quant|20|live", "date": DAY, "who": "quant", "kind": "engine_live",
              "horizon_days": 20, "n_days": 5, "avg_rank_corr": 0.12},
             {"track_id": f"{DAY}|quant|20|backtest", "date": DAY, "who": "quant", "kind": "engine_backtest",
              "horizon_days": 20, "n_days": 400, "avg_rank_corr": 0.031},
             {"track_id": f"{DAY}|quant|5|live", "date": DAY, "who": "quant", "kind": "engine_live",
              "horizon_days": 5, "n_days": 5, "avg_rank_corr": 0.9}]
    from lab.earnings_policy import POLICY_SUFFIX
    cal = [{"calibration_id": f"{DAY}{POLICY_SUFFIX}", "date": DAY, "usable": "NO: only 3 of 12 test periods so far",
            "brier_test": 0.249, "brier_test_coinflip": 0.25, "brier_test_baserate": 0.248}]
    logs = [
        receipt(DAY, "NEWS-20261211-0530", "2026-12-09T05:30:00Z", "2026-12-11T05:30:00Z", "2026-12-11T05:40:00Z"),
        receipt("2026-12-10", "NEWS-20261210-0530", "2026-12-08T05:30:00Z", "2026-12-10T05:30:00Z",
                "2026-12-10T05:40:00Z", status="PARTIAL"),
    ]
    forms = [
        form("NF-1", "TSM", "2026-12-10T21:00:00Z", "NEWS-20261211-0530", "2026-12-11T05:35:00Z", "TSM beats"),
        form("NF-2", "TSM", "2026-12-09T21:00:00Z", "NEWS-20261210-0530", "2026-12-10T05:35:00Z", "partial run"),
        form("NF-3", "TSM", "2026-12-11T05:50:00Z", "NEWS-20261211-0530", "2026-12-11T05:55:00Z", "after receipt"),
        form("NF-4", "BP.L", "2026-12-10T08:00:00Z", "NEWS-20261299-0000", "2026-12-11T05:35:00Z", "no receipt"),
    ]
    t = {"CARDS": grid(CARD_COLUMNS, cards), "ENGINE_SCORES": grid(SCORE_COLUMNS, scores),
         "V3_ORDERS": grid(ORDER_COLUMNS, orders), "CORP_ACTIONS": [], "ETORO_SNAPSHOT": [],
         "V3_NAV": grid(NAV_COLUMNS, navs), "ENGINE_TRACK": grid(TRACK_COLUMNS, track),
         "CALIBRATION": grid(CALIBRATION_COLUMNS, cal), "RUN_LOG_V3": grid(LOG_COLUMNS, logs),
         "NEWS_FORMS": grid(FORM_COLUMNS, forms),
         "HUMAN_CALLS": [["call_id"], ["x"]], "HUMAN_REPORT": [["report_id"], ["x"]]}
    if pack is not None:
        t[cp.TAB] = pack
    return t


class FakeSheet:
    """In-memory Sheet: A1-style reads/writes over any tab; logs every range read."""

    def __init__(self, tabs, missing=()):
        self.tabs = {k: [list(r) for r in v] for k, v in tabs.items()}
        self.reads, self.missing = [], set(missing)

    @staticmethod
    def _n(col):
        n = 0
        for ch in col:
            n = n * 26 + ord(ch) - 64
        return n

    def get(self, a1):
        self.reads.append(a1)
        tab, rng = a1.split("!")
        if tab in self.missing:
            raise urllib.error.HTTPError("u", 400, "Unable to parse range", {}, None)
        g = self.tabs.get(tab, [])
        m = re.match(r"([A-Z]+)(\d*):([A-Z]+)(\d*)$", rng)
        c0, r0, c1, r1 = m.group(1), int(m.group(2) or 1), m.group(3), m.group(4)
        r1 = int(r1) if r1 else len(g)
        out = [list(g[i - 1][self._n(c0) - 1:self._n(c1)]) for i in range(r0, min(r1, len(g)) + 1)]
        while out and not any(v not in ("", None) for v in out[-1]):
            out.pop()
        return [[v for v in r] for r in out]

    def put_many(self, updates):
        for a1, values in updates:
            tab, rng = a1.split("!")
            r0 = int(re.match(r"A(\d+)", rng).group(1))
            g = self.tabs.setdefault(tab, [])
            for k, row in enumerate(values):
                while len(g) < r0 + k:
                    g.append([])
                g[r0 + k - 1] = [int(v) if isinstance(v, float) and v.is_integer() else v for v in row]


def build(sheet, hist=None):
    return cp.build_pack(DAY, sheet, history() if hist is None else hist, HOLDINGS, "2026-12-11T06:20:00Z",
                         "PACK-T", start=START)


def by_ticker(rows):
    return {r["ticker"]: r for r in rows}


def test_rows_built_in_order_with_complete_last():
    rows, failed = build(FakeSheet(tabs()))
    assert failed == []
    assert [r["ticker"] for r in rows] == ["TSM", "BP.L", "ANT", cp.MARKET, cp.COMPLETE]
    assert rows[-1]["row_count"] == 4
    assert all(set(r) == set(cp.PACK_COLUMNS) for r in rows)
    assert len(cp.PACK_COLUMNS) <= 60


def test_holding_row_values():
    r = by_ticker(build(FakeSheet(tabs()))[0])
    tsm = r["TSM"]
    assert tsm["pack_id"] == f"{DAY}|TSM" and tsm["market"] == "US"
    assert tsm["house_score"] == 81.5 and tsm["quant_score"] == 90 and tsm["news_score"] is None
    assert len(tsm["macro_reason"]) == cp.REASON_CHARS and tsm["quant_reason"] == "momentum strong"
    assert tsm["fundamental_reason"] is None
    assert tsm["price_date"] == "2026-12-10"               # the day before: no look-ahead
    assert tsm["ret_1d_pct"] > 0 and tsm["excess_vs_spy_20d_pct"] > 0
    assert tsm["pct_vs_200d_avg"] > 0 and tsm["max_drawdown_60d_pct"] == 0
    # committee orders: same-day order unseen, rejection kept with reason, old order outside 10 sessions
    assert tsm["committee_recent"] == "12-10 ADD c2 FILLED; 12-09 ADD c2 REJECTED: size below min"
    assert tsm["days_since_last_committee_action"] == 1
    assert tsm["committee_weight_pct"] > 0 and tsm["hold_weight_pct"] == tsm["engines_only_weight_pct"] > 0
    assert "2026-12-17 BOE RATE_DECISION ANNOUNCED" in tsm["events_next_14d"]
    assert " MU " not in tsm["events_next_14d"] and "EX_DIVIDEND" not in tsm["events_next_14d"]   # other stock / past


def test_missing_data_is_blank_and_explained():
    r = by_ticker(build(FakeSheet(tabs()))[0])
    ant = r["ANT"]
    assert ant["house_score"] is None and ant["ret_1d_pct"] is None and ant["price_date"] is None
    assert "no price mapping" in ant["data_gaps"] and "no card today" in ant["data_gaps"]
    assert "4 Dec price" in ant["data_gaps"]
    m = r[cp.MARKET]
    assert m["vix_last"] is None and "VIX" in m["data_gaps"]


def test_no_history_and_broken_tab_do_not_stop_the_pack():
    t = tabs()
    t["V3_NAV"] = [["wrong"], ["x"]]
    t["NEWS_FORMS"] = [["wrong", "header"]]
    rows, failed = cp.build_pack(DAY, FakeSheet(t), None, HOLDINGS, "now", "R", start=START)
    assert [r["ticker"] for r in rows][-1] == cp.COMPLETE
    assert any(f.startswith("news") for f in failed)
    tsm = by_ticker(rows)["TSM"]
    assert tsm["ret_1d_pct"] is None and "HISTORY unavailable" in tsm["data_gaps"]
    assert tsm["news_recent"] is None and tsm["house_score"] == 81.5


def test_quarantined_latest_bar_blanks_prices():
    h = history()
    h["TSM"].attrs["quality_quarantined_dates"] = ("2026-12-10",)
    tsm = by_ticker(build(FakeSheet(tabs()), h)[0])["TSM"]
    assert tsm["ret_1d_pct"] is None and "quality checks" in tsm["data_gaps"]


def test_news_only_from_valid_receipts_and_before_cutoff():
    r = by_ticker(build(FakeSheet(tabs()))[0])
    tsm = r["TSM"]
    assert tsm["news_recent"].startswith("2026-12-10T21:00:00Z | EARNINGS | GOOD | 2 | PARTLY | TSM beats | beat")
    assert "partial run" not in tsm["news_recent"] and "after receipt" not in tsm["news_recent"]
    assert tsm["news_count_7d"] == 1
    assert r["BP.L"]["news_recent"] == "" and r["BP.L"]["news_count_7d"] == 0


def test_market_row():
    m = by_ticker(build(FakeSheet(tabs()))[0])[cp.MARKET]
    assert m["ret_5d_pct"] > 0 and m["pct_vs_200d_avg"] > 0 and m["excess_vs_spy_5d_pct"] is None
    assert m["macro_mood"] == "calm (stress chance 12%)"
    assert m["nav_date"] == DAY and m["committee_nav_usd"] == 2000 and m["spy_benchmark_return_pct"] == 0.4
    assert m["committee_cash_pct"] is not None
    assert m["engine_track"] == f"as of {DAY}: quant backtest 20d: corr +0.031 n=400"   # live hidden in holdout
    assert m["calibration"].startswith(f"as of {DAY}: usable NO") and "brier_test 0.249" in m["calibration"]


def test_never_reads_human_tabs():
    s = FakeSheet(tabs(pack=[]))
    rows, _ = build(s)
    cp.write_pack(rows, s)
    assert s.reads and not any(a1.upper().startswith("HUMAN") for a1 in s.reads)
    with pytest.raises(PermissionError):
        cp.GuardedClient(s).get("HUMAN_CALLS!A1:Z")


def test_write_header_then_rows_then_idempotent():
    s = FakeSheet(tabs(pack=[]))
    rows, _ = build(s)
    assert cp.write_pack(rows, s) == {"added": 5}
    g = s.tabs[cp.TAB]
    assert g[0] == cp.PACK_COLUMNS and len(g) == 6
    assert g[-1][cp.PACK_COLUMNS.index("ticker")] == cp.COMPLETE
    assert g[-1][cp.PACK_COLUMNS.index("row_count")] == 4
    before = [list(r) for r in g]
    rows2, _ = build(s)
    assert cp.write_pack(rows2, s) == {"added": 0, "existing": 5}
    assert s.tabs[cp.TAB] == before


def test_appends_after_last_filled_row():
    old = [cp.PACK_COLUMNS, ["2026-12-10|TSM", "2026-12-10", "TSM"], ["2026-12-10|_COMPLETE", "2026-12-10", "_COMPLETE"]]
    s = FakeSheet(tabs(pack=old))
    rows, _ = build(s)
    cp.write_pack(rows, s)
    g = s.tabs[cp.TAB]
    assert len(g) == 3 + 5 and g[3][0] == f"{DAY}|TSM" and all(r for r in g)


def test_partial_day_fails_and_writes_nothing():
    old = [cp.PACK_COLUMNS, [f"{DAY}|TSM", DAY, "TSM"]]
    s = FakeSheet(tabs(pack=old))
    rows, _ = build(s)
    with pytest.raises(RuntimeError, match="partial"):
        cp.write_pack(rows, s)
    assert len(s.tabs[cp.TAB]) == 2


def test_wrong_header_and_missing_tab():
    s = FakeSheet(tabs(pack=[["something"]]))
    rows, _ = build(s)
    with pytest.raises(RuntimeError, match="header"):
        cp.write_pack(rows, s)
    s = FakeSheet(tabs(), missing={cp.TAB})
    with pytest.raises(RuntimeError, match="COMMITTEE_PACK tab missing"):
        cp.write_pack(rows, s)


def test_readback_mismatch_fails():
    class Lossy(FakeSheet):
        def put_many(self, updates):
            super().put_many([(a, [[("bad" if c == "TSM" else c) for c in r] for r in v]) for a, v in updates])
    s = Lossy(tabs(pack=[]))
    rows, _ = build(s)
    with pytest.raises(RuntimeError, match="read-back"):
        cp.write_pack(rows, s)
    assert not any(r and r[2:3] == [cp.COMPLETE] for r in s.tabs[cp.TAB])


def test_cli_logs_failure_and_returns_nonzero(monkeypatch):
    s = FakeSheet(tabs(), missing={cp.TAB})
    logged = []
    monkeypatch.setattr("lab.sheet_writer.SheetsClient", lambda: s)
    monkeypatch.setattr("lab.data.history.load_history_cached", history)
    monkeypatch.setattr("lab.universe.load_holdings", lambda: HOLDINGS)
    monkeypatch.setattr("lab.ledger.load_start", lambda: START)
    monkeypatch.setattr(cp, "log_run", lambda c, d, st, det, now: logged.append((st, det)))
    from datetime import datetime as real
    day = real.now(cp.LONDON).date().isoformat()
    assert cp.main(["--date", day, "--sheet"]) == 1
    assert logged and logged[0][0] == "failure" and ("tab missing" in logged[0][1] or "no CARDS" in logged[0][1])
    assert cp.main(["--date", "2020-01-02", "--sheet"]) == 1          # not today: refused


def test_live_track_shown_after_holdout():
    rows = [{"date": "2027-04-01", "who": "quant", "kind": "engine_live", "horizon_days": 20, "n_days": 9,
             "avg_rank_corr": 0.1}]
    assert "live" in cp.track_text(rows, "2027-04-01")
    assert cp.track_text(rows, "2027-03-31") == ""


def test_no_cards_means_no_pack():
    t = tabs()
    t["CARDS"] = t["CARDS"][:1]                      # header only: the engine run has not published yet
    s = FakeSheet(t)
    with pytest.raises(RuntimeError, match="no CARDS"):
        build(s)
