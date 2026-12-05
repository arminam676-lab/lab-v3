# News Reader completion receipt

No additional scheduled task or Sheet tab is necessary. Use the existing
`RUN_LOG_V3` table, in addition to `NEWS_FORMS`. The existing 05:30 London
weekday schedule remains unchanged.

## At the end of every agent run

After appending and verifying all qualifying news forms (including zero),
append one receipt. Never overwrite existing log rows or fabricate a result.
Use the existing exact seven-column header:

| Field | Value |
|---|---|
| log_id | London run date + `\|news_reader\|` + actual agent_run_id |
| date | London date (YYYY-MM-DD) |
| step | news_reader |
| status | OK only if every holding was searched successfully and writes verified; PARTIAL if any holding or verification incomplete; FAILED if the task could not complete |
| detail | Single JSON object described below |
| github_run_url | Blank (this is not a GitHub job) |
| created_utc | Actual receipt completion time with explicit UTC timezone |

Detail JSON (illustrative only; never actually write sample values):

```json
{"run_id":"NEWS-20261207-0530","searched_tickers":["EXAMPLE"],"rows_added":0,"window_start_utc":"2026-12-03T05:30:00Z","window_end_utc":"2026-12-07T05:30:00Z","problems":[]}
```

List every successfully searched ticker (including those without qualifying stories)
exactly once. The actual current holdings list is the source of truth. Use the
same run ID on all appended forms; report the exact number of rows added.
Use the actual search window, at least 48 hours on ordinary weekdays and 96
hours on Monday; longer initial/recovery windows are permitted. Report a log
write failure in the task message. Do not backdate receipts. Check for the
same log ID and stop on conflict rather than appending a duplicate. Verify
the receipt by reading back the exact seven columns. Stop before any other
tab or scoring changes. Only the existing log is added to the write scope.

## Daily engine

- Reject missing, partial, failed, ambiguous, malformed or late receipts;
  affected news rows are NO_DATA with a specific reason. Other engines continue.
- Require every current holding, a valid search window and the exact count
  of new form rows linked to that run. Reject duplicate IDs and invalid
  provenance. Only forms filled by the receipt time are eligible, and only
  stories published before UTC midnight on the scoring date enter scoring.
- A complete search with no eligible stories is NO_DATA with a different,
  explicit completion reason. No invented neutral scores.
- This is an operational receipt, not proof that the agent independently
  verified every source or of predictive performance. Check the actual
  automation result and the source evidence before declaring success.
- The code does not publish or modify the reader's schedule; its prompt must
  include the receipt instructions before the first real run. No fabricated
  receipts are written by tests.
