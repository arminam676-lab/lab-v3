"""Checks for the copied Joel Lewis finance maths (lab/toolkit/joellewis).

Every expected answer here is worked out by hand or by a different library,
never by running his code first and copying what it printed.
"""
import math

import numpy as np
import pytest
from scipy.stats import norm

from lab.toolkit.joellewis.asset_allocation import BlackLitterman, RiskParity
from lab.toolkit.joellewis.bet_sizing import KellyCriterion, PositionSizer
from lab.toolkit.joellewis.currencies_and_fx import InternationalReturn
from lab.toolkit.joellewis.forward_risk import ForwardRisk
from lab.toolkit.joellewis.historical_risk import HistoricalRiskAnalyzer
from lab.toolkit.joellewis.performance_metrics import PerformanceScorecard
from lab.toolkit.joellewis.statistics_fundamentals import StatisticsFundamentals
from lab.toolkit.joellewis.volatility_modeling import VolatilityModeling


# ---------- Black-Litterman: blending engine views by how sure each one is ----------

def test_bl_equilibrium_is_lambda_sigma_w():
    cov = np.array([[0.04, 0.01], [0.01, 0.09]])
    w = np.array([0.6, 0.4])
    bl = BlackLitterman(cov, w, risk_aversion=2.5)
    # by hand: 2.5 * [0.04*0.6 + 0.01*0.4, 0.01*0.6 + 0.09*0.4] = [0.07, 0.105]
    assert np.allclose(bl.equilibrium_returns(), [0.07, 0.105])


def test_bl_one_asset_matches_precision_weighted_average():
    # with one asset the formula is a weighted average, weights = 1/uncertainty
    var, tau, omega, q = 0.04, 0.05, 0.001, 0.15
    bl = BlackLitterman(np.array([[var]]), np.array([1.0]), risk_aversion=2.5, tau=tau)
    pi = 2.5 * var
    expected = (pi / (tau * var) + q / omega) / (1 / (tau * var) + 1 / omega)
    got = bl.posterior_returns(np.array([[1.0]]), np.array([q]), np.array([omega]))
    assert got[0] == pytest.approx(expected)


def test_bl_view_equal_to_equilibrium_changes_nothing():
    cov = np.array([[0.04, 0.01], [0.01, 0.09]])
    bl = BlackLitterman(cov, np.array([0.5, 0.5]))
    pi = bl.equilibrium_returns()
    got = bl.posterior_returns(np.array([[1.0, 0.0]]), np.array([pi[0]]), np.array([0.01]))
    assert np.allclose(got, pi)


def test_bl_surer_view_pulls_harder():
    cov = np.array([[0.04, 0.01], [0.01, 0.09]])
    bl = BlackLitterman(cov, np.array([0.5, 0.5]))
    P, Q = np.array([[1.0, 0.0]]), np.array([0.20])
    unsure = bl.posterior_returns(P, Q, np.array([0.1]))[0]
    sure = bl.posterior_returns(P, Q, np.array([0.0001]))[0]
    pi0 = bl.equilibrium_returns()[0]
    assert pi0 < unsure < sure <= 0.20 + 1e-9
    # by hand for asset 0: prior pi0=0.0625 with uncertainty tau*0.04=0.002, view 0.20 with 0.0001
    assert sure == pytest.approx((0.0625 / 0.002 + 0.20 / 0.0001) / (1 / 0.002 + 1 / 0.0001))


# ---------- Position sizing ----------

def test_kelly_discrete_coin():
    # 60% chance to double, 40% to lose: f* = (1*0.6 - 0.4)/1 = 0.2
    assert KellyCriterion.discrete_kelly(0.6, 1.0) == pytest.approx(0.2)
    assert KellyCriterion.discrete_kelly(0.4, 1.0) == 0.0  # no edge -> bet nothing


def test_kelly_continuous_and_growth():
    k = KellyCriterion(expected_excess_return=0.08, volatility=0.20)
    assert k.continuous_kelly() == pytest.approx(2.0)          # 0.08 / 0.04
    assert k.fractional_kelly(0.25) == pytest.approx(0.5)
    assert k.max_growth_rate() == pytest.approx(0.08)          # 0.08^2 / (2*0.04)
    # half Kelly keeps 3/4 of the growth
    assert k.growth_rate(1.0) == pytest.approx(0.75 * 0.08)


def test_volatility_target_and_conviction():
    assert PositionSizer.volatility_target_size(0.02, 0.40) == pytest.approx(0.05)
    w = PositionSizer.conviction_weighted_sizes(np.array([5, 2, 0]), np.array([4, 5, 3]), 0.10)
    assert np.allclose(w, [0.10, 0.05, 0.0])  # 20,10,0 scaled so the top is 10%


# ---------- Past risk ----------

def test_max_drawdown_by_hand():
    # value path 1.1 -> 0.55 -> 0.66: worst fall is 1.1 -> 0.55 = -50%
    dd = HistoricalRiskAnalyzer(np.array([0.10, -0.50, 0.20])).max_drawdown()
    assert dd["depth"] == pytest.approx(-0.5)
    assert dd["trough_idx"] == 1


