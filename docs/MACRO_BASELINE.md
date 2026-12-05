# Macro versus historical-return baseline

**No forecasting edge demonstrated.** The existing Macro Engine did not reliably
improve on the expanding historical-mean baseline. Both ranking-correlation
intervals include zero; the paired improvement interval also includes zero.
Record status: `no_edge`. No engine promotion or production change is proposed.

| Metric, equal weight per disjoint period | Macro | Historical mean |
| --- | ---: | ---: |
| Mean Spearman ranking correlation | 0.041972 | 0.039041 |
| Approximate 95% interval | -0.025260 to 0.111303 | -0.027959 to 0.106807 |
| Mean AUC, beating SPY (descriptive) | 0.521136 | 0.523961 |

Paired Macro-minus-baseline ranking improvement: **+0.002931**, approximate 95%
interval **-0.017565 to +0.023166**. The small positive average does not establish
an improvement. Macro's descriptive AUC is lower by 0.002826. These are different
ranking measures; neither result justifies claiming a forecasting edge.

**Coverage:** 49 disjoint 20-session periods, 3,792 paired stock-periods out of
3,822 possible (99.22%), with 77–78 stocks in each period. All 78 requested
stocks eventually participate. The 30 exclusions are NBIS before it has 120
mature training windows; none are failed model fits or missing test outcomes
among otherwise eligible stocks. NBIS first participates at cutoff 2025-05-27.
First forecast close: 2023-01-03; first entry: 2023-01-04; final forecast close:
2026-10-30; final outcome: 2026-11-30. No holdout observation or outcome was used.

Input prices span 2016-01-04 to 2026-12-04. Seventy-seven stocks and SPY have
all 2,747 sessions. NBIS starts 2024-10-22 with 532 sessions and 2,215 earlier
sessions absent. No interior missing or zero-volume sessions in this batch.
VIX: 5,550 observations from 2005-01-03 to 2026-12-04, no missing SPY sessions;
each individual fit receives only the prefix through its forecast cutoff.

| Cutoff year | Periods | Macro correlation | Baseline correlation | Paired improvement |
| --- | ---: | ---: | ---: | ---: |
| 2023 | 13 | 0.042247 | 0.042089 | +0.000158 |
| 2024 | 13 | 0.047497 | 0.068413 | -0.020916 |
| 2025 | 12 | 0.068248 | 0.064552 | +0.003696 |
| 2026 | 11 | 0.006453 | -0.027104 | +0.033557 |

Variation by year is descriptive, not a basis for selecting a preferred period.
The registered comparison was run once; no performance-driven rerun or tuning.
Elapsed real-data run: 562.38 seconds. Service cost: **£0**.

The [machine-readable result](macro_baseline_20261205_results.json),
[period boundaries and metrics](macro_baseline_20261205_periods.csv),
[price coverage](macro_baseline_20261205_coverage.csv),
[all exclusions](macro_baseline_20261205_exclusions.csv) and
[independent output audit](macro_baseline_20261205_audit.json) retain the evidence.
The audit recomputed every saved next-open outcome directly from source bars and
checked all correlations/AUCs with SciPy/sklearn. Full local suite: **101 passed**.

Experiment `20261205-macro-vs-history-78`. See the committed
[pre-test protocol](MACRO_BASELINE_PROTOCOL.md). The local registration commit is
`10597ec`; harness and Cboe source note were locally committed as `52ab91a` before
the first real-data run. No model or baseline settings were chosen from results.
The local Git client lacked a write login, so the connected GitHub integration
publishes the identical final tree after testing. Those earlier local commits
are retained in `local-research.bundle` in the durable receipt, rather than
being presented as GitHub registrations made before the run.

The comparison calls unchanged MacroEngine v0.1.1 from main
`1cbbab2f969d6c3a8c8250cab973cc8917d68386`. Its VIX-conditioned estimates are
ranked against an expanding historical arithmetic mean of the same fully matured
20-session excess-return training labels. Its factor-driver descriptions do not
affect ranks, so the harness supplies empty dated series for non-VIX factors.
This evaluates the ranking computation, not the live factor data-fetching path.

