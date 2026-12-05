from lab.health import COLUMNS, make_row


def test_rows():
    ok = make_row("daily", "success", "2026-12-07", "", "u", "t")
    bad = make_row("orders", "failure", "2026-12-07", "", "u", "t")
    assert ok["status"] == "OK" and ok["log_id"] == "2026-12-07|daily" and set(ok) == set(COLUMNS)
    assert bad["status"] == "FAILED" and "failure" in bad["detail"]


from datetime import datetime, timezone
from copy import deepcopy

from lab.combiner import CARD_COLUMNS
from lab.health import audit_day, inspect_daily, inspect_weekly
from lab.schema import ENGINES, COLUMNS as SCORE_COLUMNS
from tests.test_books import FakeClient

DAY = "2026-12-07"
TICKERS = {"AAA", "BBB", "CCC", "IGLN.L"}
STAMP = "2026-12-07T06:20:00Z"


def grid(columns, rows):
    return [columns] + [[r.get(c, "") for c in columns] for r in rows]


def complete_client():
    scores, cards = [], []
    for t in sorted(TICKERS):
        for e in ENGINES:
            scored = t != "IGLN.L" and e != "news"
            scores.append(dict(row_id=f"{DAY}|{e}|{t}", asof_date=DAY, ticker=t, engine=e,
                               engine_version="test", status="RAW" if scored else "NO_DATA",
                               raw_score=60 if scored else "", horizon_days=20,
                               reason="test score" if scored else
                               ("news reader completed 4/4; no eligible news forms" if e=="news" else "known limitation"),
                               data_cutoff="2026-12-06", run_id="RUN", created_utc=STAMP))
        cards.append(dict(card_id=f"{DAY}|{t}", asof_date=DAY, ticker=t, run_id="RUN", created_utc=STAMP))
    from lab.report_card import REPORT_COLUMNS
    return FakeClient({"ENGINE_SCORES": grid(SCORE_COLUMNS, scores), "CARDS": grid(CARD_COLUMNS, cards),
                       "RUN_LOG_V3": [COLUMNS], "ENGINE_REPORT": [REPORT_COLUMNS]})


def test_complete_publication_quiet_news_is_not_failure():
    client = complete_client()
    status, detail = inspect_daily(client, DAY, TICKERS)
    assert status == "OK" and detail["actual_scores"] == 16 and detail["actual_cards"] == 4
    assert detail["coverage"]["news"]["no_data"] == 4
    assert detail["coverage"]["fundamental"]["unscored"] == ["IGLN.L"]


def test_degraded_engine_does_not_masquerade_as_success():
    client = complete_client()
    s = SCORE_COLUMNS.index("status")
    raw = SCORE_COLUMNS.index("raw_score")
    reason = SCORE_COLUMNS.index("reason")
    rows = client.tabs["ENGINE_SCORES"]
    rows[1][s], rows[1][raw], rows[1][reason] = "ERROR", "", "test source error"
    next(r for r in rows[1:] if r[3]=="news")[reason] = "news reader receipt missing"
    status, detail = inspect_daily(client, DAY, TICKERS)
    assert status == "PARTIAL"
    assert any("news:" in w for w in detail["warnings"])
    assert any("errors" in w for w in detail["warnings"])


def test_missing_mixed_and_late_batches_fail_closed():
    for case in ("missing", "duplicate", "mixed", "late", "same_day_cutoff"):
        client = complete_client()
        rows, cards = client.tabs["ENGINE_SCORES"], client.tabs["CARDS"]
        if case == "missing":
            cards.pop()
        elif case == "duplicate":
            rows.append(deepcopy(rows[1]))
        elif case == "mixed":
            cards[1][CARD_COLUMNS.index("run_id")] = "other"
        elif case == "late":
            rows[1][SCORE_COLUMNS.index("created_utc")] = "2026-12-07T08:07:00Z"
        elif case == "same_day_cutoff":
            rows[1][SCORE_COLUMNS.index("data_cutoff")] = DAY
        status, detail = inspect_daily(client, DAY, TICKERS)
        assert status == "FAILED" and detail["problems"], case


def test_distinct_github_attempts_never_replace_each_other():
    a = make_row("daily", "success", DAY, "", "u", STAMP, "123|1")
    b = make_row("daily", "partial", DAY, "error", "u", STAMP, "123|2")
    assert a["log_id"] != b["log_id"] and b["status"] == "PARTIAL"


def test_manual_audit_distinguishes_pending_missing_and_weekend():
    client = complete_client()
    early = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)
    late = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
    snapshot = deepcopy(client.tabs)
    assert audit_day(client, DAY, TICKERS, early, True)["daily"]["status"] == "PENDING"
    result = audit_day(client, DAY, TICKERS, late, True)
    assert result["daily"]["status"] == "MISSING" and result["daily"]["published_status"] == "OK"
    assert result["news_reader"]["status"] == "MISSING"
    assert result["orders"]["status"] == "MISSING"
    sat = audit_day(client, "2026-12-05", TICKERS, late, False)
    assert sat["daily"]["status"] == "NOT_SCHEDULED" and sat["weekly_report"]["status"] == "MISSING"
    assert client.tabs == snapshot


def test_weekly_requires_all_expected_report_rows():
    from lab.report_card import REPORT_COLUMNS, HORIZONS
    client = complete_client()
    assert inspect_weekly(client, "2026-12-05")[0] == "MISSING"
    rows = [dict(report_id=f"2026-12-05|{who}|{src}|{h}", date="2026-12-05", who=who, source=src,
                 horizon_days=h) for who in ENGINES+["house"] for src in ("backtest","live") for h in HORIZONS]
    client.tabs["ENGINE_REPORT"] = grid(REPORT_COLUMNS, rows)
    assert inspect_weekly(client, "2026-12-05")[0] == "OK"
    client.tabs["ENGINE_REPORT"].pop()
    assert inspect_weekly(client, "2026-12-05")[0] == "PARTIAL"
