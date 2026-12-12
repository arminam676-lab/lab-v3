# Lab v3 — data dictionary

Every tab the lab writes in the Google Sheet (ID `1gc2JbgAA8K1rLSeurSlKhzizz3kpRO_zx266AsQplC4`).
Dates are London trading days, text `YYYY-MM-DD`. Times are UTC. Money is US dollars unless a column says otherwise.
Each row has a unique id in column A; code updates a row in place by that id and never leaves blank rows.

"Point in time" means a row only uses information that was public before its date. This is what makes the
dataset honest: nothing in a row could have been known only later.

## Inputs

### HISTORY (written by Google Sheets formulas)
Daily prices, about 2 years, blocks of columns side by side: row 1 holds the Google ticker (e.g. `LON:BP`),
then date, open, high, low, close, volume. London prices are in pence; `CURRENCY:GBPUSD` converts them.

### NEWS_FORMS (written by the ChatGPT news reader, about 05:30)
One row per news story. Fixed answers only; the agent never writes a number used in maths.

| Column | Meaning |
|---|---|
| form_id | `NF-YYYYMMDD-TICKER-n` |
| published_utc | when the story came out |
| ticker | one of our holdings |
| headline | max 120 characters |
| source_url | link |
| event_type | EARNINGS, GUIDANCE, ANALYST, M&A, PRODUCT, REGULATORY, LEGAL, MANAGEMENT, MACRO, OTHER |
| direction | GOOD, BAD, NEUTRAL |
| magnitude | 1 small, 2 medium, 3 large |
| novelty | NEW or REPEAT |
| already_priced | YES, PARTLY, NO |
| confidence | HIGH, MEDIUM, LOW |
| one_line_why | max 20 words |
| agent_run_id | `NEWS-YYYYMMDD-HHMM` |
| filled_utc | when the row was written |

### ETORO_SNAPSHOT (written by the Claude brief, about 09:53) — PRIVATE, never exported raw
Armin's real eToro holdings, read-only, once a day.

| Column | Meaning |
|---|---|
| snapshot_id | `date\|symbol` |
| date | London date of the snapshot |
| symbol | eToro symbol; also COPY_SLEEVE (the copied trader), CASH, and `_COMPLETE` (written last, only if every holding was read) |
| units | units held |
| value_usd | value in dollars |
| current_rate | price eToro showed |
| etoro_asof_utc | eToro's timestamp |
| created_utc | when the row was written |

### ETORO_TRADES (written by the Claude brief, about 09:53) — PRIVATE, never exported
Armin's closed eToro trades since 4 Dec, copied exactly from eToro's trading history.
Used for real exit prices (when clearly in dollars) and real fees in the YOU book.

| Column | Meaning |
|---|---|
| trade_id | eToro position ID |
| symbol | as eToro gives it |
| close_date, close_rate | when and at what rate the position closed |
| units, fees, net_profit | as eToro gives them (net_profit excludes fees) |
| is_mirror | TRUE for copy-trading positions (ignored by the YOU book) |
| created_utc | |

### YOU_RECON (code, daily job) — the real account vs the lab's YOU book
One row per complete eToro snapshot, both valued at eToro's own prices that day. Judging only.

| Column | Meaning |
|---|---|
| recon_id, date | snapshot day |
| etoro_total_usd, lab_you_usd, gap_usd | real total, lab total, difference |
| etoro_cash_usd, lab_cash_usd, cash_gap_usd | cash: a gap means a deposit, withdrawal, fee, dividend or interest the lab hasn't seen |
| etoro_copy_usd, lab_copy_usd | copy-trading sleeve (the lab keeps it at its 4 Dec value) |
| unmatched_symbols | eToro symbols the lab doesn't know, and lab holdings missing on eToro ("lab only") |
| note | "matches" or what differs |
| created_utc | |

