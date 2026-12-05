"""Two checks for the learning agent, built on Joel Lewis's tested maths (lab/toolkit/joellewis).

1. attribution(): where did the lab's result vs a comparison book come from?
   - allocation: being heavier or lighter in the right GROUPS (e.g. sectors)
   - selection: picking the better stocks INSIDE each group
   - interaction: both at once
2. closet_check(): is the lab just copying the S&P 500?
   It regresses the lab's daily returns on SPY's. If SPY explains almost everything (R² high) and
   the lab barely strays from it (tracking error low), the lab is adding nothing a cheap index fund
   wouldn't. It also reports alpha (the daily extra return SPY can't explain) and its t-stat
   (above ~2 = probably real, not luck).
"""
from __future__ import annotations

import numpy as np

from lab.toolkit.joellewis.factor_investing import FactorInvesting
from lab.toolkit.joellewis.performance_attribution import BrinsonFachler


def _group_view(weights: dict, returns: dict, groups: dict, names: list[str]):
    w, r = np.zeros(len(names)), np.full(len(names), np.nan)
    for i, g in enumerate(names):
        members = [t for t, x in weights.items() if groups.get(t) == g and x]
        tot = sum(weights[t] for t in members)
        w[i] = tot
        if tot:
            r[i] = sum(weights[t] * returns[t] for t in members) / tot
    return w, r


def attribution(lab_weights: dict, comparison_weights: dict, returns: dict, groups: dict) -> dict:
    """Brinson-Fachler attribution by group.

    lab_weights / comparison_weights: {ticker: weight}, each summing to 1.
    returns: {ticker: return over the period}. groups: {ticker: group name}.
    The comparison book can be: equal weights in all holdings ("do nothing"), or Armin's real eToro book.
    """
    for name, w in (("lab", lab_weights), ("comparison", comparison_weights)):
        if abs(sum(w.values()) - 1) > 1e-6:
            raise ValueError(f"{name} weights must sum to 1, got {sum(w.values()):.4f}")
    missing = (set(lab_weights) | set(comparison_weights)) - set(returns)
    if missing:
        raise ValueError(f"no return for {sorted(missing)}")
    names = sorted({groups.get(t, "other") for t in set(lab_weights) | set(comparison_weights)})
    groups = {t: groups.get(t, "other") for t in set(lab_weights) | set(comparison_weights)}
    w_p, r_p = _group_view(lab_weights, returns, groups, names)
    w_b, r_b = _group_view(comparison_weights, returns, groups, names)
    # a group the lab doesn't hold has no lab return; the standard convention is to use the comparison's,
    # which makes its selection effect zero (you can't pick well in a group you don't own)
    r_p = np.where(np.isnan(r_p), r_b, r_p)
    r_b = np.where(np.isnan(r_b), r_p, r_b)
    return BrinsonFachler(w_p, w_b, r_p, r_b, names).summary()


def closet_check(lab_returns, spy_returns, periods_per_year: int = 252,
                 r_squared_threshold: float = 0.90, tracking_error_threshold: float = 4.0) -> dict:
    """Regress the lab's returns on SPY's. Returns beta, alpha (per period), its t-stat,
    R², tracking error (% a year) and copying_spy (True = the lab looks like the index).

    Thresholds are looser than Joel's fund defaults (R² 0.98, TE 2%) because a 28-stock book
    naturally strays more from the index than a large mutual fund does.
    """
    y = np.asarray(lab_returns, dtype=float)
    x = np.asarray(spy_returns, dtype=float)
    ok = ~(np.isnan(y) | np.isnan(x))
    y, x = y[ok], x[ok]
    if len(y) < 30:
        raise ValueError(f"need at least 30 matching periods, have {len(y)}")
    reg = FactorInvesting.multifactor_regression(y, x, ["SPY"])
    diag = FactorInvesting.closet_index_diagnostics(
        benchmark_r_squared=min(max(reg["r_squared"], 0.0), 1.0),
        fund_vol=float(np.std(y, ddof=1) * 100), fund_fee=0.0, index_fee=0.0,
        periods_per_year=periods_per_year, r_squared_threshold=r_squared_threshold,
        tracking_error_threshold=tracking_error_threshold)
    return {
        "periods": int(len(y)),
        "beta": reg["loadings"]["SPY"],
        "alpha_per_period": reg["alpha"],
        "alpha_t_stat": reg["t_stats"]["alpha"],
        "r_squared": reg["r_squared"],
        "tracking_error_pct": diag["tracking_error"],
        "copying_spy": diag["closet_index_flag"],
    }
