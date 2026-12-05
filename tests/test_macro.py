"""Macro engine tests on made-up prices and a made-up VIX with calm and stressed spells."""
import numpy as np
import pandas as pd

from lab.data.history import parse_history
from lab.engines.macro import MacroEngine, mood_model
from tests.test_quant import HOLD, fake_history_grid


def fake_macro(end):
    rng = np.random.default_rng(3)
    idx = pd.bdate_range("2005-01-03", end)
    stressed = (np.sin(np.arange(len(idx)) / 300) > 0.7)
    vix = np.exp(np.where(stressed, np.log(32), np.log(14)) + rng.normal(0, 0.05, len(idx)))
    walk = lambda s, sd: pd.Series(s * np.exp(np.cumsum(rng.normal(0, sd, len(idx)))), idx)
    return {"VIXCLS": pd.Series(vix, idx), "DGS10": walk(4, 0.01), "DCOILBRENTEU": walk(80, 0.02),
            "DTWEXBGS": walk(120, 0.003), "BAMLH0A0HYM2": walk(3.5, 0.01)}, idx, stressed


def test_stress_probability_finds_the_stressed_spells():
    macro, idx, stressed = fake_macro("2026-12-04")
    p, mood = mood_model(macro["VIXCLS"])
    assert (p[stressed] > 0.5).mean() > 0.9 and (p[~stressed] < 0.5).mean() > 0.9


def test_macro_engine_rows():
    grid, days = fake_history_grid()
    asof = (days[-1] + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    macro, _, _ = fake_macro(days[-1])
    rows = MacroEngine(history=parse_history(grid), macro=macro).score(asof, HOLD)
    by = {r["ticker"]: r for r in rows}
    for t in ("AAA", "BBB", "CCC", "DDD", "RR.L"):
        assert by[t]["status"] == "RAW" and by[t]["prob_beat_spy_20d"] is None
        assert "mood" in by[t]["reason"] and "moves most with" in by[t]["reason"]
    assert {by[t]["raw_score"] for t in ("AAA", "BBB", "CCC", "DDD", "RR.L")} >= {0.0, 100.0}
    assert by["ETH"]["status"] == "NO_DATA" and by["ANT"]["status"] == "NO_DATA"
