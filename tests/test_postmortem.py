import copy
from datetime import date, datetime, timezone, timedelta
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO

from lab.combiner import VERSION
from lab.news_receipts import LONDON
from lab.earnings_policy import VERSIONS
from lab.postmortem import mature_outcomes, review, main
from lab.schema import make_row_id
from lab.scoring import outcome_id


DAY = "2026-12-07"
REPORT = "2026-12-19"
MARKETS = {t: "US" for t in ("AAA", "BBB", "CCC", "DDD", "EEE", "FFF")}
US = [(date.fromisoformat(DAY) + timedelta(days=i)).isoformat() for i in range(42)
      if (date.fromisoformat(DAY) + timedelta(days=i)).weekday() < 5
      and (date.fromisoformat(DAY) + timedelta(days=i)).isoformat() not in ("2026-12-25", "2027-01-01")]
UK = [d for d in US if d != "2026-12-28"]


def fixtures():
    scores, cards, outs = [], [], []
    for i, (ticker, actual) in enumerate(zip(MARKETS, [5, 4, 3, 2, 1, -1])):
        value = (i+1)*10
        for engine, version in VERSIONS.items():
            scores.append(dict(row_id=make_row_id(DAY, engine, ticker), asof_date=DAY,
                               ticker=ticker, engine=engine, engine_version=version,
                               raw_score=value, status="RAW", data_cutoff="2026-12-04",
                               run_id="ORIGINAL", created_utc=DAY+"T06:20:00Z"))
        cards.append(dict(card_id=f"{DAY}|{ticker}", asof_date=DAY, ticker=ticker,
                          house_score=value, engines_with_score=4, disagreement=35,
                          risk_level="high", run_id="ORIGINAL", combiner_version=VERSION,
                          created_utc=DAY+"T06:21:00Z"))
        outs.append(dict(outcome_id=outcome_id(DAY, ticker, 5), date=DAY, ticker=ticker,
                         horizon_days=5, from_date=DAY, to_date=US[4], stock_return_pct=actual+2,
                         spy_return_pct=2, excess_return_pct=actual,
                         created_utc="2026-12-14T06:15:00Z"))
    decisions = [dict(decision_id=f"{DAY}|CIO|FFF", decision_date="'"+DAY,
                      role="CIO", ticker="FFF", stance="UP", conviction=1,
                      created_utc=DAY+"T08:09:00Z", agent_run_id="COMMITTEE-20261207-0807",
                      reason="PRIVATE TEST REASON", action="ADD")]
    return scores, cards, decisions, outs


def result(f, day=REPORT, markets=MARKETS):
    return review(day, *f, markets, US, UK)