### CORP_ACTIONS (code, daily job) — splits and dividends after 4 Dec 2026
| Column | Meaning |
|---|---|
| event_id | `ticker\|kind\|date` |
| ticker, kind | SPLIT or DIVIDEND |
| date | ex-date (from that day the buyer no longer gets the dividend) |
| amount_local | dividend per share as Alpha Vantage gave it |
| factor | split factor (2 = one share became two) |
| amount_usd | dividend per share in dollars; London amounts checked as pence or pounds by a yield test; blank if unclear |
| note | how the amount was read |
| created_utc | |

### data/bloomberg/*.csv (files in the GitHub repo, not the Sheet)
Annual accounts for London-only companies, exported by hand from Bloomberg. Layout and checks:
see the top of `lab/data/bloomberg.py`. Licensed data: stays private, never exported or sold.

## What the engines and code produce

### ENGINE_SCORES (code, 06:15) — one row per engine per stock per day
| Column | Meaning |
|---|---|
| row_id | `date\|engine\|ticker` |
| asof_date | the day the score is for (uses data up to the day before) |
| ticker | holding |
| engine | quant, fundamental, macro, news |
| engine_version | code version that made it |
| status | OK (has a checked probability), RAW (a score, no probability), NO_DATA, NOT_BUILT, ERROR |
| raw_score | the engine's own score (required for OK and RAW) |
| prob_beat_spy_20d | chance (0–1) of beating the S&P 500 over 20 trading days; only when status is OK |
| horizon_days | 20 |
| reason | plain-English reason, including what data was missing |
| data_cutoff | newest data date the engine used |
| run_id, created_utc | which run wrote it, and when |

### BACKTEST_SCORES (code, manual back-test) — same columns as ENGINE_SCORES, for past days
Scores the engines would have given on past days, using only data public before each day.

### CARDS (code, 06:15) — one row per stock per day: what the AI committee reads
| Column | Meaning |
|---|---|
| card_id | `date\|ticker` |
| asof_date, ticker | |
| house_score | 0–100: the stock's rank among our holdings, all engines combined by their votes |
| engines_with_score | how many engines had something to say |
| engines_above_middle | how many engines rank it in the top half |
| disagreement | spread (standard deviation) of the engines' ranks; 0 = they agree, above 30 = they disagree a lot |
| strongest_engine, strongest_reason | the engine furthest from the middle, and why |
| quant_prob_beat_spy_20d | the quant engine's probability |
| quant_rank, fundamental_rank, macro_rank, news_rank | each engine's rank 0–100 |
| vol_20d_pct | how jumpy the price was over 20 days, yearly % |
| risk_level | low, medium, high from vol_20d_pct |
| weights | the engine votes used |
| combiner_version, run_id, created_utc | |
| house_prob_beat_spy_20d | % chance of beating the S&P 500 over 20 days, from the core score (plain average of quant, fundamental and macro ranks: the same recipe the back-test used to learn it); blank until CALIBRATION says usable YES |

### COMMITTEE_PACK (code, daily job right after fills + NAV, ~06:20) — the committee's evidence pack
Code gathers and computes; the AI committee only reasons over it. One row per holding per day, then one
`_MARKET` row, then one `_COMPLETE` row written last (only after the rows above were read back and matched).
Written once per day (a second run changes nothing; a day with rows but no `_COMPLETE` fails and needs review).
Every value is text or a number; blank = unknown, and `data_gaps` says why. Nothing after 06:10 London on
`asof_date` is used: prices are HISTORY closes before the date, orders are those made before the date,
news needs a valid OK news-reader receipt made by 06:10. Never reads HUMAN_CALLS or HUMAN_REPORT.
Built by `python -m lab.committee_pack --date YYYY-MM-DD --sheet` (logs RUN_LOG_V3 step `pack`).

