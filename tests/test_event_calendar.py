import json
import tempfile
import unittest
from pathlib import Path

from lab.event_calendar import PATH, upcoming
from lab.universe import load_holdings


class EventCalendarTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "calendar.json"
        self.snapshot = {
            "checked_on": "2026-12-05",
            "events": [
                self.event("2026-12-05", "AVGO", "EARNINGS"),
                self.event("2026-12-09", "FED", "RATE_DECISION"),
                self.event("2026-12-10", "TSM", "EX_DIVIDEND"),
                self.event("2026-12-17", "BOE", "RATE_DECISION"),
                self.event("2026-12-17", "ECB", "RATE_DECISION"),
                self.event("2026-12-19", "MU", "EARNINGS"),
                self.event("2027-01-27", "FED", "RATE_DECISION", "TENTATIVE"),
            ],
        }
        self.save()

    def event(self, day, subject, kind, status="ANNOUNCED"):
        return dict(date=day, subject=subject, kind=kind, status=status,
                    label="Fixture event", source_url="https://example.org/source")

    def save(self):
        self.path.write_text(json.dumps(self.snapshot))

    def test_current_seed_is_valid(self):
        snapshot = json.loads(PATH.read_text())
        tickers = {h["ticker"] for h in load_holdings()}
        self.assertEqual(upcoming(snapshot["checked_on"], tickers)["freshness"], "CURRENT")

    def test_window_is_bounded_and_filters_nonholdings(self):
        result = upcoming("2026-12-05", {"AVGO", "MU"}, self.path)
        self.assertEqual(result["freshness"], "CURRENT")
        self.assertTrue(result["coverage"].startswith("PARTIAL"))
        self.assertEqual({e["subject"] for e in result["events"]}, {"FED", "AVGO", "BOE", "ECB"})
        self.assertEqual(result["window_end_exclusive"], "2026-12-19")
        self.assertTrue(any(e["date"] == "2026-12-05" for e in result["events"]))
        result = upcoming("2026-12-07", {"MU", "TSM"}, self.path)
        self.assertEqual({e["kind"] for e in result["events"]},
                         {"RATE_DECISION", "EX_DIVIDEND", "EARNINGS"})

    def test_stale_future_or_missing_are_not_no_events(self):
        self.assertEqual(upcoming("2026-12-12", {"MU"}, self.path)["freshness"], "CURRENT")
        self.assertEqual(upcoming("2026-12-13", {"MU"}, self.path)["freshness"], "STALE")
        self.assertEqual(upcoming("2026-12-04", {"MU"}, self.path)["freshness"], "UNAVAILABLE")
        self.assertEqual(upcoming("2026-12-07", {"MU"}, self.path.parent / "missing")["freshness"],
                         "UNAVAILABLE")
        self.assertEqual(upcoming("2027-01-20", set(), self.path)["events"][0]["status"], "TENTATIVE")

    def test_bad_or_duplicate_event_fails_closed(self):
        self.snapshot["events"].append(self.snapshot["events"][0])
        self.save()
        self.assertEqual(upcoming("2026-12-07", {"AVGO"}, self.path)["freshness"], "UNAVAILABLE")
        self.snapshot["events"].pop()
        self.snapshot["events"][0]["source_url"] = ""
        self.save()
        self.assertEqual(upcoming("2026-12-07", {"AVGO"}, self.path)["events"], [])

    def test_health_receipt_keeps_measured_status_when_calendar_unavailable(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from lab.health import main
        from lab import sheet_writer

        for measured, expected, exit_code in [("OK", "OK", 0), ("PARTIAL", "PARTIAL", 0),
                                              ("FAILED", "FAILED", 1)]:
            with patch.object(sheet_writer, "SheetsClient"), \
                 patch.object(sheet_writer, "write_rows") as write, \
                 patch("lab.health.inspect_daily", return_value=(measured, {"problems": []})), \
                 patch("lab.event_calendar.upcoming", return_value=upcoming(
                     "2026-12-04", set(), self.path)), \
                 patch.dict("os.environ", {"GITHUB_STEP_SUMMARY": ""}), redirect_stdout(StringIO()):
                self.assertEqual(main(["--step", "daily", "--status", "success",
                                       "--date", "2026-12-07"]), exit_code)
                tab, _, rows, *_ = write.call_args.args
                self.assertEqual(tab, "RUN_LOG_V3")
                self.assertEqual(rows[0]["status"], expected)
                self.assertEqual(json.loads(rows[0]["detail"])["event_calendar"]["freshness"],
                                 "UNAVAILABLE")
