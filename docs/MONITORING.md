# Operational monitoring (5 Dec 2026)

No new scheduled agent, workflow schedule or Sheet tab.

The existing daily GitHub workflow already calls `lab.health`. It now checks
the actual published ENGINE_SCORES and CARDS, not simply the exit status of
the job or a rerun's local artifact. It checks the entire original holding
set, exact unique row and card IDs, a common run ID, stated creation times,
and score validation. The publication code still enforces the 08:07 London
deadline. Creation timestamps alone cannot prove the time of a remote write.

| Receipt | Meaning |
|---|---|
| OK | Job succeeded and the expected forecast batch passed the checks. |
| PARTIAL | Batch is present, but at least one engine has errors, unexpected missing coverage, insufficient ranks, or an incomplete news handoff. |
| FAILED | Failed job or missing, mixed, invalid or untimely forecast batch. |
| OK with MARKET_CLOSED detail | Scheduled weekday check ran when New York was closed; no forecast expected. |

Each daily receipt records how many names each engine actually scored, counts
of NO_DATA/ERROR/NOT_BUILT, uncovered tickers and concrete warnings. The
known current data limitations for IGLN.L, ANT and ETH are coverage counts,
not automatic failures; an error on any holding is still a warning. Complete
news search with no eligible stories is not a failed run. This health check
does not judge predictive skill or calibrate any score.

GitHub-generated health IDs include the real run ID and attempt, preserving
prior run receipts when a new run occurs. Historical log IDs and records are
left unchanged. At the end of the existing workflow the health result is also
visible in the Actions step summary; malformed or missing original forecast
batches fail the job after logging. A PARTIAL receipt warns without blocking
other engines. Read today's most recent timestamped receipt, not an arbitrary
first row with the same date. The original news receipt format is unchanged.

## Read-only check for missed handoffs

With an authorised Sheets token, run:

    python -m lab.health --audit --date 2026-12-07

This never writes any cell. It checks the News Reader receipt and the daily
and orders completion records, and on Saturdays checks all 20 actual
ENGINE_REPORT row IDs. After the applicable deadline (08:07 London for news
and daily; 08:55 UTC for orders; 08:45 UTC for weekly report), absence is
MISSING rather than PENDING. Weekends and weekday NYSE holidays are marked
separately. The log status and observed publication status are separate:
a missing receipt cannot prove a run failed; an old OK receipt cannot prove
the forecast was valid. Likewise a weekly report may contain no evidence
yet or a negative result and still have completed operationally.

This command uses the current holdings/schema and is intended for the current
Lab v3 cohort, not retroactive reclassification of historical experiments.
If GitHub cannot authenticate to the Sheet, or a job never starts, it cannot
write its receipt. Use GitHub Actions history to distinguish those cases;
a missing row alone does not establish the cause. There is no independent
always-on alarm or new schedule. Existing Claude brief/review instructions
should surface PARTIAL and FAILED receipts and missing due runs, without
treating no data as a neutral score.

## Verification before merge

Tests use synthetic rows. In a separate read-only check of the existing live
data, the 4 Dec historical daily receipt was OK but the published creation
date was 5 Dec; news and orders had no completion receipts, and the 5 Dec
weekly report had no rows. These pre-safeguard records were not rewritten.
The next live weekday run will be the first actual run of the new checks.

## cron-job.org starters (outside GitHub; GitHub's own timers are best-effort)

Each job is an HTTP POST to `https://api.github.com/repos/arminam676-lab/lab-v3/actions/workflows/<file>/dispatches`
with headers `Accept: application/vnd.github+json`, `Authorization: Bearer <the same fine-grained token the daily job uses>`,
`X-GitHub-Api-Version: 2022-11-28`, `Content-Type: application/json` and body `{"ref":"main"}`. Times are UTC.

| Job | File | Schedule | Why |
|---|---|---|---|
| daily engines | `daily.yml` | Mon-Fri 06:10 London (existing) | morning forecasts |
| committee orders | `orders.yml` | Mon-Fri 08:40 UTC, and again 09:20 UTC | sizes the committee/engines/trend orders; repeats are no-ops |
| weekly report | `weekly-report.yml` | Saturday 08:30 UTC (optionally again 12:30) | ENGINE_REPORT, HUMAN_REPORT, postmortem; `lab/weekly_guard.py` skips parts already done |
