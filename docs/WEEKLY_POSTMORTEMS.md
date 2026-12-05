# Weekly post-mortems (Priority 17)

The Saturday workflow already computes ENGINE_REPORT and HUMAN_REPORT.
It now also calculates a small read-only analysis of matured **live** misses,
then publishes a JSON receipt (step `postmortem`) in the existing RUN_LOG_V3.
No extra scheduled agent or tab. The repository's weekly review instructions
have been extended; the actual Claude task's saved instructions must be
synced separately if Armin wants these examples in Notion.

## What is judged

- Same current-version, original, timely live score/card cohorts as learning
  eligibility. Historical replays, old methods, duplicate outcome IDs and
  mixed/incomplete forecast cohorts do not count.
- Use the current OUTCOMES methodology only, at the full expected NYSE
  endpoint: date of the US decision plus 4/19 exchange sessions. Require the
  first appropriate entry session (US same day, LSE next London session).
  Shortened windows, fallback closes, missing, invalid, future-dated or
  ambiguous outcomes and assets without a verified US/LSE entry convention
  are excluded; not mistakes. This deliberately conservative selection is
  not identical to report-card coverage.
- Review outcomes recorded/revised in the last seven **complete UTC days**
  (Saturday to Friday for the weekly run). Daily learning often writes
  Friday's matured outcomes on Monday, so this uses recording time rather
  than losing them at the weekend. For rank comparisons, include the other
  valid matched outcomes for that same forecast date. A partial group with
  fewer than five matched names is not judged.
- Engines are rankers: count same-date top-versus-bottom-third reversals,
  not whether a stock price went UP or DOWN. Include all equal-score
  boundary ties, skip ambiguous groups, and keep the worst reversal per
  engine/house and horizon, with both original scores and outcomes.
- CIO directional views: only an original timely CIO row matched to its
  current published card, with a matured outcome. UP means beat SPY; DOWN
  means lag SPY. Exact zero excess is neither right nor wrong. HOLD is not
  a forecast. Keep the worst miss and counts; original thin coverage,
  disagreement >30 and HIGH risk flags are **observations, not causes**.
- 20 days is the actual forecast target, 5 days an early diagnostic.
  Human calls stay in HUMAN_REPORT; no raw personal calls or account
  amounts are added to RUN_LOG_V3.

Counts and examples can overlap or reappear after revised outcomes;
they are illustrative diagnostics, **not independent evidence** or proof
of a model edge. ENGINE_REPORT remains the source for verdicts.

## Run and review

The new step runs after the two existing weekly reports, even if one of
those steps failed (when Google authentication succeeded). It cannot
change the previous reports. An OK receipt with NO_ELIGIBLE_RESULTS
means no suitable result yet; missing/FAILED means the check did not
complete. An OK receipt with DIAGNOSTIC_ONLY includes counts and at most
one worst case per engine/house/horizon and CIO/horizon. Review case IDs
against ENGINE_SCORES, CARDS, DECISIONS and OUTCOMES.

Manual read-only inspection, without writing even a receipt:

```
python -m lab.postmortem --date YYYY-MM-DD --read-only
```

The holdout remains strictly for judgment, not tuning. Do not turn these
examples into persistent model/committee beliefs or change weights,
calibration, thresholds, prompts, risk rules, orders or training as a
result. Any later learning experiment needs Armin's explicit approval,
a separate registered protocol and fresh unseen data.
