# Change log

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
- Step 2a: each run writes its rows to the Sheet's ENGINE_SCORES tab (header checked first; re-runs overwrite the same rows; new rows appended with no gaps; every row read back and compared).
- Fundamental engine v0.2: signal weights now come from two published free libraries (Chen-Zimmermann release 2026.10 on Hugging Face; Jensen-Kelly-Pedersen global factor data, US and UK), using each signal's 2006-2025 t-statistic; signals that stopped working get weight 0. UK-listed stocks use UK weights. Research script lab/research/library_weights.py; outputs config/fundamental_weights.json and docs/library_signal_scoreboard.csv (518 library signals ranked by recent record).
- Combiner v0.1: each engine's scores become ranks among today's holdings (0-100), averaged with weights from config/combiner_weights.json (equal until track records exist) into one card per stock: house score, engines with a score, engines above the middle, disagreement, strongest engine and its reason, quant probability, 20-day volatility and risk level. Written to the Sheet's CARDS tab (same safety rules as ENGINE_SCORES). The house score is not yet a probability.
- Daily schedule ON: engines + cards run Mon-Fri 06:15 UTC (before the PM/CIO step).
- RULES V3.0 approved by Armin (Sheet tab RULES_V3, config/rules_v3.json): softer jumpiness adjustment, calm = sqrt(30/vol) kept between 0.5 and 1.5.
- Paper book start (config/book_start.csv) from the real holdings at the 2026-12-04 close.
- lab/orders.py: size formula and rule check (max 2 actions, conviction 1-3, card from today, direction must agree with the house score, 0.5- RULES V3.0 approved by Armin (Sheet tab RULES_V3, config/rules_v3.json): softer jumpiness adjustment, calm = sqrt(30/vol) kept between 0.5 and 1.5.
- Paper book start (config/book_start.csv) from the real holdings at the 2026-12-04 close.
- lab/orders.py: size formula and rule check (max 2 actions, conviction 1-3, card from today, direction must agree with the house score, 0.5-3 percent per trade, 15 percent max position, cash never below 0 after costs, EXIT sells all).
- DECISIONS tab created. Claude scheduled task "Lab v3 — morning committee (PMs + CIO)" (trig_018spkuJMyBCdxqJQsMYSaF5) runs Mon-Fri 08:07 London: two separate PM subagents argue from CARDS numbers, the CIO picks at most 2 actions with conviction 1-3 (no sizes) and writes DECISIONS. Instructions copied in agents/committee_claude.md.
