"""Scoring and learning (Lab v3 step 8): what actually happened, who was right, and new engine votes.

Plain words:
1. OUTCOMES: for every stock and scoring date, once 5 and 20 trading days have passed, its
   return minus the S&P 500's return over the same days (in US dollars), measured from the
   OPEN a trade made that morning would really get (next open), not the close before.
   Stored once, shared by every forecast made that day.
2. ENGINE TRACK RECORD: for each engine and each day, did its higher scores go with better
   outcomes? Measured by the rank correlation across that day's stocks (+1 perfect, 0 no link,
   -1 backwards). Days are first averaged inside their separate 20-day period, then periods
   are averaged: overlapping days are not separate evidence. The quant engine's probabilities
   also get a Brier score (0.25 = coin flip; lower is better).
3. DECISION TRACK RECORD: PM_A, PM_B and the CIO: how often their UP/DOWN calls were right
   (stock beat / lagged the S&P 500), and the average outcome when they said UP vs DOWN.
4. NEW ENGINE VOTES (weekly): vote = blend of the equal vote (25% each) and an evidence vote
   proportional to each engine's average correlation (0 if negative). The evidence part counts
   more as independent 20-day periods pile up: share = periods / (periods + 12). Results in
   the locked holdout (config/holdout.json) are for judging only and never move the votes.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from lab.ledger import last_close_usd
from lab.schema import ENGINES

HORIZONS = (5, 20)
MIN_STOCKS = 5

OUTCOME_COLUMNS = ["outcome_id", "date", "ticker", "horizon_days", "from_date", "to_date",
                   "stock_return_pct", "spy_return_pct", "excess_return_pct", "created_utc"]
TRACK_COLUMNS = ["track_id", "date", "who", "kind", "horizon_days", "n_days", "n_forecasts",
                 "avg_rank_corr", "hit_rate_pct", "brier", "avg_excess_up_pct", "avg_excess_down_pct",
                 "note", "created_utc"]
WEIGHT_COLUMNS = ["weights_id", "date", "quant", "fundamental", "macro", "news", "evidence_share",
                  "rule", "created_utc"]


OUTCOME_METHOD = "v2q1"   # v2 return convention, with validated price-bar inputs


def outcome_id(day: str, ticker: str, horizon: int) -> str:
    return f"{day}|{ticker}|{horizon}|{OUTCOME_METHOD}"


def current_outcomes(stored: list[dict]) -> list[dict]:
    """Only stored outcomes made with today's method (older-method rows stay in the tab as history)."""
    return [o for o in stored if str(o.get("outcome_id", "")).endswith(f"|{OUTCOME_METHOD}")]


def _first_open_usd(history, hold: dict, session: pd.Timestamp | None, cutoff: pd.Timestamp):
    """(price, date) a trade made on the scoring morning would get: the open of its fill session.
    Holdings with no open price (e.g. ETH, closes only) fall back to the last close before the
    decision, marked by from_date being that earlier day."""
    from lab.ledger import usd_bar
    from lab.data.history import quarantined
    df = history.get(hold.get("price_ticker", ""))
    if quarantined(df, session) or quarantined(df, cutoff):
        return None, ""  # never substitute a prior close for a known corrupt bar
    if session is not None and df is not None and "open" in df.columns:
        p = usd_bar(history, hold, session, "open")
        if p is not None and p > 0:
            return p, session.strftime("%Y-%m-%d")
        if session in df.index and pd.notna(df.loc[session, "open"]):
            # There was a reported open, but it could not be valued in USD
            # (e.g. a quarantined GBP/USD bar). Never use yesterday's close instead.
            return None, ""
    return last_close_usd(history, hold, cutoff)


