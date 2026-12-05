"""Turn an engine's rough points (raw_score 0-100) into a tested chance of beating the S&P 500.

How it works, in plain words:
1. Take every past score where we now know what really happened (beat = 1 or 0).
2. For each day, learn "when this engine said X, how often did the stock really beat SPY?"
   using ONLY results that were already known before that day (walk-forward, no hindsight).
3. Grade the engine with the Brier score (0 = perfect, 0.25 = coin flip) and compare it with
   a lazy guess: "always say the past hit rate". Skill above 0 means the engine beats the lazy guess.
4. An engine is READY only with enough checked rows AND skill above 0. Otherwise its
   probability stays empty, as the lab's rules require.

Note: 20-day windows overlap from one day to the next, so 1,000 daily rows hold far fewer than
1,000 independent results. That is why MIN_ROWS is set high and the verdict is cautious.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

MIN_TRAIN = 100        # known results needed before any probability is given
ISOTONIC_FROM = 500    # below this, use a smooth S-curve (logistic); from here, the flexible step curve
MIN_ROWS = 250         # checked rows needed before an engine can be called READY
BINS = [0, 20, 40, 60, 80, 100]


class Calibrator:
    """Maps raw_score (0-100) to a probability (0-100). Fitted on known results only."""

    def __init__(self, scores, beats):
        x = np.asarray(scores, dtype=float)
        y = np.asarray(beats, dtype=float)
        if len(x) < MIN_TRAIN:
            raise ValueError(f"need at least {MIN_TRAIN} known results, have {len(x)}")
        self.n = len(x)
        if len(set(y)) < 2:
            self.kind, self._const = "constant", float(y.mean())
        elif self.n >= ISOTONIC_FROM:
            self.kind = "isotonic"
            self._m = IsotonicRegression(y_min=0.01, y_max=0.99, out_of_bounds="clip").fit(x, y)
        else:
            self.kind = "logistic"
            self._m = LogisticRegression().fit(x.reshape(-1, 1) / 100.0, y)

    def predict(self, scores) -> np.ndarray:
        x = np.asarray(scores, dtype=float)
        if self.kind == "constant":
            p = np.full(len(x), self._const)
        elif self.kind == "isotonic":
            p = self._m.predict(x)
        else:
            p = self._m.predict_proba(x.reshape(-1, 1) / 100.0)[:, 1]
        return np.round(100.0 * p, 1)

    def to_dict(self) -> dict:
        """Plain numbers that reproduce predict() exactly (saved in config/calibration/)."""
        if self.kind == "constant":
            return {"kind": "constant", "value": self._const}
        if self.kind == "isotonic":
            return {"kind": "isotonic", "x": self._m.X_thresholds_.tolist(), "y": self._m.y_thresholds_.tolist()}
        return {"kind": "logistic", "coef": float(self._m.coef_[0][0]), "intercept": float(self._m.intercept_[0])}


def predict_from_dict(d: dict, scores) -> np.ndarray:
    """Same answers as Calibrator.predict, from the saved numbers (0-100)."""
    x = np.asarray(scores, dtype=float)
    if d["kind"] == "constant":
        p = np.full(len(x), d["value"])
    elif d["kind"] == "isotonic":
        p = np.interp(x, d["x"], d["y"])          # flat beyond the ends, like out_of_bounds="clip"
    elif d["kind"] == "logistic":
        p = 1.0 / (1.0 + np.exp(-(d["coef"] * x / 100.0 + d["intercept"])))
    else:
        raise ValueError(f"unknown calibration kind {d['kind']}")
    return np.round(100.0 * p, 1)


def excess_model(scores, excess) -> dict:
    """Score -> expected 20-day return vs SPY (a fraction), plus how far real results scatter
    around it (residual_var). Used by the combine step to weigh each engine's view."""
    x = np.asarray(scores, dtype=float)
    y = np.asarray(excess, dtype=float)
    if len(x) < MIN_TRAIN:
        raise ValueError(f"need at least {MIN_TRAIN} known results, have {len(x)}")
    if len(x) >= ISOTONIC_FROM:
        m = IsotonicRegression(increasing=True, out_of_bounds="clip").fit(x, y)
        d = {"kind": "isotonic", "x": m.X_thresholds_.tolist(), "y": m.y_thresholds_.tolist()}
    else:
        slope, intercept = np.polyfit(x, y, 1)
        d = {"kind": "linear", "slope": float(slope), "intercept": float(intercept)}
    resid = y - expected_excess(d, x)
    d["residual_var"] = float(np.mean(resid ** 2))
    return d


def expected_excess(d: dict, scores) -> np.ndarray:
    x = np.asarray(scores, dtype=float)
    if d["kind"] == "isotonic":
        return np.interp(x, d["x"], d["y"])
    return d["slope"] * x + d["intercept"]