| Column | Meaning |
|---|---|
| pack_id | `date\|ticker` (also `date\|_MARKET`, `date\|_COMPLETE`) |
| asof_date, ticker, market | ticker `_MARKET` = market-wide row, `_COMPLETE` = end marker |
| house_score, engines_with_score, disagreement | today's CARDS values |
| quant_score, fundamental_score, macro_score, news_score | each engine's rank 0–100 on today's card (blank = engine had no score) |
| quant_reason … news_reason | today's ENGINE_SCORES reason text, cut to 300 characters |
| price_date | last close used (the day before `asof_date` or earlier) |
| ret_1d_pct, ret_5d_pct, ret_20d_pct, ret_60d_pct | % change over the last 1/5/20/60 of the stock's own trading days, in its own currency (London in pence) |
| excess_vs_spy_5d_pct, excess_vs_spy_20d_pct | that return minus SPY's return over the same dates |
| pct_vs_200d_avg | % above (+) or below (−) the average of the last 200 closes; blank with fewer than 200 |
| vol_20d_pct | same jumpiness measure as the cards (yearly %) |
| max_drawdown_60d_pct | biggest fall from a high within the last 61 closes (0 or negative) |
| committee_weight_pct, engines_only_weight_pct, hold_weight_pct | % of each book in this holding, by the same ledger code and prices as V3_NAV (0 = not held) |
| committee_recent | COMMITTEE orders made in the last 10 New York sessions before the date, newest first: `MM-DD ACTION cCONVICTION STATUS[: reject reason]` |
| days_since_last_committee_action | New York sessions since the last COMMITTEE order that was not REJECTED; blank = never |
| news_recent | up to 3 newest NEWS_FORMS stories from the last 3 days (from runs with a valid OK receipt): `published \| event_type \| direction \| magnitude \| already_priced \| headline \| one_line_why`, joined by ` \|\| ` |
| news_count_7d | stories in the last 7 days from valid runs |
| events_next_14d | from config/event_calendar.json: the holding's own events plus Fed/BoE/ECB decisions, `date SUBJECT KIND STATUS: label`; blank if the calendar is unavailable |
| vix_last, vix_change_5d, dgs10_last, dgs10_change_5d | `_MARKET` only. Blank for now: no cached FRED copy in this job (not downloaded, to stay fast) |
| macro_mood | `_MARKET` only: the macro engine's mood as written in today's macro reasons, e.g. `calm (stress chance 12%)` |
| nav_date | `_MARKET` only: date of the newest V3_NAV rows used |
| committee_nav_usd, committee_return_pct, engines_only_…, hold_…, trend_200d_…, spy_benchmark_… | `_MARKET` only: newest V3_NAV `nav_usd` and `return_since_start_pct` per book |
| committee_cash_pct | `_MARKET` only: COMMITTEE cash as % of its value |
| engine_track | `_MARKET` only: newest ENGINE_TRACK 20-day rows, `who live/backtest 20d: corr ±x.xxx n=days` |
| calibration | `_MARKET` only: newest current CALIBRATION row: usable flag and Brier scores (test, coin flip, base rate) |
| data_gaps | what is missing and why (on `_MARKET`: also sections that could not be built) |
| row_count | `_COMPLETE` only: number of rows above it for the date |
| run_id, created_utc | |

### DECISIONS (Claude committee, 08:07)
| Column | Meaning |
|---|---|
| decision_id | `date\|role\|ticker` |
| decision_date | |
| role | PM_A, PM_B (two analysts with the same job, from committee v2 on 14 Dec 2026; before that PM_A hunted opportunities and PM_B risks), CIO (decides) |
| ticker | or HOLD |
| stance | UP, DOWN, NONE |
| action | CIO only: BUY, ADD, TRIM, EXIT, HOLD |
| conviction | CIO only: 1–3 |
| cited_numbers | the numbers the view rests on (cards, and from v2 also the evidence pack) |
| reason | ≤ 25 words (v1); PM ≤ 40, CIO ≤ 60 words (v2) |
| agent_run_id, created_utc | |

### COMMITTEE_MINUTES (Claude committee v2, 08:07) — how the committee reached its decision
| Column | Meaning |
|---|---|
| minutes_id | `date\|stage` |
| decision_date | |
| stage | PM_A_R1, PM_B_R1 (independent analyses), PM_A_R2, PM_B_R2 (each answers the other), CIO_MINUTES (the decision and the reasoning) |
| tickers | tickers discussed, space-separated |
| text | the full memo in plain English (scores vs other evidence, agreement/conflict, what would make it wrong, checkable expectations) |
| agent_run_id, created_utc | |

