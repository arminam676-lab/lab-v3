# Learning: is each engine really any good?

## 1. Back-test and calibration (`backtest.py`, `calibration.py`, `outcomes.py`)

Three engines give rough points (status RAW). The lab's rule is that the "chance of beating SPY"
stays empty until it's been tested. This is the test.

1. **Replay:** run the engines on past days (every 5th trading day by default). Each engine
   still only sees data up to the day before.
2. **What happened:** for every score, did the stock beat SPY over the next 20 trading days?
   Same definition as the quant engine, in US dollars. Empty until the 20 days are over.
3. **Calibrate:** learn "when this engine said X points, how often did the stock really beat SPY?"
   Each day only uses results already known before that day, so there's no hindsight.
4. **Grade:**
   - **Brier score:** 0 is perfect, 0.25 is a coin flip.
   - **Skill:** compares the engine with a lazy guess of "always say the past hit rate".
     Above 0 means the engine beats the lazy guess.
   - **AUC:** does a higher score really mean a better stock? 0.5 is chance.
   - **Verdict:** READY needs at least 250 checked rows AND skill above 0. Otherwise NOT READY,
     and the probability stays empty.

Run it on GitHub: **Actions → backtest → Run workflow** (choose start, end and engines).
Results come back as a download: `report.csv` (the verdicts), `reliability.csv`
("said 60-80%, really happened X%") and `scores.csv` (every row).

For each READY engine the back-test also saves `calibration/<engine>.json` in its download.
Read `report.csv` first. If you agree, copy that file into `config/calibration/` and commit it.
From then on the daily run uses it (see `config/calibration/README.md`). Nothing happens
automatically, on purpose.

Caveat: 20-day windows overlap from one replayed day to the next, so 1,000 rows are worth far
fewer independent results. That's why the bar is set high.

## 2. Attribution (`review.py` → `attribution`)

Where did the lab's result vs a comparison book come from? The comparison can be equal weights
in all holdings ("doing nothing") or your real eToro book.
- **Allocation:** being heavier in the right groups (e.g. sectors).
- **Selection:** picking the better stocks inside a group.
- **Interaction:** both at once.

## 3. Is the lab just copying the S&P 500? (`review.py` → `closet_check`)

This regresses the lab's daily returns on SPY's and reports:
- **beta:** how much the lab moves with the market.
- **alpha:** the extra return the market can't explain. A t-stat above ~2 means probably real, not luck.
- **R² and tracking error.**
- **copying_spy:** True means the lab adds nothing an index fund wouldn't.

Both checks use Joel Lewis's tested maths in `lab/toolkit/joellewis/`.
These two checks aren't in the daily run yet. They need the CIO's book (weights) first.
