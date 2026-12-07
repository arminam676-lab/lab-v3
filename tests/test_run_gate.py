from lab.run_gate import london_date, should_run


def _run(id_, event="schedule", conclusion="success", created="2026-12-07T06:16:00Z", branch="main"):
    return {"id": id_, "event": event, "conclusion": conclusion, "created_at": created, "head_branch": branch}


def test_push_and_pr_always_run():
    assert should_run([_run(1)], "push", 9, "2026-12-07")[0]
    assert should_run([_run(1)], "pull_request", 9, "2026-12-07")[0]


def test_skip_after_success_today():
    assert not should_run([_run(1)], "schedule", 9, "2026-12-07")[0]
    assert not should_run([_run(1, event="workflow_dispatch")], "workflow_dispatch", 9, "2026-12-07")[0]


def test_retry_after_failure_or_other_day_or_push():
    assert should_run([_run(1, conclusion="failure")], "schedule", 9, "2026-12-07")[0]
    assert should_run([_run(1, created="2026-12-04T06:16:00Z")], "schedule", 9, "2026-12-07")[0]
    assert should_run([_run(1, event="push")], "schedule", 9, "2026-12-07")[0]
    assert should_run([_run(1, branch="other")], "schedule", 9, "2026-12-07")[0]
    assert should_run([_run(9)], "schedule", 9, "2026-12-07")[0]          # itself
    assert should_run([], "schedule", 9, "2026-12-07")[0]


def test_force_and_london_date():
    assert should_run([_run(1)], "workflow_dispatch", 9, "2026-12-07", force=True)[0]
    assert london_date("2026-07-01T23:30:00Z") == "2026-07-02"         # summer time
    assert london_date("2026-12-07T23:30:00Z") == "2026-12-07"
