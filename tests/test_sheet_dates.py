from lab.run_books import read_tab, sheet_date


class _Client:
    def get(self, rng):
        return [["snapshot_id", "date", "units"], ["2026-12-07|NVDA", 46363, "2"], ["2026-12-04|NVDA", "2026-12-04", "2"]]


def test_sheet_serial_dates():
    assert sheet_date(46363) == "2026-12-07"
    assert sheet_date("46363") == "2026-12-07"
    assert sheet_date("2026-12-04") == "2026-12-04"
    assert sheet_date("12.5") == "12.5" and sheet_date("2026") == "2026"
    rows = read_tab(_Client(), "ETORO_SNAPSHOT")
    assert [r["date"] for r in rows] == ["2026-12-07", "2026-12-04"] and rows[0]["units"] == "2"
