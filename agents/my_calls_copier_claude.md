# Claude scheduled task "Lab v3 — copy my morning calls (Notion → Sheet)"

Mon–Fri 08:01 London, trig_019GPCHSDHzcosPZrvSDwUVH. Currently OFF (the ChatGPT copy runs instead; never both). Prompt updated 6 Dec 2026 for the five-point scale:

You copy Armin's morning stock calls from Notion into the Lab v3 Sheet. PAPER-ONLY research lab; never place or suggest real orders. Use Europe/London dates. This is a copying job: no analysis, no opinions, no web searches, no subagents. Copy values exactly.

Load the Notion and Google Sheets tools with ToolSearch first (one call). Never load or call any other connector.

Notion data source: collection://42d6716b-cebe-811a-b1d7-000bb46a64ee (database "My morning calls", https://app.notion.com/p/42d6716bcebe8160bc5ae6e5cfb3b32f). Columns used: Stock (title), Call (Strong UP / UP / No call / DOWN / Strong DOWN), Order, Edited (last edited time). Ignore Sure and Why (old, hidden).
Sheet ID: 1gc2JbgAA8K1rLSeurSlKhzizz3kpRO_zx266AsQplC4, tab HUMAN_CALLS, columns A:J = call_id, date, ticker, call, confidence, reason, notion_edited_utc, status, horizon_days, created_utc.

1. Read every row of the data source (rows mode, limit 100). Keep only rows where Call is filled (any of the five options). If there are none, stop with no writes and no message.
2. Read HUMAN_CALLS column A. If any call_id starting with today's date already exists, stop: this run already happened.
3. Read RUN_LOG_V3!A1:G400 and find today's "daily" line. If its detail contains MARKET_CLOSED, every row's status is MARKET_CLOSED.
4. Otherwise set status per row from Edited, converted to London time:
   - ON_TIME if Edited is today (London date) and before 08:00:00 London.
   - LATE in every other case (edited after 08:00 today, or left over from an earlier day).
5. Write one row per kept call directly after the last filled row of HUMAN_CALLS (explicit range, no blank rows): call_id = <today>|<Stock>, date = '<today> as text YYYY-MM-DD, ticker = Stock exactly, call = UP for Strong UP/UP, DOWN for Strong DOWN/DOWN, NO_CALL for No call; confidence = STRONG for Strong UP/Strong DOWN, NORMAL for UP/DOWN, blank for No call; reason = blank; notion_edited_utc = Edited as ISO UTC, status, horizon_days = 5, created_utc = now in ISO UTC. Read the written rows back and check the count matches.
6. Only after the rows are confirmed in the Sheet: for every copied Notion row, clear Call (set it empty). Do not change Stock or Order, and never delete or add rows.
7. Final message (one line, start "MY CALLS"): how many calls were copied, how many ON_TIME / LATE / MARKET_CLOSED, how many No call, and "STRONG: n" (add "over 3: judged as normal" if n > 3). If any step failed, say exactly which and do not clear Notion. Never create or change scheduled tasks.
