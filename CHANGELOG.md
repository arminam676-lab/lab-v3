# Change log

## 2026-12-05
- Toolkit: unchanged copy of 8 finance-maths scripts from JoelLewis/finance_skills (MIT) in `lab/toolkit/joellewis/`: Black-Litterman (combine engine views by confidence), Kelly and risk-based sizing, risk parity, VaR/CVaR and stress tests, EWMA/GARCH volatility, shrinkage covariance, pound/dollar return split, performance scorecard, drawdowns. 19 new tests with hand-worked answers. Not wired into the daily run yet. Known limits listed in `lab/toolkit/README.md`.
- Learning tools (`lab/learning/`, not wired into the daily run): back-test that replays the engines on past days, measures whether each stock really beat SPY over 20 trading days, and calibrates each engine's points into a tested probability with no hindsight (Brier score, skill vs a lazy guess, AUC, READY only with 250+ checked rows and skill above 0). Manual `backtest` workflow on GitHub. Attribution (allocation vs selection) and a "is the lab just copying SPY?" check for the learning agent.
- eToro cost gate (`lab/toolkit/costs.py`): UK fees checked 5 Dec 2026 ($0 commission, 0.5% stamp duty on UK buys, 1% crypto each way; spreads are cautious assumptions). The CIO trades only when the expected gain beats 2x the round-trip cost.
- Fundamental engine: best/worst signal labels in the reason line no longer change between runs (a set's random order decided ties). Points were never affected.
- Daily run, step 1 (idle until used): RAW points become a tested probability only for engines with a reviewed `config/calibration/<engine>.json` of the same engine version. The back-test now produces these files for READY engines only; a person copies them in.
- Daily run, step 2: combine step writes `outputs/combined/<date>.csv` (Black-Litterman blend of tested engine views starting from "no edge", plus the eToro cost check). Separate table; never edits ENGINE_SCORES; a failure only prints a warning. Today every row is NO_DATA.
- Checked: on the test data, every engine's output and the daily run's ENGINE_SCORES are byte-for-byte the same as before these changes.
- PM bias checklist (`agents/pm_bias_checklist.md`): 10 questions each PM answers before voting, adapted from Joel Lewis's finance-psychology skill.

## 2026-12-04
- Fresh start (the old lab-v2-engine repo was deleted by Armin).
- Skeleton: four placeholder engines, the shared ENGINE_SCORES format and its checks, a daily runner, tests.
- Holdings list copied from LIVE_BOOK (28 lines, excluding the copy sleeve and cash).
- GitHub workflow runs the tests on each push; the daily schedule is off.
- Connection check (FRED, Alpha Vantage, Sheet via keyless Google login lab-v3-22303). Prints OK/FAIL only.
- Quant engine v0.1: Qlib Alpha158 signals + LightGBM, trained on the Sheet's HISTORY (prices in USD, US trading calendar); predicts the chance of beating SPY over 20 trading days; validation AUC shown in every reason. ETH (no volume), IGLN and ANT (no history) get NO_DATA.
- Python 3.11 with pinned packages; the daily workflow now scores today's holdings on each push (schedule still off).
- Shared format: new raw_score column and RAW status (score computed, probability not yet tested); the probability stays empty until back-testing.
- Fundamental engine v0.1: points from 5 published signals (gross profitability, ROA, ROA change, accruals, asset growth) using SEC EDGAR filings public before the scoring date, plus the latest Alpha Vantage earnings surprise (cached, max 20 calls a day). UK-only companies get NO_DATA until Bloomberg/WRDS. Hand-checked SEC ticker mapping (US 'RR' and 'ONT' are different companies).
- Macro engine v0.1: 3-state Markov model on VIX since 2005 (calm/normal/stressed; filtered, no hindsight) + each stock's average 20-day return vs S&P in stressed vs other markets; reason names the macro factor (rates, oil, dollar, fear, credit) each stock moved with most over the past year. RAW points.
- Price history is downloaded once per run and shared by all engines.
- News engine v0.1: fixed formula over NEWS_FORMS rows filled by a ChatGPT agent (direction x magnitude x novelty x not-yet-priced x confidence x age decay, last 7 days, before the scoring date). Stocks with no stories get NO_DATA. Agent instructions in agents/news_reader_chatgpt.md. NEWS_FORMS tab created in the Sheet.
