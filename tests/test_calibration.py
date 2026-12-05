import numpy as np
import pandas as pd

from lab.scoring import calibrate, house_probability


def make(n_days=400, tickers=12, skill=True, seed=1, every=5):
    """Scores every `every` business days; outcomes follow the score when skill=True."""
    rng = np.random.default_rng(seed)
    house, outs = [], []
    for day in pd.bdate_range("2024-01-02", periods=n_days)[::every]:
        d = day.strftime("%Y-%m-%d")
        for t in range(tickers):
            s = rng.uniform(0, 100)
            p = 1 / (1 + np.exp(-(s - 50) / 15)) if skill else 0.5
            up = rng.random() < p
            house.append({"asof_date": d, "ticker": f"T{t}", "engine": "house", "raw_score": s})
            outs.append({"date": d, "ticker": f"T{t}", "horizon_days": 20,
                         "excess_return_pct": 2.0 if up else -2.0})
    return house, outs


def test_skilled_score_is_usable_and_ordered():
    h, o = make()                                   # 400 days = 20 periods, 17 of them tested
    cal = calibrate(h, o, "2026-12-05", "T")
    assert cal["usable"] == "YES" and cal["slope"] > 0
    assert house_probability(90, cal) > 50 > house_probability(10, cal)


def test_noise_is_not_usable_and_gives_no_percent():
    h, o = make(skill=False, seed=3)
    cal = calibrate(h, o, "2026-12-05", "T")
    assert cal["usable"] != "YES"
    assert house_probability(90, cal) is None


def test_skill_on_too_few_periods_gives_no_percent_yet():
    h, o = make(n_days=200, every=1, tickers=5)     # plenty of rows, but only 10 separate periods
    cal = calibrate(h, o, "2026-12-05", "T")
    assert cal["usable"].startswith("NO: only")
    assert house_probability(90, cal) is None


def test_fit_never_overlaps_the_period_it_predicts():
    """Every test period is predicted by a fit that ended 25+ trading days before it (purge + embargo)."""
    from lab.scoring import calibration_folds
    from lab.validation import day_number
    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2024-01-02", periods=300)]
    folds = calibration_folds(dates)
    from lab.validation import independent_periods
    assert len(folds) == independent_periods(dates, 20) - 3   # the first 3 periods only fit
    for fit, test in folds:
        assert fit and test and not (fit & test)
        assert min(day_number(d) for d in test) - max(day_number(d) for d in fit) > 25


def test_too_little_data():
    h, o = make(n_days=20)
    assert calibrate(h, o, "2026-12-05", "T") is None


def test_usual_win_rate_must_be_beaten_too():
    rng = np.random.default_rng(5)
    house, outs = [], []
    for day in pd.bdate_range("2024-01-02", periods=400)[::5]:
        d = day.strftime("%Y-%m-%d")
        for t in range(12):
            s = rng.uniform(0, 100)                   # score means nothing ...
            up = rng.random() < 0.75                  # ... but most stocks beat the S&P 500
            house.append({"asof_date": d, "ticker": f"T{t}", "engine": "house", "raw_score": s})
            outs.append({"date": d, "ticker": f"T{t}", "horizon_days": 20,
                         "excess_return_pct": 2.0 if up else -2.0})
    cal = calibrate(house, outs, "2026-12-05", "T")
    assert cal["brier_test"] < cal["brier_test_coinflip"]          # beats a coin flip ...
    assert cal["usable"] != "YES" and house_probability(90, cal) is None   # ... but not the win rate


def test_card_percent_uses_the_same_score_the_calibration_learned():
    from lab.combiner import core_score
    card = {"quant_rank": 90, "fundamental_rank": 60, "macro_rank": "", "news_rank": 0, "house_score": 50}
    assert core_score(card) == 75.0                     # news and learned votes left out
    assert core_score({"quant_rank": "", "fundamental_rank": None, "macro_rank": ""}) is None
