import json
from datetime import datetime, timezone

from lab.engines.news import NewsEngine, story_value, parse_time
from lab.news_receipts import FORM_COLUMNS, rows_from_grid

HOLD = [{"ticker": "NVDA"}, {"ticker": "BP.L"}, {"ticker": "PFE"}]
DAY = "2026-12-04"
NOW = datetime(2026, 12, 4, 6, 15, tzinfo=timezone.utc)
RUN = "NEWS-20261204-0530"


def form(**kw):
    f = {"form_id": "NF-20261203-NVDA-1", "published_utc": "2026-12-03T14:00:00Z", "ticker": "NVDA",
         "headline": "h", "source_url": "https://example.invalid/news", "event_type": "EARNINGS",
         "direction": "GOOD", "magnitude": "2", "novelty": "NEW", "already_priced": "NO", "confidence": "HIGH",
         "agent_run_id": RUN, "filled_utc": "2026-12-04T05:45:00Z"}
    f.update(kw)
    return f


def receipt(status="OK", added=0, searched=None, completed="2026-12-04T05:50:00Z", **detail):
    return {"log_id": DAY + "|news_reader|" + RUN, "date": DAY, "step": "news_reader", "status": status,
            "detail": json.dumps(dict(run_id=RUN, searched_tickers=searched if searched is not None else
                                      [h["ticker"] for h in HOLD], rows_added=added,
                                      window_start_utc="2026-12-02T05:30:00Z",
                                      window_end_utc="2026-12-04T05:30:00Z", **detail)),
            "created_utc": completed}


def score(forms, logs, now=NOW):
    return NewsEngine(forms=forms, receipts=logs, now=now).score(DAY, HOLD)


def assert_empty(rows, why):
    assert len(rows) == len(HOLD)
    assert all(r["status"] == "NO_DATA" and r["raw_score"] is None and why in r["reason"] for r in rows)


def test_formula():
    end = parse_time("2026-12-04")
    assert story_value(form(), end) == (2.0, "")
    assert story_value(form(direction="BAD", already_priced="YES"), end)[0] == -0.4
    assert story_value(form(published_utc="2026-12-01T14:00:00Z"), end)[0] == 2.0 * 0.7 ** 2


def test_time_rules_and_bad_rows():
    end = parse_time("2026-12-04")
    assert story_value(form(published_utc="2026-12-04T08:00:00Z"), end) == (None, "after cutoff")
    assert story_value(form(published_utc="2026-11-20"), end) == (None, "too old")
    assert story_value(form(direction="GREAT"), end)[1].startswith("bad")
    assert story_value(form(event_type="RUMOUR"), end)[1] == "bad event_type"


def test_engine_rows():
    forms = [form(), form(form_id="NF-20261203-BP.L-1", direction="BAD", magnitude="1", ticker="BP.L"),
             form(form_id="old-1", ticker="ZZZ", agent_run_id="NEWS-20261203-0530"),
             form(form_id="old-2", direction="??", agent_run_id="NEWS-20261203-0530")]
    rows = {r["ticker"]: r for r in score(forms, [receipt(added=2)])}
    assert rows["NVDA"]["status"] == "RAW" and rows["NVDA"]["raw_score"] == 66.0
    assert rows["BP.L"]["raw_score"] == 42.0 and rows["NVDA"]["prob_beat_spy_20d"] is None
    assert rows["PFE"]["status"] == "NO_DATA" and rows["PFE"]["raw_score"] is None
    assert "2 unusable" in rows["NVDA"]["reason"]


def test_missing_run_is_not_no_news():
    assert_empty(score([], []), "receipt missing")
    assert_empty(score([form()], []), "receipt missing")
    assert_empty(score([], [receipt()]), "completed 3/3; no eligible news")


def test_late_partial_failed_or_incomplete_receipt_gates_scoring():
    for state in ("PARTIAL", "FAILED"):
        assert_empty(score([], [receipt(status=state)]), state.lower())
    assert_empty(score([], [receipt(searched=["NVDA", "BP.L"])]), "incomplete")
    assert_empty(score([], [receipt(searched=["NVDA", "BP.L", "BP.L"])]), "incomplete")
    assert_empty(score([], [receipt(completed="2026-12-04T06:16:00Z")]), "late or invalid")
    assert_empty(score([], [receipt(completed="2026-12-04T08:08:00Z")],
                       datetime(2026, 12, 4, 12, tzinfo=timezone.utc)), "late or invalid")
    assert_empty(score([], [receipt(completed=DAY)]), "late or invalid")
    malformed = dict(receipt(), detail="{not JSON")
    assert_empty(score([], [malformed]), "malformed")
    assert_empty(score([], [receipt(), receipt()]), "ambiguous")


def test_receipt_must_match_actual_batch():
    assert_empty(score([], [receipt(added=1)]), "does not match")
    assert_empty(score([form(), form()], [receipt(added=2)]), "does not match")
    assert_empty(score([form(filled_utc="2026-12-04T05:51:00Z")], [receipt(added=1)]), "does not match")
    assert_empty(score([form(published_utc="2026-12-03")], [receipt(added=1)]), "does not match")
    assert_empty(score([form(direction="??")], [receipt(added=1)]), "does not match")


def test_today_story_does_not_gain_a_score_and_later_forms_not_read():
    rows = score([form(published_utc="2026-12-04T04:00:00Z")], [receipt(added=1)])
    assert_empty(rows, "no eligible news")
    rows = score([form(agent_run_id="NEWS-20261203-0530", filled_utc="2026-12-04T06:10:00Z")],
                 [receipt()])
    assert_empty(rows, "no eligible news")


def test_headers_are_checked():
    assert rows_from_grid([FORM_COLUMNS], FORM_COLUMNS, "NEWS_FORMS") == []
    try:
        rows_from_grid([["wrong"]], FORM_COLUMNS, "NEWS_FORMS")
    except RuntimeError as exc:
        assert "header mismatch" in str(exc)
    else:
        raise AssertionError("invalid header accepted")


def test_monday_requires_weekend_window_and_receipt_keeps_no_news_distinct():
    from datetime import date
    from lab.news_receipts import completion
    monday = "2026-12-07"
    run = "NEWS-20261207-0530"
    r = receipt()
    r.update(log_id=monday + "|news_reader|" + run, date=monday, created_utc=monday + "T05:50:00Z")
    d = json.loads(r["detail"])
    d.update(run_id=run, window_start_utc="2026-12-05T05:30:00Z", window_end_utc=monday+"T05:30:00Z")
    r["detail"] = json.dumps(d)
    args = ([r], date.fromisoformat(monday), {h["ticker"] for h in HOLD}, parse_time(monday+"T06:15:00Z"))
    assert completion(*args)[0] is None
    d["window_start_utc"] = "2026-12-03T05:30:00Z"
    r["detail"] = json.dumps(d)
    assert completion(*args)[0]["rows_added"] == 0
