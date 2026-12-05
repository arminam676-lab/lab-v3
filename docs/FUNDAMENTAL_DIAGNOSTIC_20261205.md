# Fundamental Engine v0.4: seven-issuer diagnostic (5 Dec 2026)

**Result: no forecasting edge demonstrated. Production unchanged.**

A single retrospective comparison was registered before calculating results. It
uses the seven newly covered issuers, their dated annual reports, frozen
fundamental weights (2006–2025 evidence window), and historical daily public
market prices through 4 Dec 2026. The baseline ranks the same seven stocks by
their preceding 20-session USD price return.

## Results

| Method | Mean rank correlation with forward 20-session excess return |
|---|---:|
| Fundamental points (v0.4, seven-name rank universe) | -0.1286 |
| Trailing 20-session return baseline | -0.4000 |
| Paired difference | +0.2714 |

Five non-overlapping periods; 35 matched issuer-period observations; zero
skipped complete periods. Fundamentals out-ranked the return baseline on four of
five periods, but ranked realised returns negatively on four of five. Both
average correlations are below zero. A weaker negative correlation is not an
edge. No probability, Brier score or statistical significance is claimed.

## Boundaries

- First decision: 30 Jun 2026, the first session after all seven annual report
  pairs were published. Subsequent decisions every 20 SPY sessions; last
  complete window ended 18 Nov. No holdout outcomes or tuning.
- Decisions before both markets open; exact same-date open and endpoint close
  for the seven names and SPY; no stale fallback. UK price returns use prior
  daily FX close at entry and daily FX close at exit, approximate rather than
  executable intraday FX. No dividends, trading costs or verified total-return
  adjustment. This analysis is not a production book simulation.
- The seven names are selected from current holdings with hindsight, use a
  smaller rank universe than production, and the annual signals barely change
  over the sample. The factor library weights were calculated retrospectively
  from a later library release, so this is not a proof of historical
  implementability. Five periods are fewer than the lab's six-period minimum
  for even a preliminary report verdict.
- No change to weights, scores, calibration, scheduled runs or live data. The
  research script is offline and the raw inputs are not committed.

Reproduce with `python -m lab.research.fundamental_diagnostic --input-dir PATH`
using the original unformatted historical market-price grids as described in
the module. The identical-input rerun matched the original result exactly.
Three targeted unit checks cover complete matched periods, cutoff isolation,
and FX/missing-price handling. Wider evaluation requires a broader
point-in-time annual-accounts universe with survivorship controls; forward
judging is already covered by the locked holdout and weekly report.
