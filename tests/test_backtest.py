import pandas as pd

from lab import backtest
from lab.data.history import parse_history
from tests.test_fundamental import FakeEarnings
from tests.test_macro import fake_macro
from tests.test_quant import HOLD, fake_history_grid


class NoEdgar:
    def cik(self, t):
        return None

    def facts(self, cik):
        raise AssertionError


def test_backtest_runs_point_in_time(monkeypatch):
    monkeypatch.setattr(backtest, "CacheOnlyEarnings", lambda: FakeEarnings())
    grid, days = fake_history_grid(n_days=340)
    hist = parse_history(grid)
    macro, _, _ = fake_macro(days[-1])
    rows, outs, track = backtest.run(hist, HOLD, macro, NoEdgar(), every=20, now="T", log=lambda *_: None)
    asofs = sorted({r["asof_date"] for r in rows})
    assert len(asofs) >= 2
    # every score only uses data from before its date
    assert all(r["data_cutoff"] < r["asof_date"] for r in rows if r["data_cutoff"])
    q = {(t["who"], t["horizon_days"]): t for t in track}
    assert q[("quant", 20)]["kind"] == "engine_backtest" and q[("quant", 20)]["n_days"] >= 1
    assert "hindsight" in q[("quant", 20)]["note"]
