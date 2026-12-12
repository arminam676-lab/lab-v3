# Change log

## 2026-12-12 — committee v2: all the evidence, a real debate, written minutes (asked for by Armin)
- Week 1 showed the committee copying the scores: it saw only the CARDS, PM_A (opportunities) and PM_B
  (risks) never read each other, and the CIO added the top house score and trimmed the bottom one every
  day (ADD TSM 5 days running, conviction always 2, never HOLD) — the same rule as the maths-only book.
  COMMITTEE and ENGINES_ONLY ended the week $2 apart.
- From Mon 14 Dec: code builds an evidence pack (COMMITTEE_PACK: scores + engine reasons + track
  records, price moves vs the S&P, our weights and recent trades, news text, coming events, market
  backdrop). Two analysts with the same job analyse it independently, then answer each other's memo
  (agree / challenge / update). The CIO decides and writes minutes (COMMITTEE_MINUTES): where it
  followed or went against the scores, repeats, a pre-mortem and checkable expectations.
- Rules V3.1: COMMITTEE sizes are conviction-led (3% x conviction/3 x calm), not house-score-led, and the
  committee may act against the house score (logged, not blocked). A committee buy that exceeds its cash
  is shrunk to fit if still >= 0.5%. ENGINES_ONLY, TREND_200D and every other rule are unchanged.
- Integrity: this change is structural (the committee did not do its intended job); it does not use any
  live outcome. Committee results are read as v1 (7–11 Dec) and v2 (from 14 Dec). The 31 Mar 2027
  success rule is unchanged.
## 2026-12-12 — committee evidence pack (COMMITTEE_PACK tab)
- New code step after fills + NAV writes one row per holding (+ _MARKET, + _COMPLETE) with today's engine
  views and reasons, price facts, book weights, recent committee orders, receipted news and upcoming events,
  so the committee reasons over the evidence instead of copying card scores. Code computes, AI reasons.
  Runs with continue-on-error and logs RUN_LOG_V3 step "pack"; the daily health status does not depend on it.
## 2026-12-12 — weekly report and orders can't silently miss a start (plumbing audit)
- weekly-report.yml: 12 Dec's Saturday timer never fired (started by hand at 11:58 UTC, which worked).
  Added backup timers (10:30, 13:30, 18:30 UTC) and a guard (lab/weekly_guard.py) that skips any part
  (ENGINE_REPORT, HUMAN_REPORT, postmortem receipt) already done that Saturday; manual force tick-box.
- orders.yml: GitHub's timer fired 13-17 hours late all week. A scheduled start before 08:30 UTC is now
  skipped and logged as SKIPPED; a backup timer at 09:20 UTC; closed-market days are logged as such.
  Use cron-job.org at 08:40 and 09:20 UTC (docs/MONITORING.md). No order, rule, engine or score logic changed.
## 2026-12-12 — quant reason line says how little its AUC check shows (engine audit; Armin to review)
- The committee kept quoting "quant AUC 0.47" as worse than a coin flip. That number comes from the last 40
  pre-lock days, i.e. only 2-3 separate 20-day periods, so it cannot be told apart from 0.50. The reason line now
  says so, and adds a within-day AUC (stocks ranked against each other on the same day — what the cards actually
  use) next to the pooled one. The tuning AUC is labelled optimistic (the same windows chose the tree count).
- Display only: same model, same training dates (all before the lock), same scores; version stays 0.2.2.
  Nothing is learned from holdout days; nothing is chosen from the new number.

