"""Weekly engine report card: is each engine really helping, or is it luck?

  python -m lab.report_card --date YYYY-MM-DD      (Saturdays, .github/workflows/weekly-report.yml)

For every engine and the house score, over 5 and 20 trading days, separately for the back-test
and for live days, it asks four questions (the same checks as the alphalens factor tool):

1. DOES IT RANK STOCKS RIGHT? avg_ic = rank correlation between the scores and what really
   happened (+1 perfect, 0 no link, -1 backwards). top_minus_bottom_pct = how much the top third
   of scored stocks beat the bottom third, in % excess return vs the S&P 500.
2. IS IT STEADY OR ONE LUCKY STREAK? Days overlap, so results are grouped into separate 20-day
   (or 5-day) periods. n_periods = how many; pct_periods_positive = share that went the right way;
   ic_tstat = how many "standard errors" above zero the average is (about 2+ is notable).
3. HOW LONG DOES IT LAST? Compare the 5-day and 20-day rows.
4. IS IT REAL AFTER COUNTING THE TRIES? Checking many engines and horizons makes some look good
   by luck. prob_real_pct = the deflated Sharpe ratio (Bailey & Lopez de Prado 2014): the chance
   the result is real after allowing for n_trials comparisons, short samples and odd shapes.

Verdict: "helping" if prob_real_pct >= 95 with 6+ periods; "hurting" if the same test is 95%
sure it ranks backwards; otherwise "no evidence yet" (the note says why). This is judging only:
nothing here changes engine votes or the calibration. Live days in the locked holdout are
included, because judging them is exactly what the holdout is for.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from lab.schema import ENGINES

REPORT_COLUMNS = ["report_id", "date", "who", "source", "horizon_days", "n_periods", "n_days", "avg_ic",
                  "ic_tstat", "pct_periods_positive", "top_minus_bottom_pct", "prob_real_pct", "n_trials",
                  "verdict", "note", "created_utc"]
HORIZONS = (5, 20)
MIN_STOCKS = 5
MIN_PERIODS = 6
SURE = 0.95


def period_results(scores: list[dict], outs: list[dict], who: str, h: int) -> list[tuple[float, float]]:
    """[(ic, top_minus_bottom)] per separate h-day period, oldest first."""
    from lab.scoring import _excess
    from lab.validation import block_of
    ex = _excess(outs)
    by_day: dict[str, list[tuple[float, float]]] = {}
    for s in scores:
        if s["engine"] != who or s.get("status") not in ("OK", "RAW") or s.get("raw_score") in (None, ""):
            continue
        d = str(s["asof_date"])
        if (d, s["ticker"], h) in ex:
            by_day.setdefault(d, []).append((float(s["raw_score"]), ex[(d, s["ticker"], h)]))
    per_block: dict[int, list[tuple[float, float]]] = {}
    for d in sorted(by_day):
        pairs = by_day[d]
        if len(pairs) < MIN_STOCKS:
            continue
        a = pd.DataFrame(pairs, columns=["s", "y"])
        ic = a["s"].rank().corr(a["y"].rank())
        if np.isnan(ic):
            continue
        a = a.sort_values("s")
        k = max(1, len(a) // 3)
        spread = float(a["y"].iloc[-k:].mean() - a["y"].iloc[:k].mean())
        per_block.setdefault(block_of(d, h), []).append((float(ic), spread))
    return [(float(np.mean([x[0] for x in v])), float(np.mean([x[1] for x in v])))
            for _, v in sorted(per_block.items())]


def sharpe(x: np.ndarray) -> float | None:
    if len(x) < 3 or np.std(x, ddof=1) == 0:
        return None
    return float(np.mean(x) / np.std(x, ddof=1))


def deflated_sharpe(x: np.ndarray, n_trials: int, sr_spread: float) -> float | None:
    """Chance (0-1) the series' true Sharpe ratio is above what the best of n_trials pure-luck
    tries would show (Bailey & Lopez de Prado 2014, "The Deflated Sharpe Ratio")."""
    from scipy.stats import kurtosis, norm, skew
    sr = sharpe(x)
    if sr is None:
        return None
    n = max(1, n_trials)
    g = 0.5772156649                                   # Euler-Mascheroni constant
    sr0 = 0.0 if n == 1 else sr_spread * ((1 - g) * norm.ppf(1 - 1 / n) + g * norm.ppf(1 - 1 / (n * np.e)))
    t = len(x)
    sk, ku = float(skew(x)), float(kurtosis(x, fisher=False))
    denom = 1 - sk * sr + (ku - 1) / 4 * sr ** 2
    if denom <= 0 or not np.isfinite(denom):
        return None
    return float(norm.cdf((sr - sr0) * np.sqrt(t - 1) / np.sqrt(denom)))


def report(sources: dict[str, list[dict]], outs: list[dict], day: str, now: str, extra_trials: int = 0) -> list[dict]:
    """sources: {"backtest": score rows, "live": score rows}. extra_trials: other ideas tried
    elsewhere (e.g. the technician log), added to the count of comparisons."""
    cells = []
    for src, rows in sources.items():
        for who in ENGINES + ["house"]:
            for h in HORIZONS:
                res = period_results(rows, outs, who, h)
                n_days = len({str(s["asof_date"]) for s in rows if s["engine"] == who})
                cells.append((src, who, h, res, n_days))
    srs = [s for s in (sharpe(np.array([r[0] for r in c[3]])) for c in cells) if s is not None]
    n_trials = len(srs) + extra_trials
    spread = float(np.std(srs, ddof=1)) if len(srs) >= 2 else 0.0
    out = []
    for src, who, h, res, n_days in cells:
        ic = np.array([r[0] for r in res])
        n = len(ic)
        row = {"report_id": f"{day}|{who}|{src}|{h}", "date": day, "who": who, "source": src, "horizon_days": h,
               "n_periods": n, "n_days": n_days, "avg_ic": None, "ic_tstat": None, "pct_periods_positive": None,
               "top_minus_bottom_pct": None, "prob_real_pct": None, "n_trials": n_trials,
               "verdict": "no evidence yet", "note": "no matured results yet", "created_utc": now}
        if n:
            row["avg_ic"] = round(float(ic.mean()), 4)
            row["pct_periods_positive"] = round(100 * float((ic > 0).mean()), 1)
            row["top_minus_bottom_pct"] = round(float(np.mean([r[1] for r in res])), 3)
            if n >= 2 and ic.std(ddof=1) > 0:
                row["ic_tstat"] = round(float(ic.mean() / (ic.std(ddof=1) / np.sqrt(n))), 2)
            # floor: under pure luck a Sharpe measured on n periods varies by about 1/sqrt(n), so the
            # bar for "best of n_trials" never drops to 0 just because few cells have a Sharpe yet
            used = max(spread, 1 / np.sqrt(n))
            p_up = deflated_sharpe(ic, n_trials, used)
            p_down = deflated_sharpe(-ic, n_trials, used)
            if p_up is not None:
                row["prob_real_pct"] = round(100 * p_up, 1)
            if n < MIN_PERIODS:
                row["note"] = f"only {n} separate {h}-day periods; need {MIN_PERIODS}+ before any verdict"
            elif p_up is not None and p_up >= SURE:
                row["verdict"], row["note"] = "helping", f"{row['prob_real_pct']}% sure it is real after {n_trials} comparisons"
            elif p_down is not None and p_down >= SURE:
                row["verdict"], row["note"] = "hurting", "ranks stocks backwards, beyond what luck explains"
            else:
                row["note"] = (f"can't tell from luck yet: {row['prob_real_pct']}% sure it is real "
                               f"after {n_trials} comparisons (need {int(100 * SURE)}%)")
        out.append(row)
    return out


def run(day: str, client, now: str, extra_trials: int = 0) -> list[dict]:
    from lab.earnings_policy import current_scores
    from lab.run_books import read_tab
    from lab.run_learning import backtest_house, house_rows
    from lab.scoring import current_outcomes
    from lab.universe import load_holdings
    live = [dict(s, asof_date=str(s["asof_date"])) for s in read_tab(client, "ENGINE_SCORES")]
    live = current_scores(live, house_rows(read_tab(client, "CARDS")))
    bt = [dict(r, asof_date=str(r["asof_date"])) for r in read_tab(client, "BACKTEST_SCORES")]
    bt = current_scores(bt, backtest_house(bt, load_holdings(), now))
    outs = current_outcomes(read_tab(client, "OUTCOMES"))
    rows = report({"backtest": bt, "live": live}, outs, day, now, extra_trials)
    for row in rows:
        if row["who"] in ("fundamental", "house"):
            row["note"] += "; accounts-only policy; legacy scores excluded"
    return rows


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--date", required=True)
    p.add_argument("--extra-trials", type=int, default=0)
    a = p.parse_args(argv)
    from lab.sheet_writer import SheetsClient, write_rows
    client = SheetsClient()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    from lab.experiment_register import count_comparisons
    if a.extra_trials < 0:
        p.error("--extra-trials must not be negative")
    recorded = count_comparisons()
    print(f"External research comparisons recorded: {recorded} (known lower bound); additional manual: {a.extra_trials}")
    rows = run(a.date, client, now, recorded + a.extra_trials)
    write_rows("ENGINE_REPORT", REPORT_COLUMNS, rows, "report_id", client)
    for r in rows:
        if r["horizon_days"] == 20:
            print(f"{r['source']:<9} {r['who']:<12} periods={r['n_periods']:<3} ic={r['avg_ic']} "
                  f"real={r['prob_real_pct']}% -> {r['verdict']}: {r['note']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
