from datetime import date

from lab.data.bloomberg import check_row, load_accounts, values_from_rows
from lab.engines.fundamental import signals_from_values

HEAD = "ticker,fiscal_year_end,announced,total_assets,net_income,revenue,cost_of_revenue,gross_profit,cfo,currency\n"


def test_checks_and_point_in_time(tmp_path):
    (tmp_path / "a.csv").write_text(HEAD +
        "RR.L,2024-12-31,2025-02-27,35000,2500,17800,13000,,3500,GBP\n"
        "RR.L,2025-12-31,2026-02-26,38000,3000,19000,13500,,4000,GBP\n"
        "RR.L,2023-12-31,2023-12-30,1,1,1,1,,1,GBP\n"          # announced before year end -> skipped
        "XXX,2024-12-31,2025-02-27,1,1,1,1,,1,GBP\n")           # unknown ticker -> skipped
    acc, problems = load_accounts({"RR.L"}, tmp_path)
    assert len(acc["RR.L"]) == 2 and len(problems) == 2
    # on 1 Jan 2026 only the 2024 accounts are public
    v = values_from_rows(acc["RR.L"], date(2026, 1, 1))
    s, why, y0 = signals_from_values(v, date(2026, 1, 1))
    assert y0 == date(2024, 12, 31) and round(s["roa"], 4) == round(2500 / 35000, 4) and "roa_change" not in s
    # after 26 Feb 2026 both years: change signals appear, gross profit from revenue - cost
    s, _, y0 = signals_from_values(values_from_rows(acc["RR.L"], date(2026, 3, 1)), date(2026, 3, 1))
    assert y0 == date(2025, 12, 31) and "roa_change" in s and "low_asset_growth" in s
    assert round(s["gross_profitability"], 4) == round((19000 - 13500) / 38000, 4)


def test_bad_columns(tmp_path):
    (tmp_path / "b.csv").write_text("ticker,year\nRR.L,2024\n")
    acc, problems = load_accounts({"RR.L"}, tmp_path)
    assert acc == {} and "missing columns" in problems[0]


def test_row_reasons():
    ok = dict(ticker="RR.L", fiscal_year_end="2024-12-31", announced="2025-02-27", total_assets="1",
              net_income="1", revenue="", cost_of_revenue="", gross_profit="", cfo="", currency="GBP")
    assert check_row(ok, {"RR.L"}) == ""
    assert "total_assets" in check_row(dict(ok, total_assets="-5"), {"RR.L"})
    assert "400 days" in check_row(dict(ok, announced="2026-06-01"), {"RR.L"})