def outcomes(history: dict[str, pd.DataFrame], holdings: list[dict], score_dates: dict[str, str],
             known: set[str], now: str) -> list[dict]:
    """New or revised matured outcomes. score_dates: {asof_date: data_cutoff}.
    known: stored outcomes as {outcome_id: row} (a plain set of ids = never revise).
    A row whose stock had no close on the planned last day ends early, with the S&P 500 cut to the
    same day; when the missing close turns up later the row is recomputed under the same id.

    Measured the way a trade would really go (rule 7 fills): from the OPEN of the first session
    of the stock's own market after the ~08:40 UTC decision (US: that day; London: next day),
    to the CLOSE `h` US sessions later counting the entry day. The S&P 500 is measured over the
    same US sessions, from its open. The overnight jump before the decision is no longer counted,
    because no trade could have caught it.
    """
    from lab.ledger import fill_session, usd_bar
    from lab.data.history import quarantined
    spy_hold = {"ticker": "SPY", "price_ticker": "SPY", "currency": "USD", "market": "US"}
    spy = history["SPY"]["close"]
    cal = spy.index
    out = []
    for day, cutoff in score_dates.items():
        c = pd.Timestamp(cutoff)
        if c not in cal:
            continue
        f_spy = fill_session(history, spy_hold, day)
        if f_spy is None or f_spy <= c or quarantined(history["SPY"], f_spy) or quarantined(history["SPY"], c):
            continue
        i = cal.get_loc(f_spy)
        s0 = usd_bar(history, spy_hold, f_spy, "open") if "open" in history["SPY"] else None
        s0, s0_day = (s0, f_spy) if s0 else (float(spy.loc[c]), c)
        if not np.isfinite(s0) or s0 <= 0:
            continue
        for h in HORIZONS:
            if i + h - 1 >= len(cal):
                continue
            end = cal[i + h - 1]
            end_s = end.strftime("%Y-%m-%d")
            for hold in holdings:
                oid = outcome_id(day, hold["ticker"], h)
                old = known.get(oid) if isinstance(known, dict) else ({} if oid in known else None)
                if old is not None and (not isinstance(known, dict) or str(old.get("to_date", "")) >= end_s):
                    continue                  # stored and complete
                hold_m = dict(hold, market=hold.get("market") or "US")
                p0, d0 = _first_open_usd(history, hold_m, fill_session(history, hold_m, day), c)
                if quarantined(history.get(hold.get("price_ticker", "")), end):
                    continue  # a known corrupt endpoint is not a holiday
                p1, d1 = last_close_usd(history, hold, end)
                if p0 is None or p1 is None or not np.isfinite(p0) or not np.isfinite(p1) or p0 <= 0 or p1 <= 0:
                    continue
                c_s = c.strftime("%Y-%m-%d")
                if d0 < c_s:                  # stale price: the stock did not trade near the decision
                    continue
                if d1 < d0 or (d0 == c_s and d1 == d0):   # window must cover at least one session
                    continue
                if old is not None and d1 <= str(old.get("to_date", "")):
                    continue                  # no newer price yet: keep the stored row
                # the S&P 500 is measured to the SAME last day as the stock (a missing stock close,
                # e.g. a London holiday, shortens both); the row is revised once the real end arrives
                spy_end = spy.loc[:pd.Timestamp(d1)]
                if not len(spy_end) or not np.isfinite(spy_end.iloc[-1]) or spy_end.iloc[-1] <= 0:
                    continue
                spy_r = float(spy_end.iloc[-1] / s0 - 1)
                r = p1 / p0 - 1
                out.append({"outcome_id": oid, "date": day, "ticker": hold["ticker"], "horizon_days": h,
                            "from_date": d0, "to_date": d1, "stock_return_pct": round(100 * r, 3),
                            "spy_return_pct": round(100 * spy_r, 3),
                            "excess_return_pct": round(100 * (r - spy_r), 3), "created_utc": now})
    return out


def _excess(outs: list[dict]) -> dict[tuple[str, str, int], float]:
    return {(o["date"], o["ticker"], int(o["horizon_days"])): float(o["excess_return_pct"]) for o in outs}


def engine_track(scores: list[dict], outs: list[dict], day: str, now: str, source: str = "live") -> list[dict]:
    """Track record per engine and horizon. Each day's rank correlation is first averaged inside
    its non-overlapping horizon-day period, then the periods are averaged, so a run of
    overlapping days counts as the one period it really is. n_blocks = independent periods
    (kept in memory for the engine votes and written into the note)."""
    from lab.validation import block_of
    ex = _excess(outs)
    rows = []
    for e in ENGINES + ["house"]:
        mine = [s for s in scores if s["engine"] == e and s["status"] in ("OK", "RAW")
                and s.get("raw_score") not in (None, "")]
        by_day: dict[str, list[dict]] = {}
        for s in mine:
            by_day.setdefault(str(s["asof_date"]), []).append(s)
        for h in HORIZONS:
            per_block: dict[int, list[float]] = {}
            briers, n, n_days = [], 0, 0
            for d in sorted(by_day):
                todays = [s for s in by_day[d] if (d, s["ticker"], h) in ex]
                pairs = [(float(s["raw_score"]), ex[(d, s["ticker"], h)]) for s in todays]
                if len(pairs) >= MIN_STOCKS:
                    a = pd.DataFrame(pairs, columns=["s", "y"])
                    rc = a["s"].rank().corr(a["y"].rank())
                    if not np.isnan(rc):
                        per_block.setdefault(block_of(d, h), []).append(rc)
                        n_days += 1
                n += len(pairs)
                for s in todays if h == CAL_HORIZON else []:     # a 20-day chance is judged at 20 days only
                    if s.get("prob_beat_spy_20d") not in (None, ""):
                        p = float(s["prob_beat_spy_20d"]) / 100
                        briers.append((p - (1.0 if ex[(d, s["ticker"], h)] > 0 else 0.0)) ** 2)
            blocks = [float(np.mean(v)) for v in per_block.values()]
            note = (f"{n_days} overlapping days = about {len(blocks)} independent {h}-day periods; "
                    f"the average counts each period once" if blocks else "no matured forecasts yet")
            rows.append({"track_id": f"{day}|{e}|{h}|{source}", "date": day, "who": e, "kind": f"engine_{source}",
                         "horizon_days": h, "n_days": n_days, "n_forecasts": n,
                         "avg_rank_corr": round(float(np.mean(blocks)), 4) if blocks else None,
                         "hit_rate_pct": None, "brier": round(float(np.mean(briers)), 4) if briers else None,
                         "avg_excess_up_pct": None, "avg_excess_down_pct": None,
                         "note": note, "created_utc": now, "n_blocks": len(blocks)})
    return rows


