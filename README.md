# Lab v3: engines

Paper trading research only. Nothing here places real orders.

## What it does

Every trading day, four engines look at each holding and answer one question:
**what is the chance this stock beats the S&P 500 over the next 20 trading days?**

| Engine | Looks at | Status |
|---|---|---|
| quant | price and volume patterns (Qlib + LightGBM) | v0.2 rough (honest purged checks + placebo) |
| fundamental | company accounts (SEC EDGAR, reviewed public issuer reports, Bloomberg); earnings surprise paused | v0.4 rough (points, not yet a probability) |
| macro | market mood (VIX regimes) and how each stock behaves in it; FRED | v0.1 rough (points) |
| news | news stories: ChatGPT fills a fixed form, a formula scores it | v0.1 rough (points) |

All four write to one table, ENGINE_SCORES (columns in `lab/schema.py`). The combiner (`lab/combiner.py`) then makes one card per stock in the CARDS tab.

## Rules the code enforces

- A score exists only if the engine really computed it. Otherwise the score is empty, never a made-up 50.
- An engine may only use data up to the day before (no looking into the future).
- Earnings surprises are paused pending dated, independently checked pre-announcement estimates; see [earnings evidence](docs/EARNINGS_EVIDENCE.md).
- Every holding gets exactly one row per engine per day. The first complete live score/card batch is preserved; reruns have separate local artifacts.
- If one engine crashes, the others still run; if the table fails its checks, nothing is written.
- Honest testing (`lab/validation.py`): results are measured from the next open a trade could get;
  model checks use purged, embargoed walk-forward windows; evidence is counted in independent
  20-day periods, not overlapping days; a placebo run on shuffled answers must score about 0.50;
  live results in the locked holdout (`config/holdout.json`) are for judging, never tuning. Training labels must finish before the lock begins.
- Current-engine evidence requires complete, version-matched cohorts and original timely live runs;
  overlapping replay dates cannot count twice for learning. See [code review](docs/CODE_REVIEW_20261205.md).

## Weekly report card

Every Saturday (`lab/report_card.py`, tab ENGINE_REPORT) each engine gets a plain verdict per
horizon: **helping**, **no evidence yet** or **hurting**, after allowing for luck and for how many
things were compared (deflated Sharpe ratio). It only judges; it never changes the votes.

## Run it

```
pip install -r requirements.txt
python -m pytest -q
python -m lab.run_daily --date 2026-12-04
```

Research integrity, including the experiment register and the original-forecast publishing rules, is described in [docs/RESEARCH_INTEGRITY.md](docs/RESEARCH_INTEGRITY.md).

Operational checks and missing-run diagnosis: [monitoring](docs/MONITORING.md).

Upcoming earnings, ex-dividend dates and central-bank decisions: [event calendar](docs/EVENT_CALENDAR.md) (partial, manually verified, context only).

The existing weekly workflow also provides [descriptive post-mortems](docs/WEEKLY_POSTMORTEMS.md) from original live forecasts and fully matured outcomes. No tuning.

Changes are logged in `CHANGELOG.md`.
