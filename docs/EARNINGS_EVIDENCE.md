# Earnings surprise: evidence before use

Review: 2026-12-05. Status: **paused** in fundamental v0.4.0, for both forward
scores and historical replay. The five accounts-based signals continue; their
available weights are renormalised as before. The published-library earnings
weight is retained for reference, not used by the engine.

A feed's reported date and surprise percentage do not prove that the estimate
was available before the announcement, or that estimate and actual EPS have
the same definition. Retrospective API values cannot be assumed point-in-time.
No licensed historical estimate archive has been independently verified here.

## One independently checked example (not a training dataset)

NVIDIA, FY2025 Q2 (quarter ended 2024-07-28, USD per share):
- [Zacks Equity Research, 2024-08-09](https://www.zacks.com/stock/news/2320313/nvidia-nvda-stock-drops-despite-market-gains-important-facts-to-note):
  the indexed preview quotes an estimate of $0.64. Its year-over-year
  comparison implies $0.27 prior-year EPS, consistent with adjusted EPS.
- [Zacks Equity Research, 2024-08-23](https://www.zacks.com/stock/news/2326196/nvidia-nvda-q2-earnings-preview-what-you-should-know-beyond-the-headline-estimates):
  a later indexed preview quotes $0.63. The Zacks site blocks direct reading
  here; these are indexed source excerpts, not an independently downloaded
  complete consensus history.
- [FXStreet, 2024-08-28 13:45:57 UTC](https://www.fxstreet.com/news/nvidia-q2-earnings-preview-all-eyes-on-nvda-after-close-202408281345):
  explicitly forecast $0.64 adjusted EPS before the release. This is a
  contemporaneous public report, not a vendor-level history.
- [NVIDIA's original announcement, 2024-08-28](https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-second-quarter-fiscal-2025/):
  $0.68 non-GAAP diluted EPS; $0.67 GAAP diluted EPS; 10-for-1 split reflected.
  [Issuer release timestamp via GlobeNewswire](https://www.globenewswire.com/en/news-release/2024/08/28/2937384/0/en/nvidia-announces-financial-results-for-second-quarter-fiscal-2025.html):
  16:20 ET (20:20 UTC), after the FXStreet preview.
- [Zacks' post-release comparison](https://www.zacks.com/stock/news/2328558/nvidia-nvda-surpasses-q2-earnings-and-revenue-estimates)
  also reports $0.68 vs $0.64; the after-release report alone would not prove
  estimate timing.

The simple beat relative to the publicly reported $0.64 estimate is
(0.68 - 0.64) / 0.64 = 6.25%. It is not evidence of a price-forecasting edge,
not proof that this was the final FactSet consensus, and not evidence for
all earnings events. The $0.63 and $0.64 snapshots illustrate why the
estimate date and provider matter. No sample was loaded into engine scoring.

## Re-enable only after review

1. Select a licensed or publicly permitted historical estimate source. Keep
   its original observations and publication timestamps (or documented
   strictly earlier dates), not a retrospectively revised surprise field.
2. For each event record stable security ID/ticker, fiscal period end,
   estimate provider and source, estimate timestamp and value, release
   timestamp and source, actual EPS as originally reported, currency, adjusted
   vs GAAP/basic vs diluted basis, and split basis. Reject missing or
   incomparable values, zero estimates and estimates at/after the release.
3. Prespecify the estimate snapshot rule; avoid choosing a different
   snapshot based on the outcome. Verify sample records independently and
   record evidence of coverage and missingness, including non-beats.
4. Freeze the data/code version, register a research comparison, and test
   on eligible pre-lock data only (next executable open; no holdout tuning).
   Obtain approval before changing the live scoring input. Do not insert
   isolated hand-picked events into live ranks.

## Transition

Old scores/cards and outcomes remain historical records. The learning step
and weekly report exclude earlier-version fundamental scores and corresponding
house scores when judging the current input policy. New ENGINE_TRACK rows
are for the accounts-only policy; prior snapshots and original forecasts
remain historical records. New learning
records have explicit `|earnings-paused-v2` IDs (v0.4 expands the accounts
coverage and changes the cross-sectional ranks; v1 learning records remain historical), and legacy votes and
calibration are not loaded by the live runner. The default weights apply
until new policy-compatible weights exist; no old house calibration can
produce a probability. A fresh research replay is required to judge the
accounts-only strategy; do not overwrite original live history. Other
engines' historical scores are unaffected by this specific earnings gate.

Existing brief/review instructions also need to treat only learning IDs
ending in `|earnings-paused-v2` as current. If no compatible calibration
exists, report that fresh calibration is needed; do not cite the legacy
Brier score. Compare votes only within the current policy. Existing agent
instructions and schedules are not changed by this patch.