def decision_track(decisions: list[dict], outs: list[dict], day: str, now: str) -> list[dict]:
    ex = _excess(outs)
    rows = []
    for who in ("PM_A", "PM_B", "CIO"):
        for h in HORIZONS:
            ups, downs = [], []
            for d in decisions:
                if d.get("role") != who or d.get("stance") not in ("UP", "DOWN"):
                    continue
                k = (str(d["decision_date"]), d["ticker"], h)
                if k in ex:
                    (ups if d["stance"] == "UP" else downs).append(ex[k])
            n = len(ups) + len(downs)
            hits = sum(1 for x in ups if x > 0) + sum(1 for x in downs if x < 0)
            rows.append({"track_id": f"{day}|{who}|{h}|live", "date": day, "who": who, "kind": "decision",
                         "horizon_days": h, "n_days": None, "n_forecasts": n, "avg_rank_corr": None,
                         "hit_rate_pct": round(100 * hits / n, 1) if n else None, "brier": None,
                         "avg_excess_up_pct": round(float(np.mean(ups)), 3) if ups else None,
                         "avg_excess_down_pct": round(float(np.mean(downs)), 3) if downs else None,
                         "note": "small sample" if n < 30 else "", "created_utc": now})
    return rows


BACKTEST_DAY_WEIGHT = 0.5   # a back-test period counts half as much as a live period
PRIOR_BLOCKS = 12           # independent 20-day periods (about a year) before evidence and equal votes count the same


def _blocks(r: dict, horizon: int) -> float:
    """Independent periods behind a track row (rows read back from the Sheet lack n_blocks:
    assume consecutive days, i.e. n_days / horizon)."""
    if r.get("n_blocks") not in (None, ""):
        return float(r["n_blocks"])
    return int(r.get("n_days") or 0) / horizon


def new_weights(track: list[dict], day: str, now: str, horizon: int = 20) -> dict:
    """Engine votes from live and back-test track records, counted in independent periods.

    Overlapping days are not separate evidence: 60 daily results on 20-day windows are about
    3 periods. Back-test periods count half. s = periods / (periods + 12): a year of separate
    periods before the evidence counts as much as the equal vote.
    """
    eff, corr = {}, {}
    for e in ENGINES:
        parts = []
        for r in track:
            if r["who"] != e or int(r["horizon_days"]) != horizon or not str(r["kind"]).startswith("engine"):
                continue
            b = _blocks(r, horizon)
            if b and r["avg_rank_corr"] not in (None, ""):
                w = BACKTEST_DAY_WEIGHT if r["kind"] == "engine_backtest" else 1.0
                parts.append((w * b, float(r["avg_rank_corr"])))
        d = sum(p[0] for p in parts)
        eff[e] = d
        corr[e] = sum(p[0] * p[1] for p in parts) / d if d else 0.0
    periods = max(eff.values() or [0])
    share = periods / (periods + PRIOR_BLOCKS)
    ev = {e: max(0.0, corr[e]) for e in ENGINES}
    total = sum(ev.values())
    ev = {e: v / total for e, v in ev.items()} if total > 0 else {e: 0.25 for e in ENGINES}
    w = {e: round((1 - share) * 0.25 + share * ev[e], 4) for e in ENGINES}
    return {"weights_id": day, "date": day, **w, "evidence_share": round(share, 3),
            "rule": "vote = (1-s) x 25% + s x evidence vote; evidence vote ~ max(0, avg 20-day rank corr per "
                    "independent 20-day period); back-test periods count half; locked-holdout days excluded; "
                    f"s = periods/(periods+{PRIOR_BLOCKS})", "created_utc": now}


CALIBRATION_COLUMNS = ["calibration_id", "date", "intercept", "slope", "n_fit", "n_test", "brier_test",
                       "brier_test_coinflip", "usable", "created_utc", "brier_test_baserate"]
