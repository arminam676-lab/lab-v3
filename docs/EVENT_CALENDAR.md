# Upcoming events — priority 15

A small, manual, source-linked calendar in [config/event_calendar.json](../config/event_calendar.json).
The first snapshot was checked on 5 December 2026. It contains dates from
official issuer publications and Fed, Bank of England and ECB calendars.
It is deliberately **partial**: absence of an entry does not mean absence
of an earnings or dividend event.

## How to use it

- Read the next 14 calendar days, including today:
  `python -m lab.event_calendar --date YYYY-MM-DD`.
- The existing daily health receipt adds the same snapshot to its
  `RUN_LOG_V3.detail.event_calendar` JSON after inspecting the published
  batch. No extra Sheet tab, network request or scheduled task is needed.
  It does not change OK/PARTIAL/FAILED. A closed-market or failed-pipeline
  receipt may not include the object; use the manual command instead.
- The repository daily brief instructions describe an optional short
  calendar section. This is **not** a change to the live Claude task;
  its copied instructions need to be synced if Armin wants it in Notion.
- Only display this information **after Armin's blind morning calls**.
  The committee, engines, scoring, training, calibration, orders and
  locked holdout stay unchanged. Do not use the dates as trade triggers.

## Maintenance (manual, as needed; no new agent)

During an existing review, check issuer IR announcements/financial
calendars, the security's exchange (especially ADRs), and central-bank
calendars. Update the JSON via a reviewed commit; keep the actual check
date and a direct official link for each entry. Remove cancelled entries,
correct changed dates and retain history in Git. Do not confuse record
or payment dates with ex-dividend dates. Do not guess earnings dates.
Only the approved holdings and the three banks are relevant.

- `ANNOUNCED`: publicly announced by the issuer or official calendar;
  a date may still change.
- `TENTATIVE`: officially published but explicitly provisional (e.g.
  future Fed meetings).
- `CURRENT`: snapshot checked no more than seven calendar days ago;
  coverage is still partial. `STALE`: older, recheck before relying on it.
- `UNAVAILABLE`: missing, invalid or newer than the requested date.
  Do not turn a missing event into "nothing coming."

No automatic refresh or independent calendar scout is required at this
testing stage. The calendar is not point-in-time training data and is
not an input to any engine. Actual splits/dividends remain the separate
corporate-actions process.
