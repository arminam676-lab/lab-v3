# Lab v3 technician log

## 2026-12-05 — local Stooq saved-model research

- Owner authorization: local Python only, £0; one Alpha158/LightGBM setup; preserve main;
  no live Sheet, rules, books, deployment, merge or scheduling changes.
- Verified origin `https://github.com/arminam676-lab/lab-v3.git`, initially clean main.
  Fetched latest main, commit `b87a7a97fe879682124299643e7339e6cee745fa`, then created
  branch `codex/stooq-saved-quant` in `C:\Users\Armin\lab-v3\.worktrees\stooq-saved-quant`.
- Python 3.11.9 downloaded from python.org; Authenticode signature valid, Python Software Foundation.
  Installed beneath `C:\Users\Armin\lab-v3\.python311`; virtual environment in the worktree.
  Installed the unchanged `requirements.txt`; `pip check` reports no broken requirements.
  Full resolved package list retained in ignored `outputs/setup/environment.txt`.
- Early test attempt while package installation was incomplete is not treated as the baseline.
  After installation the standard baseline hit a LightGBM native access violation, including outside
  the sandbox and with thread limits. Synthetic diagnostics isolated an import-order dependency.
  The unchanged full suite passed with LightGBM preloaded: **77 passed, one deprecation warning,
  149.91 seconds**. Exact command in `STOOQ_QUANT.md`; raw log at
  `outputs/setup/baseline-tests-preload.txt`. Research entry points use that working import order.
- Stooq's public download notice permits personal use and prohibits commercial use; inspected in
  Chrome. A privacy-consent coordinate action was rejected by automatic review and was not retried.
  Browser automation then stopped because the current URL could not be verified reliably.
  Owner downloaded files manually. No paid provider or cloud training was used.
- First file: `C:\Users\Armin\Downloads\d_world_txt.zip`, 194,092,128 bytes, 2,621 members;
  no US SPY/MSFT/AAPL/NVDA members. Rejected without training.
- Correct file: `C:\Users\Armin\Downloads\d_us_txt.zip`, 631,208,733 bytes, 13,477 members.
  SHA-256 `5edb66e4fa5b3049af377f447515dd9823623b14300fc0e55880abf41312326c`.
- Initial US ingestion revealed the actual `<VOL>` header and an unrelated duplicate IQEI symbol.
  Parser updated to map VOL and restrict ambiguity checks to requested symbols. No performance
  had been measured; model setup unchanged. Failed sample attempt retained in outputs.
- Successful sample: SPY/MSFT/AAPL/NVDA, each 2,747 rows, 2016-01-04 through 2026-12-04,
  zero missing SPY sessions, zero zero-volume sessions and no absolute close move above 50%.
  SPY dates exactly match the NYSE calendar. Sample receipt:
  `outputs/stooq_quant/20261205-sample-2/sample-check.json`.
- Adjustment check: NVDA's 2024-06-07/10 window lacks the mechanical 90% drop of its ten-for-one
  split, consistent with split adjustment.
  No extra adjustment is applied. Dividend methodology, historical revisions and adjustment-factor
  vintages remain unverified; this is not a point-in-time corporate-action database.
- Delisted/absorbed probes LEH, ENRNQ, SIVBQ, FRCB, ATVI and TWTR are all absent.
  A wider present-day universe does not remove survivor bias. These probes are not a complete
  audit of disappeared companies and the historical membership list is unavailable.
- Five new research safety tests initially passed (6.25 seconds): archive rejection/ambiguity,
  next-open outcomes, mature-label boundaries, purge/embargo and non-overlap, native save/reload
  in a fresh process, feature-order rejection and hash tampering.
- Real run completed using the declared fixed setup: 78 stocks plus SPY, almost 11 years,
  205,889 final matured training stock-days. All prices and every outcome end before 2026-12-07.
  Last training feature date 2026-11-05; last matured outcome date 2026-12-04.
- Unseen walk-forward pooled AUC 0.498224, versus mean pooled placebo AUC 0.497254.
  Mean yearly AUC 0.503204 versus mean yearly placebo 0.502331; no placebo alert.
  Brier 0.251688 versus constant 50% 0.250000 and training base rate 0.250594.
  Conclusion: around chance; no demonstrated forecasting edge.
- 49 disjoint 20-session outcome windows: AUC 0.498759, mean placebo 0.499839,
  3,718 stock-date rows. Daily unseen sample has 73,222 rows; overlapping daily rows and
  correlated stocks are not independent evidence. More detail in `STOOQ_QUANT.md` and
  the machine-readable derived result receipt; all per-fold boundary dates are recorded.
- NBIS has only 532 sessions from 2024-10-22; 2,215 earlier sessions absent. Other selected
  stocks and SPY cover all 2,747 sessions; no interior missing or zero-volume bars.
  AMD has one >50% close move, TGTX two; retained, explicitly flagged and not independently verified.
- Native model saved and reloaded in a separate Python process, matching the original prediction
  to absolute tolerance 1e-12. Demonstration: MSFT, asof 2026-12-05, cutoff 2026-12-04,
  raw 0.5073722090399033, score 50.7372/100; uncalibrated research output, Saturday date.
- Model SHA-256 `cc70b8536b82afcf6400b11c2b85d5eab3e89b73bc190cbebbdf517d33ec670d`.
  Preserved model/manifest/environment/sample/request/score bundle in the main workspace's
  ignored `outputs/model_registry/stooq-20261205-cc70b8536b82/`, so it survives independently
  of the research worktree. Copy hash verified; a second fresh process returned the same score.
  Full run stays at worktree `outputs/stooq_quant/20261205-run-1/`.
- End-to-end real run: 189.49 seconds (3m 9s), excluding installation/baseline tests and manual
  download waiting. Cost £0. No model search or performance-driven rerun was performed.
- Main checkout remains clean; raw archives and model artifacts remain outside tracked Git files.
  Daily engine, Sheet, rules, books and schedules unchanged. No merge or model promotion authorized.
- Final complete suite, same LightGBM-first bootstrap: **83 passed, one deprecation warning,
  153.59 seconds**. Raw result: `outputs/setup/final-tests.txt`. `git diff --check` passed.
