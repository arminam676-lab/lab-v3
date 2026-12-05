# Toolkit: borrowed finance maths

Ready-made, tested formulas for the parts of the lab that come AFTER the engines:
combining their scores, sizing positions, measuring risk, and marking the lab's homework.
None of this predicts prices. The engines still do that.

The files in `joellewis/` are an unchanged copy of 11 scripts from
[JoelLewis/finance_skills](https://github.com/JoelLewis/finance_skills)
(MIT licence, copied at commit `90a62e2`). Don't edit them; wrap or fix them outside that folder.
`tests/test_toolkit.py` checks each one against answers worked out by hand or by another library.
They need numpy and scipy (scipy already comes with scikit-learn).

## What to use, and where

| Lab step | File | What it gives you |
|---|---|---|
| Combine the 4 engines | `asset_allocation.py` → `BlackLitterman` | Blends each engine's view with how sure it is. Surer views move the answer more. |
| CIO: how much to buy | `bet_sizing.py` → `KellyCriterion`, `PositionSizer` | Kelly / half Kelly, size for a target risk, size by conviction |
| CIO: spread the risk | `asset_allocation.py` → `RiskParity` | Weights so each holding adds the same risk |
| Risk check before a trade | `forward_risk.py` → `ForwardRisk` | VaR, CVaR (average bad-day loss), each holding's share of risk, stress tests |
| Quant engine | `volatility_modeling.py` | EWMA and GARCH volatility forecasts |
| Quant engine | `statistics_fundamentals.py` | Steadier covariance for small data (shrinkage), regression, bootstrap |
| Macro engine | `currencies_and_fx.py` → `InternationalReturn` | Splits a US stock's return into stock move vs pound/dollar move |
| Learning agent | `performance_metrics.py` → `PerformanceScorecard` | Sharpe, Sortino, how often it beat SPY (batting average), win/loss size |
| Learning agent | `historical_risk.py` → `HistoricalRiskAnalyzer` | Biggest fall (max drawdown), past VaR, rolling volatility |
| Learning agent | `performance_attribution.py`, `factor_investing.py` | Used by `lab/learning/review.py` (attribution, "copying SPY?" check) |
| CIO: is a trade worth its cost | `costs.py` (ours) + `rebalancing.py` | eToro UK costs: spread, 0.5% UK stamp duty on buys, 1% crypto fee; `worth_trading()` only says yes if the expected gain beats 2x the round-trip cost |

## Known limits (found in testing)

- `RiskParity.optimal_weights` stops a little early: about 0.2 percentage points off the exact answer.
- `garch11_fit` doesn't subtract the average return first and assumes normal returns. Fine for daily stock returns; the `arch` package is stricter if we ever need it.
- `sharpe_ratio` divides by the spread of returns, not of excess returns. Same answer when the risk-free rate is a constant.
- Not wired into `run_daily` yet. The PM/CIO step will call these.
