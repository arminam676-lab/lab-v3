# Local Stooq quant research

This is an offline research runner. It does not import Sheet writers, change rules or books,
modify workflows, or enable daily model use. A later approval must pin the saved model's
SHA-256; it must not retrain a replacement and call it the same model.

## Working laptop setup

Python 3.11.9, a local virtual environment, and the unchanged `requirements.txt`.
The Windows LightGBM 4.7.0 runtime on this laptop faults when NumPy/pandas load first.
The same synthetic test works when LightGBM loads first. Both research entry points
load LightGBM before those libraries. No dependency was downgraded and no security setting changed.

From the research worktree, run the full test suite with:

```powershell
.venv/Scripts/python.exe -c "import lightgbm; import pytest; raise SystemExit(pytest.main(['-q']))"
```

The full baseline of 77 unchanged tests passed with one deprecation warning in
**149.91 seconds** with this bootstrap. The ordinary import order failed in the
native LightGBM library; it was also checked outside the sandbox. The bootstrap is part of
the documented local setup, not a claim that the ordinary Windows command passed.

After the research changes, the complete suite passed **83 tests**, one deprecation warning,
in **153.59 seconds** using the same bootstrap.

## Data and permitted use

[Stooq's historical download page](https://stooq.com/db/h/) states:
“This data is intended solely for personal use. Any commercial use is prohibited.”
The owner requested private personal research. No prices or models are redistributed in Git.
The page was inspected in the laptop's Chrome browser on 5 December 2026.

Download the **U.S. row → Daily → ASCII** archive, displayed as **602 MB** on that date:
[direct download page](https://stooq.com/db/d/?b=d_us_txt).
Save `d_us_txt.zip` in `C:\Users\Armin\Downloads`.
`d_world_txt.zip` is a separate archive and does not contain the required US stocks or SPY.
If Stooq requests a verification step, the owner completes it in the browser.

The code reads selected CSV members directly from the ZIP. It does not extract archive paths.
It checks sorted unique dates, daily frequency, finite positive OHLC, nonnegative volume,
OHLC consistency, sample length, SPY freshness and the NYSE session calendar.
The actual Stooq field `<VOL>` is mapped to `volume`. Ambiguous requested symbols are rejected;
duplicate symbols unrelated to the requested universe do not block the sample.

The four-file sample is SPY, MSFT, AAPL and NVDA. Only after it passes does the runner
load the fixed cross-sector convenience universe listed in `stooq_quant.py`.
There is no historical-index-membership claim. Missing files and dates are recorded,
zero-volume sessions are excluded from features and labels, and no prices are filled.

Prices are consumed as supplied. NVDA's 7/10 June 2024 split window has no mechanical
90% price drop in this snapshot, consistent with adjustment across its
[ten-for-one split](https://www.sec.gov/Archives/edgar/data/1045810/000104581024000144/nvda-20240607.htm).
This check does not establish a complete dividend or corporate-action methodology.
No separate adjustment-factor series or point-in-time data vintages are supplied;
revisions, reorganisation histories and dividend treatment remain limitations. The existing
engine's HLC3 proxy is used for VWAP, and factor=1 is a storage placeholder, not a claim
that the source is unadjusted. SPY is an ETF benchmark.

## Frozen experiment

- Price window: 1 January 2016 through 4 December 2026, inclusive; actual sessions begin 4 January.
- Qlib Alpha158, no fitted preprocessing; require 60 consecutive traded sessions for feature warmup.
- One fixed setup: existing `LGB_PARAMS`, 100 trees, deterministic seed 7, two CPU threads,
  column-wise calculation. No hyperparameter search or changes in response to performance.
- Target: use features at close t; enter at open t+1; exit at close t+20, counting the entry
  session as day one. Predict whether that stock return beats SPY over the same interval.
  Discard the existing engine's close-to-close label. Require the complete outcome path.
- Expanding yearly walk-forward tests for 2023, 2024, 2025 and 2026. Exclude 20 actual SPY
  sessions plus a further 5 sessions before each year's first test feature date.
- Test labels must mature by 4 December 2026. No features, outcomes or tuning enter the
  locked holdout beginning 7 December 2026.
- Three repository-style shuffled-label placebos: rotate entire stock answer histories by
  1, 2 and 3 instruments; train and evaluate on the same temporal boundaries. Real and
  placebo evaluations share the same available test rows. A mean placebo AUC above the
  repository's 0.58 threshold is flagged; a pass is not proof of predictive skill.
- Report AUC (0.50 means chance), Brier (0.25 for a constant 50% output), the training-base-rate
  Brier baseline, coverage, and yearly and pooled placebo results.
- Count independent 20-session outcome windows by selecting forecast dates at least 20
  SPY sessions apart. Also report the repository's approximate weekday-based block counts,
  clearly labelled. Stocks remain correlated; the count does not establish statistical independence.
- Save a final fit on every label matured by the cutoff after recording the walk-forward
  results. That final fit is distinct from the earlier yearly fits used to measure unseen performance.

Run locally, using a new output directory for each attempt:

```powershell
.venv/Scripts/python.exe -m lab.research.stooq_quant --archive C:/Users/Armin/Downloads/d_us_txt.zip --out outputs/stooq_quant/sample --sample-only
.venv/Scripts/python.exe -m lab.research.stooq_quant --archive C:/Users/Armin/Downloads/d_us_txt.zip --out outputs/stooq_quant/run-1
```

The training command repeats the sample gate before loading the broader batch. Output directories
must be beneath Git-ignored `outputs/` and must not already exist. Partial and failed attempts are
preserved. Run outputs include the native LightGBM model, manifest, environment, unseen predictions,
an ordered MSFT feature row, and the score returned by a separate Python process.

## Reuse the exact model

```powershell
.venv/Scripts/python.exe -m lab.research.score_saved_quant --artifact outputs/stooq_quant/run-1 --request outputs/stooq_quant/run-1/score-request.json --expected-sha256 THE_RECORDED_MODEL_HASH
```

The scorer verifies the expected hash against the model and manifest and checks the feature order.
It does not call training. The demonstration score is dated 5 December 2026 using 4 December prices;
it is a research output for a Saturday, not an executable Saturday trade or a calibrated probability.
The current scorer deliberately guards this research demonstration to dates before the holdout.
Future daily integration requires a separate reviewed change to accept future inference dates,
generate the identical feature schema, check input freshness, and load this exact hash-pinned file.
Training and the holdout policy must remain separate. Neither a PR nor a historical score enables it.

See `TECHNICIAN_LOG.md` for attempts, final evidence and local artifact paths.

## Result, 5 December 2026

78 stocks plus SPY over almost 11 years of prices (2016-01-04 to 2026-12-04).
All requested stocks loaded. 77 stocks and SPY have the full 2,747 sessions; NBIS starts
2024-10-22 (532 sessions, 2,215 earlier sessions absent). No interior missing sessions
or zero-volume bars were found in the requested batch. Three close moves above 50% were
flagged and retained unchanged: AMD 2016-04-22 (+52.29%), TGTX 2017-03-06 (+88.89%)
and 2022-11-10 (+63.37%). These flags were not independently event-verified.
Coverage metadata is in `stooq_quant_20261205_coverage.csv`; it contains no raw price series.

| Test year | Model AUC | Mean of 3 placebo AUCs |
| --- | ---: | ---: |
| 2023 | 0.5156 | 0.5051 |
| 2024 | 0.4888 | 0.5038 |
| 2025 | 0.5100 | 0.4949 |
| 2026 through matured outcomes | 0.4984 | 0.5055 |
| Pooled unseen rows | 0.4982 | 0.4973 |

There were 73,222 unseen stock-date rows. They are not independent observations.
Selecting disjoint 20-session outcome windows gives **49 periods**, with 3,718 stock-date
rows: model AUC **0.4988**, placebo mean **0.4998**. Those periods begin with forecasts
on 2023-01-03 and end with forecasts on 2026-10-30; the final selected outcome ends
2026-11-30. All daily test outcomes, including the later overlapping ones, end by 2026-12-04.
The repository's mean-fold placebo diagnostic is 0.5023, below its 0.58 alert threshold.

**Around chance: no predictive edge demonstrated.** The pooled Brier score is **0.25169**,
worse than constant 50% (**0.25000**) and the training-base-rate baseline (**0.25059**).
The wider universe still has survivor bias and the dataset is a retrospectively adjusted snapshot.
These findings do not justify calling its output a reliable probability or promoting it.

The final saved fit uses 205,889 matured training stock-days, last feature date 2026-11-05,
last outcome date 2026-12-04. The walk-forward models above were fitted separately before
their respective test windows. Training, evaluation, placebo fits, save and fresh-process reload
took **189.49 seconds (3 minutes 9 seconds)**, excluding setup and tests; service cost **£0**.

Fresh-process saved-model demonstration: **MSFT, as of 2026-12-05, input cutoff 2026-12-04,
score 50.7372/100** (raw output 0.5073722090399033). It is uncalibrated and the date is a Saturday.

Model SHA-256:
`cc70b8536b82afcf6400b11c2b85d5eab3e89b73bc190cbebbdf517d33ec670d`

The durable, Git-ignored bundle is at
`C:\Users\Armin\lab-v3\outputs\model_registry\stooq-20261205-cc70b8536b82`.
Its copied model was hash-checked and scored again in another fresh Python process with
the identical result. Keep the bundle and input ZIP; a Git checkout alone cannot recover the weights.
The full local run, including unseen predictions, remains in the research worktree at
`outputs/stooq_quant/20261205-run-1`.
