"""Scoring and learning (Lab v3 step 8): what actually happened, who was right, and new engine votes.

Plain words:
1. OUTCOMES: for every stock and scoring date, once 5 and 20 trading days have passed, its
   return minus the S&P 500's return over the same days (in US dollars), from the close the
   engines last saw (data_cutoff). Stored once, shared by every forecast made that day.
2. ENGINE TRACK RECORD: for each engine and each day, did its higher scores go with better
   outcomes? Measured by the rank correlation across that day's stocks (+1 perfect, 0 no link,
   -1 backwards). The record = the average over days, with the number of days. The quant
   engine's probabilities also get a Brier score (0.25 = coin flip; lower is better).
3. DECISION TRACK RECORD: PM_A, PM_B and the CIO: how often their UP/DOWN calls were right
   (stock beat / lagged the S&P 500), and the average outcome when they said UP vs DOWN.
4. NEW ENGINE VOTES (weekly): vote = blend of the equal vote (25% each) and an evidence vote
   proportional to each engine's average correlation (0 if negative). The evidence part counts
   more as days pile up: share = days / (days + 60). After 60 scored days evidence and the
   equal vote count the same; a lucky week moves the votes very little.
Overlapping 20-day windows make neighbouring days similar, so the number of days overstates
how much independent evidence there is. Every row says so.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from lab.ledger import last_close_usd
from lab.schema import ENGINES

HORIZONS = (5, 20)
PRIOR_DAYS = 60
MIN_STOCKS = 5

OUTCOME_COLUMNS = ["outcome_id", "date", "ticker", "horizon_days", "from_date", "to_date",
                   "stock_return_pct", "spy_return_pct", "excess_return_pct", "created_utc"]
TRACK_COLUMNS = ["track_id", "date", "who", "kind", "horizon_days", "n_days", "n_forecasts",
                 "avg_rank_corr", "hit_rate_pct", "brier", "avg_excess_up_pct", "avg_excess_down_pct",
                 "note", "created_utc"]
WEIGHT_COLUMNS = ["weights_id", "date", "quant", "fundamental", "macro", "news", "evidence_share",
                  "rule", "created_utc"]


def outcomes(history: dict[str, pd.DataFrame], holdings: list[dict], score_dates: dict[str, str],
             known: set[str], now: str) -> list[dict]:
    """New matured outcomes. score_dates: {asof_date: data_cutoff}. known: outcome_ids already stored."""
    spy = history["SPY"]["close"]
    cal = spy.index
    out = []
    for day, cutoff in score_dates.items():
        c = pd.Timestamp(cutoff)
        if c not in cal:
            continue
        i = cal.get_loc(c)
        for h in HORIZONS:
            if i + h >= len(cal):
                continue
            end = cal[i + h]
            spy_r = float(spy.iloc[i + h] / spy.iloc[i] - 1)
            for hold in holdings:
                oid = f"{day}|{hold['ticker']}|{h}"
                if oid in known:
                    continue
                p0, d0 = last_close_usd(history, hold, c)
                p1, d1 = last_close_usd(history, hold, end)
                if p0 is None or p1 is None or d0 != c.strftime("%Y-%m-%d") or d1 <= d0:
                    continue
                r = p1 / p0 - 1
                out.append({"outcome_id": oid, "date": day, "ticker": hold["ticker"], "horizon_days": h,
                            "from_date": d0, "to_date": d1, "stock_return_pct": round(100 * r, 3),
                            "spy_return_pct": round(100 * spy_r, 3),
                            "excess_return_pct": round(100 * (r - spy_r), 3), "created_utc": now})
    return out


def _excess(outs: list[dict]) -> dict[tuple[str, str, int], float]:
    return {(o["date"], o["ticker"], int(o["horizon_days"])): float(o["excess_return_pct"]) for o in outs}


def engine_track(scores: list[dict], outs: list[dict], day: str, now: str, source: str = "live") -> list[dict]:
    ex = _excess(outs)
    rows = []
    for e in ENGINES + ["house"]:
        for h in HORIZONS:
            per_day, briers, n = [], [], 0
            mine = [s for s in scores if s["engine"] == e and s["status"] in ("OK", "RAW")
                    and s.get("raw_score") not in (None, "")]
            for d in sorted({s["asof_date"] for s in mine}):
                pairs = [(float(s["raw_score"]), ex[(d, s["ticker"], h)]) for s in mine
                         if s["asof_date"] == d and (d, s["ticker"], h) in ex]
                if len(pairs) >= MIN_STOCKS:
                    a = pd.DataFrame(pairs, columns=["s", "y"])
                    rc = a["s"].rank().corr(a["y"].rank())
                    if not np.isnan(rc):
                        per_day.append(rc)
                n += len(pairs)
                for s in mine:
                    if s["asof_date"] == d and s.get("prob_beat_spy_20d") not in (None, "") and (d, s["ticker"], h) in ex:
                        p = float(s["prob_beat_spy_20d"]) / 100
                        briers.append((p - (1.0 if ex[(d, s["ticker"], h)] > 0 else 0.0)) ** 2)
            rows.append({"track_id": f"{day}|{e}|{h}|{source}", "date": day, "who": e, "kind": f"engine_{source}",
                         "horizon_days": h, "n_days": len(per_day), "n_forecasts": n,
                         "avg_rank_corr": round(float(np.mean(per_day)), 4) if per_day else None,
                         "hit_rate_pct": None, "brier": round(float(np.mean(briers)), 4) if briers else None,
                         "avg_excess_up_pct": None, "avg_excess_down_pct": None,
                         "note": "days overlap, so real evidence is smaller than n_days" if per_day else "no matured forecasts yet",
                         "created_utc": now})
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


BACKTEST_DAY_WEIGHT = 0.5   # a back-test day counts half as much as a live day


def new_weights(track: list[dict], day: str, now: str, horizon: int = 20) -> dict:
    """Engine votes from live and back-test track records (back-test days count half)."""
    days_eff, corr = {}, {}
    for e in ENGINES:
        parts = []
        for r in track:
            if r["who"] != e or int(r["horizon_days"]) != horizon or not str(r["kind"]).startswith("engine"):
                continue
            n = int(r["n_days"] or 0)
            if n and r["avg_rank_corr"] not in (None, ""):
                w = BACKTEST_DAY_WEIGHT if r["kind"] == "engine_backtest" else 1.0
                parts.append((w * n, float(r["avg_rank_corr"])))
        d = sum(p[0] for p in parts)
        days_eff[e] = d
        corr[e] = sum(p[0] * p[1] for p in parts) / d if d else 0.0
    days = max(days_eff.values() or [0])
    share = days / (days + PRIOR_DAYS)
    ev = {e: max(0.0, corr[e]) for e in ENGINES}
    total = sum(ev.values())
    ev = {e: v / total for e, v in ev.items()} if total > 0 else {e: 0.25 for e in ENGINES}
    w = {e: round((1 - share) * 0.25 + share * ev[e], 4) for e in ENGINES}
    return {"weights_id": day, "date": day, **w, "evidence_share": round(share, 3),
            "rule": "vote = (1-s) x 25% + s x evidence vote; evidence vote ~ max(0, avg 20-day rank corr), "
                    f"back-test days count half; s = days/(days+{PRIOR_DAYS})", "created_utc": now}


CALIBRATION_COLUMNS = ["calibration_id", "date", "intercept", "slope", "n_fit", "n_test", "brier_test",
                       "brier_test_coinflip", "usable", "created_utc"]
MIN_CALIBRATION = 300


def calibrate(house: list[dict], outs: list[dict], day: str, now: str) -> dict | None:
    """Fit chance(beat S&P over 20 days) = 1 / (1 + exp(-(a + b x))), x = (house score - 50) / 50.

    Fitted on the older 70% of dates and tested on the newest 30%: usable only if the test Brier
    beats always saying 50%. A mild penalty (C=1) keeps the slope modest on small samples.
    """
    from sklearn.linear_model import LogisticRegression

    ex = _excess(outs)
    pts = sorted((r["asof_date"], (float(r["raw_score"]) - 50) / 50, 1 if ex[(r["asof_date"], r["ticker"], 20)] > 0 else 0)
                 for r in house if r.get("raw_score") not in (None, "") and (r["asof_date"], r["ticker"], 20) in ex)
    if len(pts) < MIN_CALIBRATION:
        return None
    dates = sorted({p[0] for p in pts})
    cut = dates[int(len(dates) * 0.7)]
    fit = [p for p in pts if p[0] < cut]
    test = [p for p in pts if p[0] >= cut]
    if len({p[2] for p in fit}) < 2 or not test:
        return None
    m = LogisticRegression(C=1.0).fit([[p[1]] for p in fit], [p[2] for p in fit])
    prob = m.predict_proba([[p[1]] for p in test])[:, 1]
    brier = float(np.mean([(q - p[2]) ** 2 for q, p in zip(prob, test)]))
    coin = float(np.mean([(0.5 - p[2]) ** 2 for p in test]))
    final = LogisticRegression(C=1.0).fit([[p[1]] for p in pts], [p[2] for p in pts])   # refit on all for use
    return {"calibration_id": day, "date": day, "intercept": round(float(final.intercept_[0]), 5),
            "slope": round(float(final.coef_[0][0]), 5), "n_fit": len(fit), "n_test": len(test),
            "brier_test": round(brier, 5), "brier_test_coinflip": round(coin, 5),
            "usable": "YES" if brier < coin else "NO", "created_utc": now}


def house_probability(house_score, cal: dict | None) -> float | None:
    if cal is None or house_score in (None, "") or str(cal.get("usable")) != "YES":
        return None
    x = (float(house_score) - 50) / 50
    return round(100 / (1 + np.exp(-(float(cal["intercept"]) + float(cal["slope"]) * x))), 1)