def build_calibration(rows_with_outcomes: pd.DataFrame, report_line: dict) -> dict | None:
    """The file saved for one READY engine. None unless READY and from one engine version only."""
    if report_line.get("verdict") != "READY":
        return None
    g = rows_with_outcomes[(rows_with_outcomes["engine"] == report_line["engine"])
                           & rows_with_outcomes["raw_score"].notna() & rows_with_outcomes["beat"].notna()]
    versions = sorted(g["engine_version"].astype(str).unique())
    if len(versions) != 1:
        return None
    ex = g[g["excess_20d"].notna()]
    return {
        "engine": report_line["engine"],
        "engine_version": versions[0],
        "rows": int(len(g)),
        "first_day": str(g["asof_date"].min()),
        "last_day": str(g["asof_date"].max()),
        "skill": report_line["skill"],
        "auc": report_line["auc"],
        "brier": report_line["brier_engine"],
        "prob": Calibrator(g["raw_score"], g["beat"]).to_dict(),
        "excess": excess_model(ex["raw_score"], ex["excess_20d"]),
    }


def walk_forward(rows: pd.DataFrame) -> pd.DataFrame:
    """Add prob_wf (calibrated, 0-100) and base_wf (past hit rate, 0-100) to every row,
    each using only results known strictly before that row's asof_date."""
    df = rows.copy()
    df["prob_wf"], df["base_wf"] = np.nan, np.nan
    scored = df["raw_score"].notna()
    for engine, g in df[scored].groupby("engine"):
        known = g[g["beat"].notna() & g["known_date"].notna()]
        for day in sorted(g["asof_date"].unique()):
            train = known[known["known_date"] < day]
            idx = g.index[g["asof_date"] == day]
            if len(train) < MIN_TRAIN:
                continue
            cal = Calibrator(train["raw_score"], train["beat"])
            df.loc[idx, "prob_wf"] = cal.predict(df.loc[idx, "raw_score"])
            df.loc[idx, "base_wf"] = round(100.0 * train["beat"].mean(), 1)
    return df


def report(rows_wf: pd.DataFrame) -> pd.DataFrame:
    """One line per engine: how many rows were checked, Brier scores, skill, AUC, verdict."""
    out = []
    for engine, g in rows_wf.groupby("engine"):
        c = g[g["prob_wf"].notna() & g["beat"].notna()]
        line = {"engine": engine, "rows_checked": len(c), "brier_engine": None, "brier_lazy_guess": None,
                "skill": None, "auc": None, "verdict": ""}
        if len(c):
            y = c["beat"].astype(float).to_numpy()
            b_eng = float(np.mean((c["prob_wf"].to_numpy() / 100 - y) ** 2))
            b_lazy = float(np.mean((c["base_wf"].to_numpy() / 100 - y) ** 2))
            line.update(brier_engine=round(b_eng, 4), brier_lazy_guess=round(b_lazy, 4),
                        skill=round(1 - b_eng / b_lazy, 4) if b_lazy > 0 else None)
            if len(set(y)) == 2:
                line["auc"] = round(float(roc_auc_score(y, c["raw_score"])), 3)
        if len(c) < MIN_ROWS:
            line["verdict"] = f"NOT READY: only {len(c)} checked rows (need {MIN_ROWS})"
        elif line["skill"] is None or line["skill"] <= 0:
            line["verdict"] = "NOT READY: no better than always guessing the past hit rate"
        else:
            line["verdict"] = "READY"
        out.append(line)
    return pd.DataFrame(out)


def reliability(rows_wf: pd.DataFrame) -> pd.DataFrame:
    """Per engine and probability band: what we said on average vs how often it really happened."""
    c = rows_wf[rows_wf["prob_wf"].notna() & rows_wf["beat"].notna()].copy()
    c["band"] = pd.cut(c["prob_wf"], BINS, include_lowest=True)
    t = c.groupby(["engine", "band"], observed=True).agg(
        rows=("beat", "size"), said=("prob_wf", "mean"), happened=("beat", "mean")).reset_index()
    t["happened"] = (100 * t["happened"]).round(1)
    t["said"] = t["said"].round(1)
    t["band"] = t["band"].astype(str)
    return t


def live_calibrator(rows_with_outcomes: pd.DataFrame, engine: str) -> Calibrator | None:
    """For live use, once an engine is READY: fit on every result known so far. None if too few."""
    g = rows_with_outcomes[(rows_with_outcomes["engine"] == engine)
                           & rows_with_outcomes["raw_score"].notna() & rows_with_outcomes["beat"].notna()]
    return Calibrator(g["raw_score"], g["beat"]) if len(g) >= MIN_TRAIN else None
