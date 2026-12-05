import pytest

from lab.export_dataset import BASE, anonymise, export, start_value


class FakeClient:
    def __init__(self, tabs):
        self.tabs = tabs

    def get(self, rng):
        return self.tabs.get(rng.split("!")[0], [])


def test_money_scaled_and_private_columns_dropped(tmp_path):
    scale = BASE / start_value()
    nav = [{"nav_id": "d|HOLD", "nav_usd": str(start_value()), "cash_usd": "681.41", "vs_hold_usd": "0",
            "return_since_start_pct": "1.5"}]
    out = anonymise("V3_NAV", nav, scale)[0]
    assert round(out["nav_usd"], 2) == BASE and out["return_since_start_pct"] == "1.5"
    log = anonymise("RUN_LOG_V3", [{"log_id": "x", "github_run_url": "https://github.com/me/repo"}], scale)[0]
    assert "github_run_url" not in log


def test_snapshot_never_exported(tmp_path):
    with pytest.raises(ValueError):
        anonymise("ETORO_SNAPSHOT", [], 1.0)
    tabs = {"ETORO_SNAPSHOT": [["snapshot_id", "units"], ["a", "999"]],
            "V3_ORDERS": [["order_id", "trade_usd", "units", "fill_price_usd"], ["o", "1000", "2", "500"]]}
    counts = export(FakeClient(tabs), tmp_path, "T")
    assert "ETORO_SNAPSHOT" not in counts and not (tmp_path / "ETORO_SNAPSHOT.csv").exists()
    text = (tmp_path / "V3_ORDERS.csv").read_text()
    assert ",500" in text and ",1000," not in text           # price kept, dollars rescaled