MIN_CALIBRATION = 300
CAL_HORIZON = 20
MIN_FIT_PERIODS = 3         # independent 20-day periods before the first test period
MIN_TEST_PERIODS = 12       # independent 20-day test periods before a % may be shown


def calibration_folds(dates: list[str]) -> list[tuple[set[str], set[str]]]:
    """Walk-forward folds: each separate 20-day period after the first 3 is a test period,
    fitted only on dates ending at least 20 + 5 trading days before it starts."""
    from lab.validation import EMBARGO_DAYS, block_of, day_number
    uniq = sorted(set(dates))
    blocks = sorted({block_of(d, CAL_HORIZON) for d in uniq})
    gap = CAL_HORIZON + EMBARGO_DAYS
    folds = []
    for b in blocks[MIN_FIT_PERIODS:]:
        test = {d for d in uniq if block_of(d, CAL_HORIZON) == b}
        start = min(day_number(d) for d in test)
        fit = {d for d in uniq if day_number(d) <= start - gap - 1}
        folds.append((fit, test))
    return folds


def calibrate(house: list[dict], outs: list[dict], day: str, now: str) -> dict | None:
    """Fit chance(beat S&P over 20 days) = 1 / (1 + exp(-(a + b x))), x = (house score - 50) / 50.

    Tested honestly, walk-forward: the dates are cut into separate 20-day periods; each period
    is predicted by a fit on dates that ended at least 20 + 5 trading days before it (purge +
    embargo, so no fitting answer overlaps a test answer). Usable only if, over at least 12 such
    test periods, the test Brier beats both always saying 50% and always saying the usual win rate
    (the share of wins in the data each fold was fitted on). Callers must leave out the locked
    holdout (lab.validation.tuning_rows). A mild penalty (C=1) keeps the slope modest.
    n_fit = points in the final fit; n_test = points predicted out of sample.
    """
    from sklearn.linear_model import LogisticRegression

    from lab.validation import block_of

    ex = _excess(outs)
    pts = sorted((r["asof_date"], (float(r["raw_score"]) - 50) / 50,
                  1 if ex[(r["asof_date"], r["ticker"], CAL_HORIZON)] > 0 else 0)
                 for r in house if r.get("raw_score") not in (None, "")
                 and (r["asof_date"], r["ticker"], CAL_HORIZON) in ex)
    if len(pts) < MIN_CALIBRATION or len({p[2] for p in pts}) < 2:
        return None
    preds, base, test = [], [], []
    for fit_dates, test_dates in calibration_folds([p[0] for p in pts]):
        fit = [p for p in pts if p[0] in fit_dates]
        in_b = [p for p in pts if p[0] in test_dates]
        if len(fit) < 50 or len({p[2] for p in fit}) < 2:
            continue
        m = LogisticRegression(C=1.0).fit([[p[1]] for p in fit], [p[2] for p in fit])
        preds += list(m.predict_proba([[p[1]] for p in in_b])[:, 1])
        rate = float(np.mean([p[2] for p in fit]))       # "always say the usual win rate", known at the time
        base += [rate] * len(in_b)
        test += in_b
    if not test:
        return None
    n_periods = len({block_of(p[0], CAL_HORIZON) for p in test})
    brier = float(np.mean([(q - p[2]) ** 2 for q, p in zip(preds, test)]))
    coin = float(np.mean([(0.5 - p[2]) ** 2 for p in test]))
    base_brier = float(np.mean([(q - p[2]) ** 2 for q, p in zip(base, test)]))
    if brier >= coin:
        usable = "NO"
    elif brier >= base_brier:
        usable = "NO: no better than always saying the usual win rate"
    elif n_periods < MIN_TEST_PERIODS:
        usable = f"NO: only {n_periods} of {MIN_TEST_PERIODS} test periods so far"
    else:
        usable = "YES"
    final = LogisticRegression(C=1.0).fit([[p[1]] for p in pts], [p[2] for p in pts])   # refit on all for use
    return {"calibration_id": day, "date": day, "intercept": round(float(final.intercept_[0]), 5),
            "slope": round(float(final.coef_[0][0]), 5), "n_fit": len(pts), "n_test": len(test),
            "brier_test": round(brier, 5), "brier_test_coinflip": round(coin, 5),
            "usable": usable, "created_utc": now, "brier_test_baserate": round(base_brier, 5)}


def house_probability(house_score, cal: dict | None) -> float | None:
    if cal is None or house_score in (None, "") or str(cal.get("usable")) != "YES":
        return None
    x = (float(house_score) - 50) / 50
    return round(100 / (1 + np.exp(-(float(cal["intercept"]) + float(cal["slope"]) * x))), 1)