Both methods see only inputs through each forecast close. Training outcomes end
at or before that close. The simulated decision is the next SPY session, before
the US open. Evaluation measures stock open(t+1) to close(t+20), minus SPY's
return between the same endpoints. The engine's existing close-to-close training
target is preserved; that training/evaluation mismatch is not silently repaired.
The first cutoff is the first SPY session of 2023; cutoffs advance exactly twenty
actual SPY sessions. All evaluation paths are disjoint and mature before the
7 December 2026 holdout. This is an expanding walk-forward comparison, with no
hyperparameter search and no additional embargo beyond mature outcome boundaries.

Spearman correlation measures whether higher scores accompany higher realized
returns (+1 perfect, 0 no association, -1 reversed). It is not a percentage of
correct forecasts. AUC measures ranking of stocks that beat SPY versus those
that do not (0.5 chance). Each period receives equal weight. Uncertainty uses
10,000 paired circular moving-block bootstrap samples, length three periods,
seed 20261205. Entire cross-sections move together; stock rows are not treated as
independent evidence. Intervals are approximate and not multiplicity-adjusted.

## Reproduction

Use the existing Python 3.11 environment and unchanged requirements. On the
documented Windows environment preload LightGBM before other native libraries.
The research module does this itself. It performs no network calls.

```powershell
$py = 'C:/Users/Armin/lab-v3/.worktrees/stooq-saved-quant/.venv/Scripts/python.exe'
& $py -m lab.research.macro_baseline `
  --archive 'C:/Users/Armin/Downloads/d_us_txt.zip' `
  --manifest 'C:/Users/Armin/lab-v3/outputs/model_registry/stooq-20261205-cc70b8536b82/manifest.json' `
  --vix outputs/macro_baseline/20261205/vix-cboe.csv `
  --out outputs/macro_baseline/20261205/reproduction
& $py -c "import lightgbm; import pytest; raise SystemExit(pytest.main(['-q']))"
```

Run from the research worktree. Output directories must be new and under its
ignored `outputs/`. Keep the input ZIP, prior manifest and VIX snapshot: the Git
checkout alone does not contain licensed raw data. Results are descriptive
historical evidence, not reliable probabilities, live forecasts or a costed
portfolio backtest. No production engine, Sheet, schedule or holdout changes.

## Limits on interpretation

- The 78 stocks were chosen as a cross-sector convenience sample, not historical
  index membership. Earlier probes found no LEH, ENRNQ, SIVBQ, FRCB, ATVI or TWTR
  in this archive. Their absence leaves survivor and selection bias unresolved.
- Stooq prices are an adjusted retrospective snapshot. Split consistency was
  previously spot-checked, but dividends, revisions and adjustment vintages were
  not independently verified. No extra adjustment is applied. AMD has one and
  TGTX two close moves above 50%; those observations were retained as registered.
- The VIX file is a current historical snapshot, not a release-vintage database.
  Dated observations through the cutoff are used, with a five-calendar-day
  staleness check. Exact historical release availability is not established.
- Mature training labels overlap. Evaluation paths do not overlap, but adjacent
  periods can remain dependent, as can stocks within a period. The three-period
  bootstrap allows some serial dependence; it cannot guarantee calibrated
  uncertainty under every market process. Few years and few stress episodes
  limit evidence, and prior experiments mean these are exploratory intervals.
- This tests the existing implementation, including its close-to-close training
  target, 120-window minimum, stress-weight fallback and rank-point rounding.
  It does not test a corrected or optimized Macro model. Existing mood_model
  suppresses optimizer diagnostics and does not expose convergence status;
  successful return alone cannot certify each fit's convergence.
- AUC is descriptive: raw Macro points and historical-return means are not
  probabilities, so Brier scores and probability calibration are not claimed.
  There is no cost, liquidity, turnover or executable portfolio evaluation.

Public VIX source: [Cboe daily VIX history](https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv).
[FRED VIXCLS](https://fred.stlouisfed.org/series/VIXCLS) identifies Cboe as the
original source and the series as daily closing observations. Raw source files
remain local; tracked files contain only derived summaries and coverage metadata.

The durable local receipt, including the VIX snapshot, predictions, environment,
audit script and logs, is retained at
`C:\Users\Armin\lab-v3\outputs\macro_baseline\20261205`.
The research worktree retains the original copy. The final PR commit uses
`[skip ci]` to avoid hosted compute under the £0 instruction; no workflow file
or schedule was edited. Local tests were completed instead. Required hosted
checks may show as pending; this PR is for review and is not merged.
