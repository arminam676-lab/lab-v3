# Lab v3 — targeted code review, 5 December 2026

Reviewed after PR #14 (monitoring) and PR #15 (human calls) merged.
Priority: trustworthy training/testing before the live lock starts on 7 December.

## Findings fixed here

- **Version drift:** previously, the earnings gate checked Fundamental only.
  Superseded Quant, Macro and News rows could count as evidence for today's
  engine. House cards needed only a matching Fundamental run, even when other
  engine cohorts were stale or missing. Require a complete cohort of the
  current configured holdings and exact engine version; reject mixed run IDs.
  House evidence additionally requires every expected engine cohort and full
  matching cards from the current combiner (three engines for backtests, four
  for live). Missing-data rows are still allowed; they do not become scores.
- **Late live test rows:** require timezone-aware creation timestamps on the
  correct London weekday, before 08:07, and prior-date data cutoffs for scored
  rows. The live publisher separately enforces exchange opening dates and
  actual publication time; a creation stamp alone is not proof of publication.
  Historical replays are not subjected to a live timestamp deadline.
- **Legacy learning:** IDs now include the cohort-policy revision and all engine
  and combiner versions. Old calibrations and votes cannot be consumed by the
  live runner. If there is no compatible evidence, equal starting votes and
  no calibrated house probability are the expected outcome.
- **Duplicate replay evidence:** for tuning, prefer the eligible original live
  cohort when a replay covers the same engine and decision date. Weekly
  reports continue to show the two sources independently.

## Scope and follow-up

- No changes to scoring formulas, engine features, outcomes, orders, schedules,
  human-call code, or the holdout. Original scores and prior reports stay in the
  Sheet; no backfill or live write was performed by this review.
- Complete cohorts use the configured holdings. If the holdings change, old
  cohorts with a different universe will be excluded. A future change should
  explicitly version the universe rather than silently mix incomparable ranks.
- Independent-period grouping is approximate, especially across live and
  replay sources; identical dates are deduplicated for learning here, not
  every possible overlap of return windows.
- The human-call workflow is judging only and does not feed training. Its
  `you` row includes all matured on-time calls whereas `engines_same_calls`
  includes only matched calls with a house direction. Do not compare those
  headline hit rates directly if call counts differ. The disagree row is
  paired. Verify copier timestamps and first live publications on 7 December;
  consider an explicit paired human row before interpreting relative skill.
- Existing Claude brief/review tasks may still request the newest calibration
  row regardless of policy. The repo guidance documents the required check;
  refresh those existing task instructions separately if needed. Until then,
  treat actual card probabilities as authoritative, not a stale Brier number.
- This is a targeted manual review, not a claim that every part of the lab has
  been independently audited. Tests exercise version, run, completeness,
  timestamps, daylight saving, replay overlap and the holdout boundary.
