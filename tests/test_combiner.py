import json

import numpy as np
import pandas as pd

from lab.combiner import CARD_COLUMNS, build_cards, engine_ranks, load_weights

DAY = "2026-12-04"
HOLD = [{"ticker": t, "price_ticker": t} for t in ("A", "B", "C", "D")]


def row(engine, t, status, raw=None, prob=None, reason="r"):
    return {"engine": engine, "ticker": t, "status": status, "raw_score": raw, "prob_beat_spy_20d": prob,
            "reason": f"{engine} {reason}", "data_cutoff": "2026-12-03"}


def sample_rows():
    rows = [row("quant", t, "OK", p, p) for t, p in zip("ABCD", (60, 55, 50, 45))]
    rows += [row("fundamental", t, "RAW", p) for t, p in zip("ABC", (90, 10, 50))] + [row("fundamental", "D", "NO_DATA")]
    rows += [row("macro", t, "RAW", p) for t, p in zip("ABCD", (100, 0, 66, 33))]
    rows += [row("news", t, "NO_DATA") for t in "ABCD"]
    return rows


def test_ranks_put_engines_on_one_scale():
    r = engine_ranks(sample_rows())
    assert r["quant"] == {"A": 100.0, "B": 66.7, "C": 33.3, "D": 0.0}
    assert r["fundamental"] == {"A": 100.0, "B": 0.0, "C": 50.0}
    assert "news" not in r      # fewer than 3 scored stocks -> engine sits out


def test_cards():
    idx = pd.bdate_range("2026-10-01", "2026-12-03")
    rng = np.random.default_rng(0)
    hist = {"A": pd.DataFrame({"close": 100 * np.exp(np.cumsum(rng.normal(0, 0.005, len(idx))))}, idx),
            "B": pd.DataFrame({"close": 100 * np.exp(np.cumsum(rng.normal(0, 0.05, len(idx))))}, idx)}
    w = {"quant": 0.25, "fundamental": 0.25, "macro": 0.25, "news": 0.25}
    cards = {c["ticker"]: c for c in build_cards(sample_rows(), HOLD, DAY, "R", "T", history=hist, weights=w)}
    a, d = cards["A"], cards["D"]
    assert a["house_score"] == 100.0 and a["engines_with_score"] == 3 and a["engines_above_middle"] == 3
    assert d["engines_with_score"] == 2 and d["fundamental_rank"] is None
    assert a["quant_prob_beat_spy_20d"] == 60 and a["risk_level"] == "low"
    assert cards["B"]["risk_level"] == "high" and cards["C"]["risk_level"] == ""
    assert json.loads(a["weights"]) == {"quant": 0.333, "fundamental": 0.333, "macro": 0.333}
    assert all(set(c) == set(CARD_COLUMNS) for c in cards.values())


def test_weights_file():
    w = load_weights()
    assert abs(sum(w.values()) - 1) < 1e-9
