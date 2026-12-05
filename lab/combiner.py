"""Combiner v0.1: turn the four engines' scores into one card per stock.

Plain words:
1. The engines speak different "languages" (quant gives a probability, the others give points),
   so each engine's scores are first turned into a rank among today's holdings: 0 = this
   engine likes it least, 100 = most, 50 = middle.
2. House score = weighted average of those ranks. Weights live in config/combiner_weights.json.
   They start equal (each engine 25%) because no engine has a track record yet; the learning
   step changes them once back-testing shows which engines are right.
3. The card also says how many engines are above the middle, how much they disagree, the
   engine with the strongest opinion and its reason, the quant engine's probability, and a
   risk level from the last 20 days of price swings.
house_prob_beat_spy_20d turns the core score (plain average of the quant, fundamental and macro
ranks: the recipe the back-test can rebuild) into a chance of beating the S&P 500 over 20 days,
using the newest CALIBRATION row, but only when that calibration beat a coin flip on held-out data.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from lab.schema import ENGINES

VERSION = "0.1.0"
WEIGHTS_FILE = Path(__file__).resolve().parent.parent / "config" / "combiner_weights.json"
RISK_BANDS = (25.0, 45.0)   # annualised volatility %: below = low, between = medium, above = high

CARD_COLUMNS = [
    "card_id", "asof_date", "ticker", "house_score", "engines_with_score", "engines_above_middle",
    "disagreement", "strongest_engine", "strongest_reason", "quant_prob_beat_spy_20d",
    "quant_rank", "fundamental_rank", "macro_rank", "news_rank",
    "vol_20d_pct", "risk_level", "weights", "combiner_version", "run_id", "created_utc",
    "house_prob_beat_spy_20d",
]


def load_weights(path: Path = WEIGHTS_FILE) -> dict[str, float]:
    return json.loads(path.read_text())["weights"]


def engine_ranks(rows: list[dict]) -> dict[str, dict[str, float]]:
    """{engine: {ticker: rank 0-100}} using each engine's raw_score among scored holdings."""
    out: dict[str, dict[str, float]] = {}
    for e in ENGINES:
        scored = [(float(r["raw_score"]), r["ticker"]) for r in rows
                  if r["engine"] == e and r["status"] in ("OK", "RAW") and r["raw_score"] not in (None, "")]
        if len(scored) < 3:
            continue
        s = pd.Series({t: v for v, t in scored})
        out[e] = (100 * (s.rank(method="average") - 1) / (len(s) - 1)).round(1).to_dict()
    return out


def volatility_20d(history: dict[str, pd.DataFrame] | None, holding: dict, cutoff: str) -> float | None:
    if not history:
        return None
    df = history.get(holding.get("price_ticker", ""))
    if df is None:
        return None
    close = df["close"].loc[:pd.Timestamp(cutoff)].tail(21)
    if len(close) < 21 or not np.isfinite(close).all() or not (close > 0).all():
        return None
    return round(float(close.pct_change(fill_method=None).dropna().std() * np.sqrt(252) * 100), 1)


CORE_ENGINES = ("quant", "fundamental", "macro")


def core_score(card: dict) -> float | None:
    """Plain average of the quant, fundamental and macro ranks on a card (no news, equal votes):
    the score the calibration is learned on, in the back-test and live alike."""
    vals = [float(card[f"{e}_rank"]) for e in CORE_ENGINES if card.get(f"{e}_rank") not in (None, "")]
    return round(sum(vals) / len(vals), 1) if vals else None


def build_cards(rows: list[dict], holdings: list[dict], asof_date: str, run_id: str, created_utc: str,
                history: dict[str, pd.DataFrame] | None = None, weights: dict[str, float] | None = None,
                calibration: dict | None = None) -> list[dict]:
    from lab.scoring import house_probability
    weights = weights or load_weights()
    ranks = engine_ranks(rows)
    by_key = {(r["engine"], r["ticker"]): r for r in rows}
    cutoffs = [r["data_cutoff"] for r in rows if r.get("data_cutoff")]
    cutoff = max(c for c in cutoffs if c <= asof_date) if cutoffs else asof_date
    cards = []
    for h in holdings:
        t = h["ticker"]
        mine = {e: ranks[e][t] for e in ranks if t in ranks[e]}
        w = {e: weights.get(e, 0.0) for e in mine}
        total = sum(w.values())
        house = round(sum(w[e] * mine[e] for e in mine) / total, 1) if total > 0 else None
        strongest = max(mine, key=lambda e: abs(mine[e] - 50)) if mine else ""
        q = by_key.get(("quant", t), {})
        vol = volatility_20d(history, h, cutoff)
        risk = "" if vol is None else ("low" if vol < RISK_BANDS[0] else "medium" if vol < RISK_BANDS[1] else "high")
        cards.append({
            "card_id": f"{asof_date}|{t}",
            "asof_date": asof_date,
            "ticker": t,
            "house_score": house,
            "engines_with_score": len(mine),
            "engines_above_middle": sum(1 for v in mine.values() if v > 50),
            "disagreement": round(float(np.std(list(mine.values()))), 1) if len(mine) >= 2 else None,
            "strongest_engine": strongest,
            "strongest_reason": (str(by_key[(strongest, t)]["reason"])[:200] if strongest else
                                 "no engine has data for this holding"),
            "quant_prob_beat_spy_20d": q.get("prob_beat_spy_20d") if q.get("status") == "OK" else None,
            **{f"{e}_rank": mine.get(e) for e in ENGINES},
            "vol_20d_pct": vol,
            "risk_level": risk,
            "weights": json.dumps({e: round(w[e] / total, 3) for e in w}) if total > 0 else "",
            "combiner_version": VERSION,
            "run_id": run_id,
            "created_utc": created_utc,
        })
        cards[-1]["house_prob_beat_spy_20d"] = house_probability(core_score(cards[-1]), calibration)
    return cards
