# Registered Macro Engine comparison — 5 December 2026

Experiment `20261205-macro-vs-history-78`, one comparison, no tuning. Registered
before performance computation against main `1cbbab2f969d6c3a8c8250cab973cc8917d68386`.
Ponytail skill used for the smallest complete research implementation.

- Reuse the exact 78-stock convenience universe and archive SHA-256 in the prior
  Stooq manifest (PR #5). Prices: 2016-01-04 through 2026-12-04. SPY is benchmark,
  never a ranked stock. No new stock selection or paid data/services.
- Retrieve public daily closing VIX history from FRED (VIXCLS, original source
  Cboe), from 2005 onward. Retain the local snapshot and hash; use observations
  dated no later than each forecast cutoff. No vintage/release-time guarantee.
- Use actual SPY sessions: start at the first session in 2023 and advance exactly
  20 sessions per forecast. Keep only windows with 20 complete future sessions,
  ending strictly before the locked holdout begins (2026-12-07). Input cutoff is
  the forecast close; simulated decision is the following session, before its open.
  Both models receive exactly the same truncated input history at every cutoff.
- Call unchanged `MacroEngine.score` v0.1.1. Fit VIX regimes afresh using only
  observations through that cutoff; do not estimate regimes on the full test era.
  Supply empty series for non-VIX factors: these explain scores only and have no
  role in rankings. No fabricated factor data and no network access during scoring.
- Baseline: expanding arithmetic mean of historical 20-session close-to-close
  excess returns versus SPY, using exactly the Macro Engine's mature training-date
  and VIX-availability mask, minimum 120 windows. No recent-return momentum variant.
  Training outcomes may end at the cutoff; test starts at the next open, so the
  training/test outcome paths never overlap. No extra embargo is added: this is
  the existing engine's expanding fit, not hyperparameter selection.
- Both learn only fully matured outcomes. The engine's close-to-close training
  target stays unchanged. Judge both on stock open(t+1) to close(t+20), minus SPY
  over the identical interval. Require positive finite OHLCV, nonzero volume and
  all sessions present throughout each stock's outcome path; no filled test prices.
  Evaluate on the intersection of both models' eligible stocks and valid outcomes.
  Record all exclusions and dates; never silently drop a failed fit.
- Primary ranking accuracy: equally weighted mean of per-period cross-sectional
  Spearman correlations. Primary improvement: mean paired Macro-minus-baseline
  correlation. Secondary: per-period AUC for beating SPY (chance 0.5), descriptive.
- Uncertainty: 10,000 paired circular moving-block bootstrap samples of periods,
  block length three periods (60 sessions), fixed seed 20261205; report percentile
  95% intervals for both means and paired difference. Resample whole cross-sections,
  not individual stocks. Periods are disjoint but may remain serially dependent.
- Claim an edge only if both Macro's correlation and paired improvement have 95%
  lower bounds above zero. Otherwise record no demonstrated edge (or clearly
  negative/failed/blocked as warranted). No parameter changes or second variant
  after inspecting results. Retain failed attempts and record a terminal result.
- Limitations: survivor/convenience selection, revised adjusted snapshot prices,
  no verified historical dividend or corporate-action vintages, current VIX history
  rather than release vintages, overlapping training labels, limited test periods,
  cross-stock and serial dependence, prior research multiplicity, no transaction
  costs or executable portfolio claim. Scores are rankings, not probabilities.
- Cost limit £0. Local computation only. No production engine, live Sheet, schedule,
  rule, book or holdout changes. Research code and derived summaries via separate
  PR only; do not merge. Keep licensed raw data outside tracked Git files.

Pre-test source note: FRED's CSV download failed (connection closed). Retrieved
the same daily closing VIX history directly from its original publisher instead:
https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv . No model,
date, metric or selection change. This note precedes performance computation.