## 2026-12-07 — one-off late-run switch (asked for by Armin)
- Armin chose to count 7 Dec anyway. New manual-run tick-box late_ok lets today's forecasts be published
  after 08:07 (today's date only). The daily health row still says FAILED: late timestamps, so the day
  stays marked as made with hindsight. Timers and cron-job.org never tick it.

## 2026-12-07 — engines can't silently miss a morning (asked for by Armin)
- 7 Dec: GitHub's 06:15 timer never fired, so no cards; the committee correctly wrote nothing, and a
  hand-started run at 08:24 was correctly refused by the 08:07 rule. Today's forecast is lost on purpose.
- Now several starters: cron-job.org (outside GitHub) at 06:10 London, plus GitHub's timer at 06:15,
  06:35 and 06:50 UTC. New gate job (lab/run_gate.py) skips a start if a live run already succeeded
  today and retries after a failed one. Manual "Run workflow" has a force tick-box.
- Early warning: a ChatGPT check at 07:00 London alerts Armin's phone if today's daily row is missing,
  leaving time to press "Run workflow" before 08:07. No engine, score, decision or rule changed.

## 2026-12-06 — your morning calls v2: one question, five options (asked for by Armin)
- One question every morning: "Over the next week, better or worse than my other holdings?" One tap per
  stock: Strong UP · UP · No call · DOWN · Strong DOWN (replaces UP/DOWN + Sure 1–3 + Why). Strong =
  one of the morning's top 3; more than 3 = judged as normal. No call = a pass, counted as coverage.
- "Right" now means beating (UP) or lagging (DOWN) the average holding, matching the question; 5 days
  is the headline, 20 days extra. Mood and free-text reasons left out on purpose.
- Written down before any result: config/human_calls_prereg.json. The Decision Engine rule ("follow the
  engines only when I agree, else sit out") is scored as decision_filter (Dec–Mar, look only) and
  decision_filter_fresh (1 Apr–30 Jun 2027, the only result that can pass: 12+ separate weeks, 95%,
  still ahead without its best 2 weeks; then must also beat ENGINES_ONLY after costs as a paper book).
- New groups you_strong / you_normal replace you_sure_1/2/3. Judging only: no engine, vote, order or
  committee change.

## 2026-12-05 — weekly post-mortems (proposed for Armin review)
- Reuse the Saturday workflow to calculate descriptive rank reversals and CIO misses, reference the original score/card/decision and exact outcome IDs, and record one bounded diagnostic receipt in RUN_LOG_V3. Missing or shortened windows are not mistakes.
- The weekly review instructions explain these cases without causal claims or holdout tuning. No new schedule, Sheet tab, trade or engine inputs.

## 2026-12-05 — upcoming event calendar (proposed for Armin review)
- Source-linked, manually maintained earnings, ex-dividend and central-bank decision dates; a 14-day view in the existing daily health receipt. Partial coverage and staleness stated explicitly.
- Informational only, after the blind calls. No new schedules, engine inputs, decisions or orders. See docs/EVENT_CALENDAR.md.

## 2026-12-05 (late) — fair test for your calls; AI committee added (asked for by Armin)
- The engines' score is a ranking, so judging their bottom half as "DOWN" in a rising market was
  unfair. Verdicts now use "did the UP picks beat the DOWN picks" for you and the engines; new
  headline group you_vs_engines compares the two spreads. Hit rates stay as extra info.
- New group you_vs_committee: where the CIO took a view, both judged on beating the S&P 500.

## 2026-12-05 — HISTORY data quality (proposed for Armin review)
- Validate numeric prices, volume, dates, OHLC bounds and duplicate identity before using HISTORY. Retain known bad dates with missing values and flag unusual moves without deleting them.
- Reject invalid entry/exit inputs; move outcome IDs to `|v2q1` (same v2 return convention, quality-checked input). Version Quant and Macro for the validated source.
- Actual read-only audit: 15,012 bars, two inconsistent OHLC bars and two review-only large moves; see docs/HISTORY_QUALITY_20261205.md. No changes to schedules or source Sheet.

## 2026-12-05 — current-engine evidence (proposed for Armin review)
- Exclude obsolete, incomplete, mixed-run and invalid-timestamp engine cohorts from current judging and tuning. House evidence requires matching engine cohorts and cards.
- Version-tag learning IDs so legacy evidence cannot supply votes or house probabilities; prefer original live observations over same-engine/date replays for tuning.
- Keep all original records, the locked holdout, human-call plan, engine mathematics and schedules unchanged.

## 2026-12-05 — your calls vs the engines (asked for by Armin)
- New direction: each weekday before 08:00 Armin calls UP/DOWN per holding in Notion "My morning
  calls" (blind); a Claude task copies them at 08:01 to the new HUMAN_CALLS tab (ON_TIME / LATE /
  MARKET_CLOSED) and clears Notion. The committee never reads them.
- New `lab/human_calls.py`, run by the Saturday weekly-report workflow after the report card, writes
  HUMAN_REPORT: your hit rate vs "always UP", the engines' (house top/bottom half) on the same calls,
  agree / disagree tables, by confidence, at 5 and 20 days, in separate periods. Judging only:
  no votes, calibration, orders or forecasts change. HUMAN tabs are not in the dataset export.

## 2026-12-05 — research integrity (proposed for Armin review)
- Freeze quant/macro fitting and learning inputs at the approved holdout boundary, including forward labels crossing the start.
- Preserve the original live engine scores and cards as one batch; separate rerun artifacts; pushes and PRs run tests only.
- Add an append-only experiment register, counting known external research comparisons in the weekly report.
- See docs/RESEARCH_INTEGRITY.md for scope, limitations and operating instructions.

## 2026-12-05 — weekly engine report card (approved by Armin)
- New `lab/report_card.py` + workflow `weekly-report` (Saturdays 08:30 UTC) writes the ENGINE_REPORT tab:
  for each engine and the house score, 5 and 20 days, back-test and live: average rank correlation per
  independent period, its t-stat, share of periods right, top-third-minus-bottom-third excess return, and
  the deflated Sharpe ratio ("% sure it's real" after counting comparisons). Verdict: helping / no evidence
  yet / hurting; no verdict before 6 separate periods. Judging only: votes and calibration are unchanged.
- ENGINE_REPORT added to the anonymised dataset export.

## 2026-12-05 — foundation: an honest scoreboard (approved by Armin)
Fixes from the read-only leak check (project doc "Lab v3 — leak check"). Nothing about the engines'
ideas changed; what changed is how results are measured and how much they are trusted.
- Outcomes are measured from the next open a trade could really get (US same day, London next day),
  not the close before the decision, so the overnight jump no trade could catch is no longer counted.
  New outcome ids end in `|v2`; older-method rows stay in OUTCOMES as history and are ignored.
- Locked holdout (config/holdout.json): live results from 2026-12-07 to 2027-03-31 are for judging
  only. Calibration and engine votes learn only from the back-test and live days outside it.
- Quant engine v0.2: settings (number of trees) chosen on 3 purged walk-forward windows (20-day purge
  + 5-day embargo), honest AUC reported on the newest 40 days never used to choose anything, then the
  final model retrains on every day whose answer is known (the newest ~80 days are no longer wasted).
- Placebo check: every live quant run also trains on shuffled answers (each stock gets another
  stock's answers); it must score about 0.50. Above 0.58 the reason line starts with LEAK WARNING.
  A test proves it catches the classic leaky (random-row) split.
- Evidence counted in independent periods: track records average each 20-day (or 5-day) period
  once; engine votes use periods / (periods + 12) instead of days / (days + 60); back-test periods
  count half and are recomputed each run from BACKTEST_SCORES with the new outcomes.
- Calibration: walk-forward over separate 20-day periods, each predicted by a fit that ended 25+
  trading days earlier; no % until it beats a coin flip over at least 12 test periods.
- Confirmed with tests, no change needed: the macro mood model is fitted only on VIX up to each
  scoring day; earnings count only if reported by the day before the decision (now fair, because
  outcomes start at the next open); all scaling is same-day across holdings or uses past data only.
- Known optimism, recorded not fixed: fundamental signal weights were chosen from 2006-2025 library
  evidence; the back-test uses today's 28 holdings (survivor bias). Fix = broad free training data.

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
- Step 3c: book keeping in code. lab/ledger.py + lab/run_books.py. Orders job (Mon-Fri 08:40 UTC, .github/workflows/orders.yml): CIO actions from DECISIONS and the no-AI ENGINES_ONLY actions (ADD best card, TRIM worst card, conviction 2) are sized and rule-checked into V3_ORDERS; sales are processed before buys so their proceeds can fund buys (only ~$681 cash at the start). Daily run now also fills pending orders at the next official open from HISTORY (US same day, London next day; pence x GBP/USD) and writes V3_NAV for HOLD, ENGINES_ONLY, COMMITTEE and YOU (YOU = HOLD until eToro is connected). IGLN, ANT, ETH and the copy sleeve are valued at their 4 Dec price for now (listed in each NAV row).
- Health log: every scheduled/manual GitHub job writes an OK or FAILED line to the Sheet's RUN_LOG_V3 tab (lab/health.py); the committee reports a FAILED or missing morning run first in its phone message.
- V3_NAV: new SPY_BENCHMARK row (the starting money in the S&P 500 from the 4 Dec close, price only); ETH and any holding with a daily close in HISTORY is now valued at it (IGLN, ANT and the copy sleeve still at their 4 Dec value).
- Step 8 (scoring and learning), lab/scoring.py + lab/run_learning.py, runs each weekday before the engines: matured 5/20-day outcomes vs the S&P 500 -> OUTCOMES; track records for each engine, the house score (rank correlation; Brier for quant) and PM_A/PM_B/CIO (hit rate, average outcome after UP/DOWN) -> ENGINE_TRACK; on Mondays new engine votes -> COMBINER_WEIGHTS (vote = (1-s) x 25% + s x evidence, s = days/(days+60)); the combiner uses the newest votes.
- Sheet writer adds rows automatically when a tab is full.
- Step 4 back-test (lab/backtest.py, manual workflow backtest.yml): quant, fundamental and macro replayed every 5th trading day using only data known then; past scores -> BACKTEST_SCORES (dataset), track records -> ENGINE_TRACK (kind engine_backtest). Engine votes count back-test days at half weight. Caveat recorded on every row: our own 28 holdings picked with hindsight.
- YOU book from eToro: the brief task copies Armin's eToro holdings into ETORO_SNAPSHOT (ending with a _COMPLETE marker row = number of rows; incomplete days are ignored); code turns each change in units into a FILLED YOU order at eToro's price. Snapshot prices now also value IGLN, ANT and the copy sleeve for every book.
- Daily Notion brief: one fixed page "Lab v3 — today's brief" under Finance, rebuilt Mon-Fri 09:53 London by the Claude task "Lab v3 — daily brief (Notion) + eToro snapshot" (trig_01RT5Yhpz8dV5EeCT6G4mnM7): decision and what code did with it, scoreboard of the four books + S&P 500, how the AI decided, best/worst cards, who has been right, AI mistake watch, concept of the day, a 2-minute task with a reply to yesterday's answer. Instructions in agents/brief_claude.md.
- Market holidays (lab/market_calendar.py, exchange_calendars): on days New York is closed the daily job skips the learning step and the engines, and the orders job does nothing; the health log says MARKET_CLOSED. London-only holidays: London orders fill at the next London session.
- Splits and dividends (lab/corporate.py): Alpha Vantage SPLITS/DIVIDENDS (cached weekly, at most 6 calls a day; earnings cut to 15) -> CORP_ACTIONS. Every book applies splits (units x factor) and cash dividends (units held the day before x amount) in date order; a split is never read as one of Armin's trades; London dividends are read as pence or pounds by a yield check (unclear ones skipped and noted). The S&P 500 benchmark is now total return (dividends reinvested).
- Calibrated percentage (5c): the learning step fits chance(beat S&P over 20 days) from the house score (logistic, older 70% of dates fit, newest 30% test), using back-test and live outcomes -> CALIBRATION tab. Cards get house_prob_beat_spy_20d only when that test beats a coin flip; otherwise blank.
- Weekly review (5d): Saturday 10:23 London Claude task rebuilds the Notion 'Lab v3 — weekly review' page (agents/weekly_review_claude.md). Committee and brief now stop politely on MARKET_CLOSED days and show the calibrated % (column U).
- TREND_200D book (5e): a famous simple rule with no AI — hold a stock only while its close is above its 200-day average; below -> EXIT, back above -> BUY back to its 4 Dec weight (sales first, buys cut to cash). Orders made in the orders job, valued daily like the other books.
- Bloomberg loader (5f): lab/data/bloomberg.py reads hand-exported annual accounts from data/bloomberg/*.csv (layout in the file header and TEMPLATE.csv.example), checks every row (known ticker, dates, announced after year end and within 400 days, positive assets) and feeds London-only companies into the fundamental engine, point in time by announcement date.
- Data dictionary and export (5g): docs/DATA_DICTIONARY.md describes every tab and column. `python -m lab.export_dataset` / the manual "export-dataset" job writes an anonymised copy (money and units per $100,000 of the 4 Dec start; no eToro snapshot, run links or Bloomberg data).
- Fixes from the 5 Dec status check (fix/scoring-export-you-20261205):
  - 20-day chances are judged (Brier) only at 20 days, not at 5.
  - Outcomes: if a stock has no close on the planned last day, the S&P 500 is measured to the same day; the row is recomputed when the missing close arrives (complete rows never change).
  - Calibration must also beat "always say the usual win rate" (new CALIBRATION column brier_test_baserate), and cards apply it to the same 3-engine core score it was learned on (no news, equal votes), so back-test learning transfers like for like.
  - Export rescales dollar figures inside free text (e.g. "not enough cash ($681 left)"); ETORO_TRADES never exported.
  - YOU book: real eToro closed trades (new ETORO_TRADES tab, copied by the brief) give exit prices and fees; exits without a record are labelled ESTIMATED; a day with only cash counts as a full sell-off; new YOU_RECON tab compares the real account with the YOU book every snapshot (cash gaps = deposits/withdrawals/fees, copy sleeve, unknown symbols). Book state now ignores fills after the day asked for.