### V3_ORDERS (code, 08:40 UTC orders job; fills in the 06:15 job)
| Column | Meaning |
|---|---|
| order_id | `date\|book\|ticker` |
| decision_date | |
| book | COMMITTEE, ENGINES_ONLY, TREND_200D, YOU |
| ticker, action, conviction | |
| house_score, vol_20d_pct | copied from the card |
| signal | how far the house score is from 50, 0–1 |
| calm | jumpiness adjustment, 0.5–1.5 |
| trade_pct | size as % of the book |
| trade_usd | dollars (minus = sell) |
| est_cost_usd | estimated trading cost |
| status | PENDING_FILL, FILLED, REJECTED |
| reject_reason | why a rule stopped it; for TREND_200D it records the rule check (`rule: close vs 200-day average`) |
| fill_date, fill_price_usd | next market open after the decision |
| units | units bought (+) or sold (−) |
| rules_version, created_utc | |

YOU orders are not decided by the lab: code writes one whenever Armin's real eToro units change between snapshots
(splits are not counted as trades).

### V3_NAV (code, 06:15) — each book's value every day
| Column | Meaning |
|---|---|
| nav_id | `date\|book` |
| date | valued at the close of the day before |
| book | HOLD (do nothing), ENGINES_ONLY (maths, no AI), COMMITTEE (AI), YOU (real trades), TREND_200D (simple rule), SPY_BENCHMARK (S&P 500, dividends reinvested) |
| nav_usd, cash_usd | |
| vs_hold_usd | ahead (+) or behind (−) doing nothing |
| return_since_start_pct | since the 4 Dec 2026 close |
| positions | how many holdings |
| priced_at_start_price | holdings with no daily price (valued at the snapshot or 4 Dec price) |
| price_date | newest price used |
| note, run_id, created_utc | |

### Locked holdout (config/holdout.json)
Live results from 2026-12-07 to 2027-03-31 are for judging only. The learning step still writes
their OUTCOMES and ENGINE_TRACK rows, but CALIBRATION and COMBINER_WEIGHTS never learn from them,
and no future tuning (quant settings, nightly changes) may either. Armin reviews them once at the end.

### OUTCOMES (code, learning step) — what really happened
| Column | Meaning |
|---|---|
| outcome_id | `date\|ticker\|horizon\|v2q1`. Same v2 measurement convention, with validated HISTORY inputs; older unversioned and v2 rows stay as history and are ignored by current judging and learning |
| date | the scoring day |
| ticker, horizon_days | 5 or 20 |
| from_date, to_date | the price window: from_date = the open of the first session after the ~08:40 UTC decision (US same day, London next day); for holdings with no open price (ETH) it falls back to the close before the decision |
| stock_return_pct, spy_return_pct | |
| excess_return_pct | stock minus S&P 500 |

If a stock has no close on the planned last day (e.g. a London holiday), its window ends on its last
real close and the S&P 500 is cut to the same day. When the missing close arrives, the row is
recomputed under the same id. Complete rows never change.
| created_utc | |

### ENGINE_TRACK (code, learning step) — who has been right
| Column | Meaning |
|---|---|
| track_id | `date\|who\|horizon\|source` |
| date | |
| who | quant, fundamental, macro, news, house, PM_A, PM_B, CIO |
| kind | engine_live, engine_backtest, decision |
| horizon_days | 5 or 20 |
| n_days, n_forecasts | how much evidence. Days overlap (a 20-day result shares 19 days with the next), so the note says how many independent periods they really are |
| avg_rank_corr | +1 = ranked stocks perfectly, 0 = no link, −1 = backwards. Averaged per independent 5- or 20-day period first, so a run of overlapping days counts once |
| hit_rate_pct | decisions: % where the call's direction was right vs the S&P 500 |
| brier | probability error (lower is better; always saying 50% scores 0.25) |
| avg_excess_up_pct, avg_excess_down_pct | average excess return after UP and DOWN calls |
| note, created_utc | |

