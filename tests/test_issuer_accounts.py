"""Reviewed issuer data: source precedence, point-in-time controls and coverage."""
import csv
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lab.data.issuer_accounts import COLUMNS, check_row, load_issuer_accounts, public_values
from lab.engines.fundamental import FundamentalEngine, signals_from_values
from tests.test_fundamental import FakeEdgar, FACTS

TICKERS = {"RR.L", "ONT.L", "LGEN.L", "FSG.L", "EMG.L", "TSM", "NBIS"}


def holdings():
    return [
        {"ticker": t, "sec_ticker": t if t in {"TSM", "NBIS"} else "",
         "market": "LSE" if t.endswith(".L") else "US"} for t in sorted(TICKERS)
    ] + [{"ticker": "IGLN.L", "market": "LSE"}, {"ticker": "ETH", "market": "CRYPTO"},
         {"ticker": "ANT", "market": "OTHER"}, {"ticker": "MSFT", "sec_ticker": "MSFT"}]


def test_reviewed_snapshot_covers_seven_issuers():
    records, problems = load_issuer_accounts(TICKERS)
    assert not problems
    assert set(records) == TICKERS
    for t, group in records.items():
        assert len(group) == 2
        signals, why, year = signals_from_values(public_values(group, date(2026, 12, 4)), date(2026, 12, 4))
        assert not why and year.year >= 2025
        assert len(signals) == (5 if t in {"RR.L", "ONT.L", "TSM"} else 4)
        assert "earnings_surprise" not in signals


def test_source_date_cutoff_and_staleness():
    records, _ = load_issuer_accounts({"RR.L"})
    data = records["RR.L"]
    assert not public_values(data, date(2025, 2, 26))["assets"]
    before = public_values(data, date(2026, 2, 25))
    assert set(before["assets"]) == {date(2024, 12, 31)}
    after = public_values(data, date(2026, 2, 26))
    assert set(after["assets"]) == {date(2024, 12, 31), date(2025, 12, 31)}
    sig, why, _ = signals_from_values(public_values(data, date(2027, 8, 1)), date(2027, 8, 1))
    assert not sig and "old" in why


def test_invalid_source_rows_and_duplicate_periods():
    rows, _ = load_issuer_accounts({"RR.L"})
    first, second = rows["RR.L"]
    for field, invalid in (("cfo", "nan"), ("net_income", "inf"), ("total_assets", "0"),
                           ("gross_profit", "0"), ("amount_unit", "millions"),
                           ("source_url", "not a link"), ("announced", "2024-01-01")):
        assert check_row(dict(first, **{field: invalid}))
    with TemporaryDirectory() as folder:
        path = Path(folder) / "input.csv"
        for pair in ((first, dict(second, currency="USD")), (first, first),
                     (first, dict(second, net_income="nan"))):
            with path.open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=COLUMNS)
                writer.writeheader()
                writer.writerows(pair)
            loaded, errors = load_issuer_accounts({"RR.L"}, Path(folder))
            assert not loaded and errors


def test_engine_scores_reviewed_issuers_with_edgar_fallback():
    rows = FundamentalEngine(edgar=FakeEdgar(), bloomberg={}).score("2026-12-05", holdings())
    by = {r["ticker"]: r for r in rows}
    for t in TICKERS:
        assert by[t]["status"] == "RAW"
        assert "reviewed public annual accounts" in by[t]["reason"]
        assert by[t]["prob_beat_spy_20d"] is None
    assert by["MSFT"]["status"] == "RAW" and "SEC EDGAR" in by["MSFT"]["reason"]
    for t in ("IGLN.L", "ETH", "ANT"):
        assert by[t]["status"] == "NO_DATA"
    assert "not a company" in by["ETH"]["reason"]
    assert "not a company" in by["IGLN.L"]["reason"]


def test_no_sec_credentials_still_scores_public_accounts():
    with patch.dict("os.environ", {"SEC_USER_AGENT": ""}):
        rows = FundamentalEngine(bloomberg={}).score("2026-12-05", holdings())
    by = {r["ticker"]: r for r in rows}
    assert all(by[t]["status"] == "RAW" for t in TICKERS)
    assert "SEC_USER_AGENT secret missing" in by["MSFT"]["reason"]


def test_newer_usable_sec_source_takes_precedence():
    class NewerEdgar(FakeEdgar):
        def facts(self, cik):
            # Simulate a new 2026 annual statement for the fixture issuer.
            return FACTS["msft"] if cik == self.ciks["TSM"] else super().facts(cik)
    rows = FundamentalEngine(edgar=NewerEdgar(), bloomberg={}).score("2026-12-05", holdings())
    by = {r["ticker"]: r for r in rows}
    assert "SEC EDGAR accounts for year ending 2026-06-30" in by["TSM"]["reason"]
