from datetime import datetime, timezone
from pathlib import Path
import re

import numpy as np
import pandas as pd
import pytest

from lab.combiner import CARD_COLUMNS, build_cards
from lab.schema import COLUMNS
from lab.sheet_writer import publish_forecasts, write_rows
from lab.validation import mature_training_dates, tuning_outcomes, tuning_rows
from tests.test_sheet_writer import rows

DAY = "2026-12-07"


def test_mature_training_dates_freeze_through_and_after_lock():
    pre = pd.bdate_range("2026-09-01", "2026-12-04")
    future = pd.bdate_range("2026-09-01", "2027-06-01")
    assert mature_training_dates(pre, 20).equals(mature_training_dates(future, 20))
    assert mature_training_dates(future, 20)[-1] == pre[-21]
    assert tuning_rows([{"asof_date": "2027-04-01"}]) == []


def test_tuning_outcomes_rejects_prelock_forecast_with_holdout_endpoint():
    cal = pd.bdate_range("2026-11-02", "2027-05-01")
    allowed = {"date": "2026-11-02", "to_date": "2026-11-27", "horizon_days": 20}
    crossing = {"date": "2026-12-01", "to_date": "2026-12-04", "horizon_days": 20}
    inside = {"date": DAY, "to_date": "2027-01-05", "horizon_days": 20}
    after = {"date": "2027-04-01", "to_date": "2027-04-30", "horizon_days": 20}
    assert tuning_outcomes([allowed, crossing, inside, after], cal, "2027-05-01") == [allowed]
    assert tuning_outcomes([allowed], cal, "2026-11-10") == []


def test_quant_fitter_never_sees_lock_labels(monkeypatch):
    from lab.engines import quant
    cal = pd.bdate_range("2024-01-01", "2027-06-01")
    idx = pd.MultiIndex.from_product([cal, ["AAA", "BBB", "CCC", "DDD"]], names=["datetime", "instrument"])
    X = pd.DataFrame({"x": np.tile([0, 1, 2, 3], len(cal))}, index=idx)
    y = pd.Series(np.tile([0., 1., 0., 1.], len(cal)), index=idx)
    known = mature_training_dates(cal, quant.HORIZON)
    calls = []

    class Model:
        best_iteration = 20

        def predict(self, x, **_):
            return np.asarray(x["x"]) / 4

    def train(x, labels, rounds, valid=None):
        for a in [x, labels] + (list(valid) if valid is not None else []):
            assert a.index.get_level_values("datetime").max() <= known[-1]
        calls.append(1)
        return Model()

    monkeypatch.setattr(quant, "_train", train)
    result = quant.fit_honestly(X, y, known, placebo=True)
    assert result["train_end"] == known[-1]
    assert calls and result["report_days"] == quant.REPORT_DAYS


class MultiSheet:
    def __init__(self):
        self.tabs = {"ENGINE_SCORES": [list(COLUMNS)], "CARDS": [list(CARD_COLUMNS)]}
        self.calls = []

    def get(self, a1):
        tab = a1.split("!")[0]
        return [list(r) for r in self.tabs[tab]]

    def put_many(self, updates):
        self.calls.append(updates)
        for a1, values in updates:
            tab, start = re.match(r"(.*)!A(\d+):", a1).groups()
            assert int(start) == len(self.tabs[tab]) + 1
            self.tabs[tab].extend([list(r) for r in values])


def batch(score=55., run="R"):
    scores = [dict(r, run_id=run) for r in rows(DAY, score)]
    cards = build_cards(scores, [{"ticker": t} for t in ("NVDA", "MU")], DAY, run, "T")
    return scores, cards


def test_first_forecast_batch_preserved_together():
    client = MultiSheet()
    assert publish_forecasts(*batch(), client) == {"added": 4, "preserved": 0}
    assert len(client.calls) == 1 and len(client.calls[0]) == 2
    original = {k: [r[:] for r in v] for k, v in client.tabs.items()}
    assert publish_forecasts(*batch(99, "R2"), client) == {"added": 0, "preserved": 4}
    assert client.tabs == original and len(client.calls) == 1
    with pytest.raises(RuntimeError, match="first-write-only"):
        write_rows("CARDS", CARD_COLUMNS, batch()[1], "card_id", client)


