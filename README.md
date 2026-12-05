# Lab v3: engines

Paper trading research only. Nothing here places real orders.

## What it does

Every trading day, four engines look at each holding and answer one question:
**what is the chance this stock beats the S&P 500 over the next 20 trading days?**

| Engine | Looks at | Status |
|---|---|---|
| quant | price and volume patterns (Qlib + LightGBM) | v0.1 rough |
| fundamental | company accounts and earnings surprises (SEC EDGAR, Alpha Vantage) | v0.1 rough (points, not yet a probability) |
| macro | market mood (VIX regimes) and how each stock behaves in it; FRED | v0.1 rough (points) |
| news | news stories: ChatGPT fills a fixed form, a formula scores it | v0.1 rough (points) |

All four write to one table, ENGINE_SCORES (columns in `lab/schema.py`).

## After the engines (switched on, but idle until engines prove themselves)

1. **Calibration:** an engine's RAW points become a tested probability (status OK) only when
   `config/calibration/<engine>.json` exists. The back-test makes that file only for engines it
   grades READY, and a person reviews and commits it. The folder is empty today, so nothing changes.
2. **Combine:** `outputs/combined/<date>.csv` gives one blended view per holding (Black-Litterman),
   only from engines with a calibration file, plus an eToro cost check. Today every row says
   "no engine has a tested view yet". It never edits ENGINE_SCORES, and if it fails the engine
   scores are still written.

Details: `lab/learning/README.md`, `lab/toolkit/README.md`, `config/calibration/README.md`.

## Rules the code enforces

- A score exists only if the engine really computed it. Otherwise the score is empty, never a made-up 50.
- An engine may only use data up to the day before (no looking into the future).
- Every holding gets exactly one row per engine per day; re-running a day never duplicates rows.
- If one engine crashes, the others still run; if the table fails its checks, nothing is written.

## Run it

```
pip install -r requirements.txt
python -m pytest -q
python -m lab.run_daily --date 2026-12-04
```

Changes are logged in `CHANGELOG.md`.
