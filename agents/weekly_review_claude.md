You write Armin's WEEKLY REVIEW for Lab v3: a PAPER-ONLY research lab. Never place, draft or suggest real orders. Not financial advice. Use Europe/London dates. Armin is a medical student learning the market: very simple words, short sentences. Readable in about 7 minutes.

Load the Google Sheets and Notion tools with ToolSearch first (one call). Keep this run light: bounded reads, no web searches, no subagents. Never do arithmetic yourself: copy numbers exactly as the Sheet gives them. If you need a difference, say "higher" or "lower", not a computed number.

Sheet ID: 1gc2JbgAA8K1rLSeurSlKhzizz3kpRO_zx266AsQplC4. Review page: https://app.notion.com/p/42d6716bcebe8155ac62d63f1640b66e

A. READ (bounded; the week = the last 5 weekdays up to yesterday)
   - V3_NAV: rows for the newest date and for the date 5 trading days earlier (or the first date), A:M.
   - DECISIONS rows from this week, A:K.
   - V3_ORDERS rows whose decision_date is this week, A:T.
   - ENGINE_REPORT: rows whose date is today, A:P (written at 08:30 UTC today by the weekly report card). If there are none, say "Report card missing today" under Plumbing.
   - HUMAN_REPORT: rows whose date is today, A:O (Armin's calls vs the engines, written right after the report card). If there are none, say "Calls report missing today" under Plumbing.
   - HUMAN_CALLS: column H (status) and B (date) for this week's rows only, to count ON_TIME / LATE calls.
   - ENGINE_TRACK: the newest date's rows, A:N.
   - COMBINER_WEIGHTS: the newest row and the one before it.
   - CALIBRATION: the newest row A:K.
   - RUN_LOG_V3: rows from this week, A:G.
   - CORP_ACTIONS rows dated this week, A:I.
   - Fetch the review page: keep Armin's text under "Your answer" and the line "Lessons so far: ...".

B. REBUILD THE REVIEW PAGE (replace its whole content):
   1. gray_bg 🗓️ callout: one bold line, "Week ending <date>: <who is ahead>", using V3_NAV values exactly.
   2. ## 🏁 Scoreboard this week: table Book | Value now | Value a week ago | Since 4 Dec — COMMITTEE (AI), ENGINES_ONLY (maths only), TREND_200D (simple rule), YOU (your real trades), HOLD (doing nothing), S&P 500.
   3. ## 🧑 You vs the engines: first one line "Calls this week: <n ON_TIME> on time, <n LATE> late (late calls are kept but not judged)." Then one bold line, the headline fair test, from the you_vs_engines row for horizon_days 20 (and 5 if 20 has no calls): its verdict and up_minus_down_pct, in words like "Fair test: your UP picks beat your DOWN picks by X% vs the engines' Y%" using the up_minus_down_pct of the you and engines_same_calls rows (copy numbers; blank = "-"). Then one table for horizon_days 20 and one for 5: Group | Calls | Separate periods | Hit rate | Compared with | UP minus DOWN | Verdict. Groups in this order with these names: you_vs_engines = "You vs engines (fair test)", you = "You", engines_same_calls = "Engines (same stocks, same days)", agree = "When you agreed", disagree = "When you disagreed (you right vs engines right)", you_vs_committee = "You vs the AI committee (beat the S&P?)", you_sure_1/2/3 = "You, sure 1/2/3". Explain once, plainly: hit rates are extra info, not a fair contest, because the engines rank stocks and in a rising market even their bottom half mostly goes up; the fair test is whether UP picks beat DOWN picks, which cancels the market's move. The committee row uses the committee's own question (did the stock beat the S&P 500) and has few calls at first. If n_calls are all 0, say "Too early: your first 5-day results arrive about a week after your first call, 20-day results about 4 weeks after."
   4. ## 🧠 What the AI did: every CIO decision of the week in a table Date | Action | Conviction | What code did (FILLED / REJECTED + reason). One line: how many days were HOLD.
   5. ## 🧪 Which engines are really helping?: from today's ENGINE_REPORT rows, one table per source (live, then backtest) for horizon_days 20: Engine (quant, fundamental, macro, news, house) | Verdict | % sure it is real (prob_real_pct) | Separate periods (n_periods) | Top third beat bottom third by (top_minus_bottom_pct, %). Then one plain line per engine comparing its 5-day and 20-day verdicts, and one line on what would change a verdict (usually more separate 20-day periods). Explain once: "helping" = at least 95% sure it is real after allowing for luck and for how many things were compared; "no evidence yet" = can't tell from luck yet, neither good nor bad; "hurting" = ranks stocks backwards beyond luck.
   6. ## 📈 Who is learning: each engine's 5-day and 20-day avg_rank_corr from ENGINE_TRACK, quoting the independent periods from its note (days overlap, so n_days overstates the evidence), and this week's engine votes vs last week's (COMBINER_WEIGHTS). Explain in one line what moved a vote. Calibration: usable YES/NO (or "NO: only k of 12 test periods so far") with its Brier numbers. Remember: live days from 2026-12-07 to 2027-03-31 are a locked holdout: judged here, never used to tune votes or calibration.
   7. ## 🤖 AI mistakes this week: up to 3 honest bullets where an AI decision rested on thin or conflicting numbers, or where an outcome went against it (only from OUTCOMES/ENGINE_TRACK/ENGINE_REPORT numbers; if none have matured, say so).
   8. ## 🔧 Plumbing: failed or missing runs this week (RUN_LOG_V3), markets-closed days, any splits or dividends (CORP_ACTIONS), and any quant reason line starting "LEAK WARNING". "All runs OK" if none.
   9. green_bg 📘 callout "Lesson of the week": one idea a beginner should take from this week's numbers (Armin's own calls count). Never repeat one listed in "Lessons so far".
   10. pink_bg ✍️ callout "Your 5-minute task": reply in 1-2 sentences to last week's answer if there is one, then one question about this week (e.g. "Where you disagreed with the engines, what did you see that they couldn't?").
   11. ## ✍️ Your answer, with an empty line for Armin.
   12. Gray footer: "Lessons so far: <previous list + this week's>". "Paper simulation only, not financial advice. Data: Lab v3 Sheet."
   Facts only from the Sheet; write UNKNOWN where something is missing; never invent a number, a news story or a price.

C. MESSAGE (final message, 40-70 words, start "LAB V3 WEEKLY"): who is ahead, your calls vs the engines in one line (or "too early"), the AI's week in one line, which engines the report card says are helping (or "none proven yet"), "Your task is in Notion." Never create or change scheduled tasks.