def test_partial_forecast_batch_fails_closed():
    client = MultiSheet()
    scores, cards = batch()
    client.tabs["ENGINE_SCORES"].append([scores[0][c] for c in COLUMNS])
    with pytest.raises(RuntimeError, match="partial"):
        publish_forecasts(scores, cards, client)
    assert not client.calls


def test_mixed_run_between_tabs_fails_closed():
    client = MultiSheet()
    scores, cards = batch()
    client.tabs["ENGINE_SCORES"].extend([[r[c] for c in COLUMNS] for r in scores])
    client.tabs["CARDS"].extend([[dict(r, run_id="OTHER")[c] for c in CARD_COLUMNS] for r in cards])
    with pytest.raises(RuntimeError, match="mixed"):
        publish_forecasts(scores, cards, client)
    assert not client.calls


def test_live_window_rejects_late_and_backdated():
    from lab.run_daily import require_live_window
    require_live_window(DAY, datetime(2026, 12, 7, 6, 30, tzinfo=timezone.utc))
    with pytest.raises(RuntimeError, match="08:07"):
        require_live_window(DAY, datetime(2026, 12, 7, 8, 7, tzinfo=timezone.utc))
    with pytest.raises(RuntimeError, match="08:07"):
        require_live_window("2026-12-04", datetime(2026, 12, 7, 6, 30, tzinfo=timezone.utc))


def test_experiment_registry_counts_attempts_and_preserves_results(tmp_path):
    from lab.experiment_register import append, count_comparisons, load, validate
    p = tmp_path / "register.jsonl"
    p.touch()
    a = {"id": "test", "event": "register", "date": DAY, "question": "Question?", "comparisons": 3, "source": "plan"}
    append(a, p)
    assert count_comparisons(p) == 3
    assert validate(load(p))["pending"] == ["test"]
    b = {"id": "test", "event": "result", "date": DAY, "status": "failed", "evidence": "Error log"}
    append(b, p)
    old = p.read_bytes()
    assert count_comparisons(p) == 3
    with pytest.raises(ValueError, match="duplicate"):
        append(b, p)
    assert p.read_bytes() == old


def test_macro_forward_estimates_ignore_holdout_price_moves(monkeypatch):
    from lab.engines import macro
    from lab.data.history import parse_history
    from tests.test_quant import fake_history_grid, HOLD
    from tests.test_macro import fake_macro
    grid, _ = fake_history_grid(n_days=800)
    h = parse_history(grid)
    asof = "2027-02-15"
    factors, _, _ = fake_macro(pd.Timestamp(asof))

    def frozen_mood(vix, fit_before=None):
        assert fit_before == DAY
        return pd.Series(0.4, index=vix.index), "normal"

    monkeypatch.setattr(macro, "mood_model", frozen_mood)
    original = macro.MacroEngine(history=h, macro=factors).score(asof, HOLD)
    changed = {k: v.copy() for k, v in h.items()}
    changed["AAA"].loc[changed["AAA"].index >= pd.Timestamp(DAY), "close"] *= 10
    altered = macro.MacroEngine(history=changed, macro=factors).score(asof, HOLD)
    assert any(r["status"] == "RAW" for r in original)
    assert [(r["raw_score"], r["reason"]) for r in original] == [(r["raw_score"], r["reason"]) for r in altered]


def test_weekly_report_automatically_counts_registered_attempts(monkeypatch):
    from lab import experiment_register, report_card, sheet_writer
    calls = []
    monkeypatch.setattr(experiment_register, "count_comparisons", lambda: 3)
    monkeypatch.setattr(sheet_writer, "SheetsClient", lambda: object())
    monkeypatch.setattr(sheet_writer, "write_rows", lambda *args: None)

    def record(day, client, now, extra_trials):
        calls.append(extra_trials)
        return []

    monkeypatch.setattr(report_card, "run", record)
    assert report_card.main(["--date", DAY, "--extra-trials", "2"]) == 0
    assert calls == [5]


def test_late_switch_only_today(monkeypatch):
    import pytest
    from lab.run_daily import require_live_window
    late = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
    with pytest.raises(RuntimeError):
        require_live_window(DAY, late)
    monkeypatch.setenv("LAB_ALLOW_LATE", "1")
    require_live_window(DAY, late)
    with pytest.raises(RuntimeError):
        require_live_window("2026-12-04", late)
