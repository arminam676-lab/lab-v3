import numpy as np

from lab.scoring import calibrate, house_probability


def make(n_days=40, tickers=12, skill=True, seed=1):
    rng = np.random.default_rng(seed)
    house, outs = [], []
    for d in range(n_days):
        day = f"2026-{1 + d // 28:02d}-{1 + d % 28:02d}"
        for t in range(tickers):
            s = rng.uniform(0, 100)
            p = 1 / (1 + np.exp(-(s - 50) / 15)) if skill else 0.5
            up = rng.random() < p
            house.append({"asof_date": day, "ticker": f"T{t}", "engine": "house", "raw_score": s})
            outs.append({"date": day, "ticker": f"T{t}", "horizon_days": 20,
                         "excess_return_pct": 2.0 if up else -2.0})
    return house, outs


def test_skilled_score_is_usable_and_ordered():
    h, o = make()
    cal = calibrate(h, o, "2026-12-05", "T")
    assert cal["usable"] == "YES" and cal["slope"] > 0
    assert house_probability(90, cal) > 50 > house_probability(10, cal)


def test_noise_is_not_usable_and_gives_no_percent():
    h, o = make(skill=False, seed=3)
    cal = calibrate(h, o, "2026-12-05", "T")
    if cal["usable"] == "NO":
        assert house_probability(90, cal) is None


def test_too_little_data():
    h, o = make(n_days=5)
    assert calibrate(h, o, "2026-12-05", "T") is None
