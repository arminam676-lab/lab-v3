import csv

import pytest

from lab.engines.base import Engine
from lab.run_daily import run
from lab.schema import ENGINES, make_row_id, validate_rows
from lab.universe import load_holdings

DAY = "2026-12-04"


def test_holdings_load_and_are_unique():
    h = load_holdings()
    assert len(h) == 28
    assert len({r["ticker"] for r in h}) == 28


def test_every_holding_gets_one_row_per_engine(tmp_path):
    path = run(DAY, out_dir=tmp_path)
    rows = list(csv.DictReader(open(path)))
    assert len(rows) == 28 * len(ENGINES)
    # an engine without data or not yet built must never invent a score
    assert all(r["prob_beat_spy_20d"] == "" for r in rows if r["status"] != "OK")


def test_rerun_same_day_does_not_duplicate(tmp_path):
    first = run(DAY, out_dir=tmp_path)
    original = first.read_bytes()
    path = run(DAY, out_dir=tmp_path)
    assert first != path and first.read_bytes() == original
    rows = list(csv.DictReader(open(path)))
    assert len(rows) == len({r["row_id"] for r in rows}) == 28 * len(ENGINES)


def _ok_row(**overrides):
    r = {"row_id": make_row_id(DAY, "quant", "NVDA"), "asof_date": DAY, "ticker": "NVDA",
         "engine": "quant", "engine_version": "t", "status": "OK", "raw_score": 55, "prob_beat_spy_20d": 55,
         "horizon_days": 20, "reason": "test", "data_cutoff": "2026-12-03", "run_id": "r",
         "created_utc": "x"}
    r.update(overrides)
    return r


def test_checks_catch_bad_rows():
    full = [_ok_row()] + [_ok_row(row_id=make_row_id(DAY, e, "NVDA"), engine=e) for e in ENGINES[1:]]
    assert validate_rows(full, ["NVDA"], DAY) == []
    assert any("0 to 100" in p for p in validate_rows([_ok_row(prob_beat_spy_20d=150)], ["NVDA"], DAY))
    assert any("future" in p for p in validate_rows([_ok_row(data_cutoff="2026-12-05")], ["NVDA"], DAY))
    assert any("empty" in p for p in validate_rows([_ok_row(status="NOT_BUILT")], ["NVDA"], DAY))
    assert any("empty score" in p for p in validate_rows([_ok_row(status="RAW")], ["NVDA"], DAY))
    assert validate_rows([_ok_row(status="RAW", prob_beat_spy_20d=None)] +
                         [_ok_row(row_id=make_row_id(DAY, e, "NVDA"), engine=e) for e in ENGINES[1:]], ["NVDA"], DAY) == []
    assert any("duplicate" in p for p in validate_rows([_ok_row(), _ok_row()], ["NVDA"], DAY))
    assert any("no row" in p for p in validate_rows([_ok_row()], ["NVDA"], DAY))


def test_a_crashing_engine_becomes_error_rows_not_a_crash(tmp_path, monkeypatch):
    class Broken(Engine):
        name = "quant"
        version = "broken"

        def score(self, asof_date, holdings):
            raise RuntimeError("boom")

    import lab.run_daily as rd
    monkeypatch.setattr(rd, "ALL_ENGINES", [Broken] + rd.ALL_ENGINES[1:])
    rows = list(csv.DictReader(open(rd.run(DAY, out_dir=tmp_path))))
    quant = [r for r in rows if r["engine"] == "quant"]
    assert len(quant) == 28 and all(r["status"] == "ERROR" and r["prob_beat_spy_20d"] == "" for r in quant)


def test_history_that_fills_the_whole_read_range_fails_loudly():
    import pytest
    from lab.data.history import RANGE_COLS, parse_history
    with pytest.raises(RuntimeError, match="widen"):
        parse_history([["X"] + [""] * (RANGE_COLS - 1), ["Date", "Close"], [46000, 1.0]])
