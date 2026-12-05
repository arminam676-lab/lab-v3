"""Fundamental engine tests on real (trimmed) SEC filings for Microsoft, BP and TSMC."""
import json
from datetime import date
from pathlib import Path

from lab.engines.fundamental import (FundamentalEngine, annual_values, company_signals,
                                     rank_points)
from lab.schema import validate_rows

FIX = Path(__file__).parent / "fixtures"
FACTS = {n: json.loads((FIX / f"edgar_{n}.json").read_text()) for n in ("msft", "bp", "tsm")}


class FakeEdgar:
    ciks = {"MSFT": 789019, "BP": 313807, "TSM": 1046179}
    by_cik = {789019: FACTS["msft"], 313807: FACTS["bp"], 1046179: FACTS["tsm"]}

    def cik(self, t):
        return self.ciks.get(t)

    def facts(self, cik):
        return self.by_cik[cik]


def test_only_filings_public_before_cutoff_are_used():
    before = annual_values(FACTS["msft"], "net_income", date(2026, 7, 28))
    after = annual_values(FACTS["msft"], "net_income", date(2026, 7, 29))
    assert date(2026, 6, 30) not in before      # FY2026 10-K was filed on 29 July 2026
    assert date(2026, 6, 30) in after


def test_signals_from_real_filings():
    s, why, y0 = company_signals(FACTS["msft"], date(2026, 12, 3))
    assert why == "" and y0 == date(2026, 6, 30)
    assert set(s) == {"roa", "gross_profitability", "low_accruals", "roa_change", "low_asset_growth"}
    assert 0.1 < s["roa"] < 0.3
    s_bp, why, _ = company_signals(FACTS["bp"], date(2026, 12, 3))   # IFRS, no gross profit line
    assert why == "" and "gross_profitability" not in s_bp and "roa" in s_bp


def test_old_accounts_give_no_signals():
    s, why, _ = company_signals(FACTS["tsm"], date(2026, 12, 3))     # latest XBRL year in file: 2024
    assert s == {} and "old" in why


def test_rank_points():
    p = rank_points({"A": {"x": 1, "y": 1, "z": 1}, "B": {"x": 2, "y": 2, "z": 2}, "C": {"x": 3, "y": 3}})
    assert p["A"][0] == 0.0 and p["B"][0] == 66.7 and "C" not in p   # C has only 2 signals
    w = {"A": {"x": 1, "y": 0, "z": 0}, "B": {"x": 1, "y": 0, "z": 3}}
    pw = rank_points({"A": {"x": 1, "y": 1, "z": 1}, "B": {"x": 2, "y": 2, "z": 2}}, w)
    assert pw["B"][0] == 100.0 and {n for n, _ in pw["B"][1]} == {"x", "z"}   # zero-weight signal dropped


def test_engine_rows():
    hold = [{"ticker": "MSFT", "sec_ticker": "MSFT"}, {"ticker": "BP.L", "sec_ticker": "BP", "market": "LSE"},
            {"ticker": "TSM", "sec_ticker": "TSM"}, {"ticker": "RR.L", "sec_ticker": ""},
            {"ticker": "XYZ", "sec_ticker": "XYZ"}]
    asof = "2026-12-04"
    rows = FundamentalEngine(edgar=FakeEdgar(), issuer_accounts={}).score(asof, hold)
    by = {r["ticker"]: r for r in rows}
    assert by["MSFT"]["status"] == "RAW" and by["BP.L"]["status"] == "RAW"
    assert "earnings surprise paused" in by["MSFT"]["reason"]
    assert by["MSFT"]["engine_version"] == "0.4.0"
    assert by["MSFT"]["prob_beat_spy_20d"] is None and 0 <= by["MSFT"]["raw_score"] <= 100
    assert by["TSM"]["status"] == "NO_DATA" and "old" in by["TSM"]["reason"]
    assert "not an SEC filer" in by["RR.L"]["reason"]
    assert "not found" in by["XYZ"]["reason"]
    others = [dict(r, engine=e, row_id=f"{asof}|{e}|{r['ticker']}", status="NOT_BUILT",
                   prob_beat_spy_20d=None, raw_score=None) for e in ("quant", "macro", "news") for r in rows]
    full = [dict(r, run_id="r", created_utc="x") for r in rows + others]
    assert validate_rows(full, [h["ticker"] for h in hold], asof) == []


def test_weights_file_is_valid():
    from lab.engines.fundamental import load_weights
    w = load_weights()
    for market in ("US", "UK"):
        assert abs(sum(w[market].values()) - 1) < 0.01 and all(v >= 0 for v in w[market].values())


def test_uk_company_scored_from_bloomberg():
    hold = [{"ticker": "MSFT", "sec_ticker": "MSFT"}, {"ticker": "BP.L", "sec_ticker": "BP", "market": "LSE"},
            {"ticker": "RR.L", "sec_ticker": "", "market": "LSE"}]
    bb = {"RR.L": [dict(ticker="RR.L", fiscal_year_end=y + "-12-31", announced=a, total_assets=ta, net_income=ni,
                        revenue="17800", cost_of_revenue="13000", gross_profit="", cfo="3500", currency="GBP")
                   for y, a, ta, ni in (("2024", "2025-02-27", "35000", "2500"), ("2025", "2026-02-26", "38000", "3000"))]}
    rows = FundamentalEngine(edgar=FakeEdgar(), bloomberg=bb, issuer_accounts={}).score("2026-12-04", hold)
    rr = {r["ticker"]: r for r in rows}["RR.L"]
    assert rr["status"] == "RAW" and "Bloomberg accounts for year ending 2025-12-31" in rr["reason"]


def test_scoring_only_uses_accounts_even_with_earnings_key(monkeypatch):
    from lab.engines import fundamental
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "not-a-real-key")
    seen = {}
    original = fundamental.rank_points

    def capture(signals, weights):
        seen.update(signals)
        return original(signals, weights)

    def no_fetch(*args, **kwargs):
        raise AssertionError("unexpected network call")

    monkeypatch.setattr(fundamental, "rank_points", capture)
    monkeypatch.setattr(fundamental, "_get_json", no_fetch)
    holdings = [{"ticker": "MSFT", "sec_ticker": "MSFT"},
                {"ticker": "BP.L", "sec_ticker": "BP", "market": "LSE"}]
    rows = FundamentalEngine(edgar=FakeEdgar(), bloomberg={}).score("2026-12-04", holdings)
    assert all(r["status"] == "RAW" for r in rows)
    assert set(seen) == {"MSFT", "BP.L"}
    assert all("earnings_surprise" not in signals for signals in seen.values())