### COMBINER_WEIGHTS (code, Mondays) — engine votes
| Column | Meaning |
|---|---|
| weights_id, date | the day the votes were set |
| quant, fundamental, macro, news | votes, sum to 1 |
| evidence_share | how much the votes follow evidence vs equal votes: periods / (periods + 12), counting independent 20-day periods (back-test periods count half). Live days in the locked holdout (config/holdout.json) never count |
| rule | the formula used |
| created_utc | |

### CALIBRATION (code, learning step)
| Column | Meaning |
|---|---|
| calibration_id, date | the day it was fitted |
| intercept, slope | chance = 1 / (1 + e^−(intercept + slope × (house − 50)/50)) |
| n_fit, n_test | n_fit = points in the final fit; n_test = points predicted out of sample. Walk-forward: each separate 20-day period is predicted by a fit that ended 25+ trading days before it (purge + embargo). Locked-holdout days are never used |
| brier_test | its error on the test days |
| brier_test_coinflip | error of always saying 50% on the same days |
| brier_test_baserate | error of always saying the usual win rate (share of wins in the data each test was fitted on); usable YES needs beating this too |
| usable | YES only if it beat the coin flip over at least 12 independent test periods; `NO: only k of 12 test periods so far` when it beat the coin flip on too little evidence; NO otherwise |
| created_utc | |

### ENGINE_REPORT (code, Saturdays 08:30 UTC) — the weekly report card: helping or luck?
One row per engine (and the house score), per source (backtest / live), per horizon (5 / 20 days).
Judging only: nothing here changes votes or the calibration. Live rows include the locked holdout.

| Column | Meaning |
|---|---|
| report_id | `date\|who\|source\|horizon` |
| date | the Saturday of the report |
| who | quant, fundamental, macro, news, house |
| source | backtest (past days, re-scored) or live (real daily scores) |
| horizon_days | 5 or 20 |
| n_periods | separate 5- or 20-day periods with results (overlapping days count once) |
| n_days | scoring days behind them |
| avg_ic | average rank correlation of scores with what happened (+1 perfect, 0 no link, −1 backwards), one value per period |
| ic_tstat | how far above zero the average is, in standard errors (about 2+ is notable) |
| pct_periods_positive | share of periods where it ranked stocks the right way |
| top_minus_bottom_pct | how much its top third of stocks beat its bottom third, % excess vs the S&P 500 |
| prob_real_pct | deflated Sharpe ratio: % chance the result is real after allowing for n_trials comparisons, a short sample and odd shapes |
| n_trials | how many engine/horizon/source results were compared this week, plus registered external research comparisons and optional additional tries |
| verdict | helping (≥95% real, 6+ periods), hurting (≥95% sure it ranks backwards), or no evidence yet |
| note | plain-words reason for the verdict |
| created_utc | when written |

### HUMAN_CALLS (copier task "copy my morning calls", Mon–Fri after 08:00 London) — Armin's own calls
From 7 Dec 2026 (v2): before 08:00, without looking at the lab, Armin answers one question per holding
in Notion "My morning calls": **"Over the next week, better or worse than my other holdings?"** One tap:
Strong UP · UP · No call · DOWN · Strong DOWN. Strong = one of his top 3 calls this morning (max 3).
The task copies them here and clears Notion. Never read by the committee. Not in the dataset export.
Rule written before any result: config/human_calls_prereg.json.

