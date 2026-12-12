from lab.weekly_guard import pending, week_days

LOG_OK = [{"step": "postmortem", "status": "OK", "date": "2026-12-12"}]


def test_nothing_done_runs_everything():
    assert pending("2026-12-19", {"2026-12-12"}, {"2026-12-12"}, LOG_OK) == {
        "report": True, "human": True, "postmortem": True}


def test_everything_done_skips_everything():
    r = pending("2026-12-12", {"2026-12-12"}, {"2026-12-12"}, LOG_OK)
    assert r == {"report": False, "human": False, "postmortem": False}


def test_half_done_repeats_only_the_missing_part():
    r = pending("2026-12-12", {"2026-12-12"}, set(), [])
    assert r == {"report": False, "human": True, "postmortem": True}
    failed = [{"step": "postmortem", "status": "FAILED", "date": "2026-12-12"}]
    assert pending("2026-12-12", {"2026-12-12"}, {"2026-12-12"}, failed)["postmortem"] is True


def test_sunday_delayed_start_counts_saturday_but_a_weekday_does_not():
    assert week_days("2026-12-13") == {"2026-12-13", "2026-12-12"}
    assert week_days("2026-12-12") == {"2026-12-12"}
    assert pending("2026-12-13", {"2026-12-12"}, {"2026-12-12"}, LOG_OK) == {
        "report": False, "human": False, "postmortem": False}
    assert pending("2026-12-16", {"2026-12-12"}, {"2026-12-12"}, LOG_OK)["report"] is True


def test_force_runs_everything():
    assert all(pending("2026-12-12", {"2026-12-12"}, {"2026-12-12"}, LOG_OK, force=True).values())
