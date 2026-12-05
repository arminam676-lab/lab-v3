from lab.health import COLUMNS, make_row


def test_rows():
    ok = make_row("daily", "success", "2026-12-07", "", "u", "t")
    bad = make_row("orders", "failure", "2026-12-07", "", "u", "t")
    assert ok["status"] == "OK" and ok["log_id"] == "2026-12-07|daily" and set(ok) == set(COLUMNS)
    assert bad["status"] == "FAILED" and "failure" in bad["detail"]