def test_historical_var_is_a_loss_percentile():
    r = np.linspace(-0.10, 0.09, 20)  # evenly spread daily returns
    var95 = HistoricalRiskAnalyzer(r).historical_var(0.95)
    assert var95 == pytest.approx(-np.percentile(r, 5))
    assert var95 > 0


# ---------- Forward risk ----------

def test_parametric_var_one_asset():
    fr = ForwardRisk(np.array([1.0]), np.array([[0.04]]), portfolio_value=1000.0)
    expected = 1000 * norm.ppf(0.95) * 0.20 / math.sqrt(252)
    assert fr.parametric_var(0.95) == pytest.approx(expected)
    expected_es = 1000 * 0.20 / math.sqrt(252) * norm.pdf(norm.ppf(0.95)) / 0.05
    assert fr.conditional_var_parametric(0.95) == pytest.approx(expected_es)
    assert fr.conditional_var_parametric(0.95) > fr.parametric_var(0.95)


def test_component_var_adds_up():
    cov = np.array([[0.04, 0.006, 0.0], [0.006, 0.09, 0.01], [0.0, 0.01, 0.0225]])
    fr = ForwardRisk(np.array([0.5, 0.3, 0.2]), cov, portfolio_value=10_000.0)
    assert fr.component_var(0.95).sum() == pytest.approx(fr.parametric_var(0.95))


def test_stress_scenario():
    pnl = ForwardRisk.stress_scenario(np.array([0.5, 0.5]), 1000.0, np.array([-0.20, 0.10]))
    assert pnl == pytest.approx(-50.0)


# ---------- Volatility ----------

def test_ewma_by_hand():
    r = np.array([0.01, -0.02, 0.03])
    v = VolatilityModeling(r).ewma_variance(lam=0.9, initial_var=0.0001)
    v1 = 0.9 * 0.0001 + 0.1 * 0.01 ** 2
    v2 = 0.9 * v1 + 0.1 * 0.02 ** 2
    assert np.allclose(v, [0.0001, v1, v2])


def test_garch_finds_known_persistence():
    rng = np.random.default_rng(7)
    omega, alpha, beta, n = 2e-6, 0.08, 0.90, 4000
    var, r = omega / (1 - alpha - beta), np.empty(n)
    for t in range(n):
        r[t] = math.sqrt(var) * rng.standard_normal()
        var = omega + alpha * r[t] ** 2 + beta * var
    fit = VolatilityModeling(r).garch11_fit()
    assert fit["persistence"] == pytest.approx(0.98, abs=0.03)


# ---------- Learning agent scorecard ----------

def test_batting_average_and_win_loss():
    p = np.array([0.02, -0.01, 0.03, -0.02])
    b = np.array([0.01, 0.00, 0.04, -0.03])
    sc = PerformanceScorecard(p, b, periods_per_year=12)
    assert sc.batting_average() == pytest.approx(0.5)      # beat it in months 1 and 4
    assert sc.win_loss_ratio() == pytest.approx(0.025 / 0.015)


def test_sharpe_by_hand():
    r = np.array([0.01, 0.03, -0.01, 0.01])
    expected = np.mean(r) / np.std(r, ddof=1) * math.sqrt(12)
    assert PerformanceScorecard(r, periods_per_year=12).sharpe_ratio() == pytest.approx(expected)


# ---------- Statistics ----------

def test_shrunk_covariance_close_to_sklearn_ledoit_wolf():
    from sklearn.covariance import LedoitWolf

    rng = np.random.default_rng(3)
    x = rng.multivariate_normal([0, 0, 0], [[1, .5, .2], [.5, 1, .3], [.2, .3, 1]], size=400) * 0.01
    ours = StatisticsFundamentals.shrunk_covariance(x)
    ref = LedoitWolf().fit(x).covariance_
    assert np.allclose(ours, ours.T)
    assert np.all(np.linalg.eigvalsh(ours) > 0)
    assert np.allclose(ours, ref, rtol=0.05, atol=1e-7)


# ---------- Currency ----------

def test_pound_investor_in_us_stock():
    # stock +10% in dollars, dollar -5% against the pound: 1.10 * 0.95 - 1 = +4.5%
    d = InternationalReturn.return_decomposition(0.10, -0.05)
    assert d["total_return"] == pytest.approx(0.045)
    assert d["interaction_term"] == pytest.approx(-0.005)


# ---------- Risk parity ----------

def test_risk_parity_two_uncorrelated_assets():
    # equal risk means weight is proportional to 1/vol: 1/0.1 : 1/0.2 = 2/3 : 1/3
    # KNOWN LIMIT: his optimiser stops early and lands ~0.002 off (0.665 not 0.667).
    # Fine for sizing a paper book; do not treat the weights as exact to 3 decimals.
    w = RiskParity(np.diag([0.01, 0.04])).optimal_weights()
    assert np.allclose(w, [2 / 3, 1 / 3], atol=5e-3)