class PostmortemTests(unittest.TestCase):
    def test_reversed_ranks_and_cio_miss_with_traceable_ids(self):
        f = fixtures()
        original = copy.deepcopy(f)
        r = result(f)
        self.assertEqual(f, original)  # never mutates evidence
        self.assertEqual(r["status"], "DIAGNOSTIC_ONLY")
        early, target = r["horizons"]
        self.assertEqual(early["horizon_days"], 5)
        for who, data in early["ranks"].items():
            self.assertEqual((data["compared_dates"], data["reversed_dates"]), (1, 1), who)
            case = data["worst"]
            self.assertEqual(case["high_minus_low_pp"], -4.5)
            self.assertEqual(case["high_example"]["ticker"], "FFF")
            self.assertEqual(case["low_example"]["ticker"], "AAA")
            self.assertEqual(case["high_example"]["outcome_id"], outcome_id(DAY, "FFF", 5))
        self.assertEqual(early["ranks"]["house"]["worst"]["high_example"]["forecast_id"], f"{DAY}|FFF")
        self.assertEqual(early["cio"]["missed_calls"], 1)
        self.assertEqual(early["cio"]["worst"]["observed_flags"], ["DISAGREEMENT_GT_30", "HIGH_RISK"])
        self.assertNotIn("PRIVATE TEST REASON", str(r))
        self.assertEqual(target["cio"]["judged_calls"], 0)
        self.assertEqual(target["ranks"]["house"]["compared_dates"], 0)

    def test_rank_is_not_up_down_and_zero_cio_not_wrong(self):
        f = fixtures()
        for i, o in enumerate(f[3]):
            o.update(stock_return_pct=i-10, spy_return_pct=-5, excess_return_pct=i-5)
        r = result(f)["horizons"][0]
        self.assertEqual(r["ranks"]["house"]["compared_dates"], 1)
        self.assertEqual(r["ranks"]["house"]["reversed_dates"], 0)
        self.assertEqual(r["cio"]["judged_calls"], 0)
        self.assertEqual(r["cio"]["zero_excess_calls"], 1)
        self.assertEqual(r["cio"]["missed_calls"], 0)

    def test_legacy_shortened_late_and_duplicate_outcomes_excluded(self):
        f = fixtures()
        for change in [
            {"outcome_id": f"{DAY}|AAA|5|v1"},
            {"to_date": US[3]}, {"from_date": "2026-12-04"},
            {"created_utc": "2026-12-11T09:00:00Z"},
            {"created_utc": "2026-12-19T06:00:00Z"},
            {"excess_return_pct": "nan"}, {"excess_return_pct": 100},
        ]:
            outs = copy.deepcopy(f[3])
            outs[0].update(change)
            self.assertNotIn((DAY, "AAA", 5), mature_outcomes(outs, MARKETS, REPORT, US, UK), change)
        self.assertNotIn((DAY, "AAA", 5), mature_outcomes(f[3]+[f[3][0]], MARKETS, REPORT, US, UK))
        f[3][0]["to_date"] = US[3]
        f[3][1]["from_date"] = "2026-12-04"
        self.assertEqual(result(f)["horizons"][0]["ranks"]["house"]["compared_dates"], 0)

    def test_old_week_is_not_repeated_but_late_recording_can_be_reviewed(self):
        f = fixtures()
        self.assertEqual(result(f, "2026-12-26")["status"], "NO_ELIGIBLE_RESULTS")
        f[3][-1]["created_utc"] = "2026-12-21T06:15:00Z"
        r = result(f, "2026-12-26")["horizons"][0]
        self.assertEqual(r["ranks"]["house"]["compared_dates"], 1)
        self.assertEqual(r["ranks"]["house"]["worst"]["matched"], 6)
        self.assertEqual(r["cio"]["missed_calls"], 1)

    def test_cohorts_and_decision_timestamps_must_be_valid(self):
        f = fixtures()
        for s in f[0]:
            if s["engine"] == "quant":
                s["engine_version"] = "old"
        r = result(f)["horizons"][0]
        self.assertEqual(r["ranks"]["quant"]["compared_dates"], 0)
        self.assertEqual(r["ranks"]["house"]["compared_dates"], 0)
        self.assertEqual(r["cio"]["judged_calls"], 0)
        for stamp in (DAY+"T08:40:00Z", DAY+"T06:00:00Z", "2026-12-08T08:09:00Z"):
            f = fixtures()
            f[2][0]["created_utc"] = stamp
            self.assertEqual(result(f)["horizons"][0]["cio"]["judged_calls"], 0)
        f = fixtures()
        f[2].append(copy.deepcopy(f[2][0]))
        self.assertEqual(result(f)["horizons"][0]["cio"]["judged_calls"], 0)

    def test_london_entry_and_holiday_windows(self):
        f = fixtures()
        markets = dict(MARKETS, AAA="LSE")
        self.assertNotIn((DAY, "AAA", 5), mature_outcomes(f[3], markets, REPORT, US, UK))
        f[3][0]["from_date"] = UK[1]
        self.assertIn((DAY, "AAA", 5), mature_outcomes(f[3], markets, REPORT, US, UK))
        f[3][0]["from_date"] = UK[2]
        self.assertNotIn((DAY, "AAA", 5), mature_outcomes(f[3], markets, REPORT, US, UK))

    def test_ambiguous_score_ties_skip(self):
        f = fixtures()
        for c in f[1]:
            c["house_score"] = 50
        r = result(f)["horizons"][0]
        self.assertEqual(r["ranks"]["house"]["compared_dates"], 0)

    def test_twenty_day_target_only_after_full_endpoint(self):
        f = fixtures()
        f[3][:] = [dict(o, horizon_days=20,
                        outcome_id=outcome_id(DAY, o["ticker"], 20),
                        to_date=US[19], created_utc=US[20]+"T06:15:00Z") for o in f[3]]
        self.assertEqual(result(f)["status"], "NO_ELIGIBLE_RESULTS")
        later_review = (date.fromisoformat(US[20])+timedelta(days=2)).isoformat()
        r = result(f, later_review)
        self.assertEqual(r["horizons"][0]["ranks"]["house"]["compared_dates"], 0)
        self.assertEqual(r["horizons"][1]["ranks"]["house"]["reversed_dates"], 1)
        self.assertEqual(r["horizons"][1]["cio"]["missed_calls"], 1)

    def test_publisher_writes_only_receipt_and_failure_is_not_empty_success(self):
        from lab import sheet_writer
        day = datetime.now(timezone.utc).astimezone(LONDON).date().isoformat()
        for fail in (False, True):
            kwargs = {"side_effect": RuntimeError("bad header")} if fail else {"return_value": result(fixtures())}
            with patch.object(sheet_writer, "SheetsClient"), patch.object(sheet_writer, "write_rows") as write, \
                 patch("lab.postmortem.run", **kwargs), redirect_stdout(StringIO()):
                self.assertEqual(main(["--date", day]), int(fail))
                write.assert_called_once()
                tab, _, rows, id_key, _ = write.call_args.args
                self.assertEqual((tab, id_key, len(rows)), ("RUN_LOG_V3", "log_id", 1))
                self.assertEqual(rows[0]["step"], "postmortem")
                self.assertEqual(rows[0]["status"], "FAILED" if fail else "OK")

    def test_read_only_never_writes(self):
        from lab import sheet_writer
        with patch.object(sheet_writer, "SheetsClient"), patch.object(sheet_writer, "write_rows") as write, \
             patch("lab.postmortem.run", return_value=result(fixtures())), redirect_stdout(StringIO()):
            self.assertEqual(main(["--date", REPORT, "--read-only"]), 0)
            write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
