import numpy as np
import pandas as pd

from lab.research.library_weights import build, weights_from_t


def test_weights_rule():
    assert weights_from_t({"a": 2.0, "b": 1.0, "c": -1.0}) == {"a": 0.6667, "b": 0.3333, "c": 0.0}
    assert weights_from_t({"a": -1.0, "b": -2.0}) == {"a": 0.5, "b": 0.5}


def test_build_on_made_up_returns():
    idx = pd.date_range("2000-01-31", "2025-12-31", freq="ME")
    rng = np.random.default_rng(0)
    cz = pd.DataFrame({"GP": 0.01 + rng.normal(0, 0.02, len(idx)),       # works
                       "Accruals": -0.005 + rng.normal(0, 0.02, len(idx))}, index=idx)  # stopped working
    out, board = build(cz, {"usa": pd.DataFrame(index=idx), "gbr": pd.DataFrame(index=idx)})
    assert out["weights"]["US"]["gross_profitability"] == 1.0
    assert out["weights"]["US"]["low_accruals"] == 0.0
    assert set(board["signal"]) == {"GP", "Accruals"}
