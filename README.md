# Lab v3: engines

Paper trading research only. Nothing here places real orders.

## What it does

Every trading day, four engines look at each holding and answer one question:
**what is the chance this stock beats the S&P 500 over the next 20 trading days?**

| Engine | Looks at | Status |
|---|---|---|
| quant | price and volume patterns (Qlib + LightGBM) | v0.2 rough (honest purged checks + placebo) |
| fundamental | company accounts and earnings surprises (SEC EDGAR, Alpha Vantage) | v0.1 rough (points, not yet a probability) |
| macro | market mood (VIX regimes) and how each stock behaves in it; FRED | v0.1 rough (points) |
| news | news stories: ChatGPT fills a fixed form, a formula scores it | v0.1 rough (points) |

All four write to one table, ENGINE_SCORES (columns in `lab/schema.py`). The combiner (`lab/combiner.py`) then makes one card per stock in the CARDS tab.

## Rules the code enforces

- A score exists only if the engine really computed it. Otherwise the score is empty, never a made-up 50.
- An engine may only use data up to the day before (no looking into the future).
- Every holding gets exactly one row per engine per day; re-running a day never duplicates rows.
- If one engine crashes, the others still run; if the table fails its checks, nothing is written.
- Honest testing (`lab/validation.py`): results are measured from the next open a trade could get;
  model checks use purged, embargoed walk-forward windows; evidence is counted in independent
  20-day periods, not overlapping days; a placebo run on shuffled answers must score about 0.50;
  live results in the locked holdout (`config/holdout.json`) are for judging, never tuning.

## Run it

```
pip install -r requirements.txt
python -m pytest -q
python -m lab.run_daily --date 2026-12-04
```

Changes are logged in `CHANGELOG.md`.

Offline saved-model research on personal-use Stooq data is documented in
[`docs/STOOQ_QUANT.md`](docs/STOOQ_QUANT.md); run evidence is in
[`docs/TECHNICIAN_LOG.md`](docs/TECHNICIAN_LOG.md). It does not enable daily use.