| Column | Meaning |
|---|---|
| call_id | `date\|ticker` |
| date | the London date of the call |
| ticker | as in config/holdings.csv |
| call | UP (better than the average holding over the next 5 trading days), DOWN (worse), or NO_CALL (looked and passed; never judged, counted as coverage). Blank Notion rows are not copied. |
| confidence | STRONG (one of the morning's top 3) or NORMAL; blank for NO_CALL. More than 3 STRONG in a morning = that morning's strong calls judged as normal |
| reason | not used from v2 (kept blank) |
| notion_edited_utc | Notion's last-edited time of the row: proves the call was made before 08:00 |
| status | ON_TIME (today, before 08:00 London), LATE (anything else: kept, never judged), MARKET_CLOSED |
| horizon_days | 5 (the headline; also judged at 20) |
| created_utc | when copied |

### HUMAN_REPORT (code, Saturdays after ENGINE_REPORT) — your calls vs the engines and the AI committee
Judging only. A call is right when the stock did better (UP) or worse (DOWN) than the average of all lab
holdings over the same window (OUTCOMES stock_return_pct, from the next open); level = nobody. 5 days
is the headline, 20 days extra. Rows come out 5-day first. The engines' call = house score top half UP / bottom half DOWN that day, on the
same stocks and days Armin called. Evidence counted in separate 5- or 20-day periods; verdict needs 6+.
**Fair test:** the engines' score is a ranking, and in a rising market even their bottom half mostly
goes up, so hit rates are not a fair contest. Verdicts for you / engines / you_vs_engines / agree use
"did the UP picks beat the DOWN picks" (cancels the market's move). you_vs_committee uses the
committee's own question, beating the S&P 500 (your UP = beat), where the CIO took a view.

| Column | Meaning |
|---|---|
| report_id | `date\|group\|horizon` |
| group | you_vs_engines (headline) · you · engines_same_calls · agree · disagree · decision_filter (the written-down rule: follow the engines only when you agree, sit out otherwise; vs engines alone; look only) · decision_filter_fresh (the same, only 1 Apr–30 Jun 2027 dates: the only result that can pass, needs 12+ weeks at 5 days) · you_strong · you_normal · you_vs_committee |
| n_calls / n_periods | judged calls / separate periods they cover |
| hit_rate_pct | % right (yours, except engines_same_calls) |
| compare_hit_rate_pct, compare_label | what it is compared with (coin flip 50%; engines' or committee's hit rate on the same calls) |
| edge_pct | hit_rate_pct − compare_hit_rate_pct (extra info) |
| up_minus_down_pct | average return of UP picks minus DOWN picks, per period |
| prob_real_pct | one-sided t-test over periods: % sure the verdict's measure is above 0 |
| verdict | beats the comparison (≥95%, 6+ periods) · worse than the comparison · no evidence yet |
| note | which measure the verdict uses, and why there is none yet |
| date, horizon_days, created_utc | as usual |

### RUN_LOG_V3 (code, every job)
| Column | Meaning |
|---|---|
| log_id | `date\|step` |
| date, step | daily, orders, news_reader, postmortem, pack (committee evidence pack: OK / PARTIAL = some section missing / FAILED; never changes the daily status) (and other recorded steps) |
| status | OK, PARTIAL or FAILED |
| detail | e.g. MARKET_CLOSED (US and/or London holiday); daily publication audit JSON can include the optional `event_calendar` object with check date, freshness, partial coverage, a 14-calendar-day window and source-linked upcoming events. Context only. The weekly postmortem receipt JSON reports current-live cohort rank reversals and CIO stance misses, with original row IDs, outcome dates and counts; no human calls or trading/account amounts. See [post-mortems](WEEKLY_POSTMORTEMS.md). |
| github_run_url | link to the run (dropped from exports) |
| created_utc | |

## The exported dataset

`python -m lab.export_dataset` (or the manual GitHub job "export-dataset") writes `dataset/` with one CSV per
tab above, plus `README.md`. Before export:
- every money amount and unit count is divided by the 4 Dec 2026 starting value and multiplied by 100,000, so
  books read "per $100,000" and the real account size is hidden; prices and percentages are unchanged;
- ETORO_SNAPSHOT and ETORO_TRADES are not exported (YOU trades appear only as scaled V3_ORDERS, V3_NAV and YOU_RECON rows);
- dollar figures inside the lab's own text (order reasons, notes, run log, decisions) are rescaled the same way;
- github_run_url, etoro_asof_utc and agent run ids are dropped;
- Bloomberg files are never exported (licence).
