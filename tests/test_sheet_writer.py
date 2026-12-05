import re

import pytest

from lab.schema import COLUMNS
from lab.sheet_writer import write_scores


class FakeSheet:
    """A tiny in-memory stand-in for the ENGINE_SCORES tab."""

    def __init__(self, header=COLUMNS):
        self.grid = {1: list(header)}

    def get(self, a1):
        m = re.match(r"ENGINE_SCORES!([A-Z])(\d+):([A-Z])(\d*)", a1)
        c0, r0, c1, r1 = m.group(1), int(m.group(2)), m.group(3), m.group(4)
        last = max(self.grid) if self.grid else 0
        r1 = int(r1) if r1 else last
        i0, i1 = ord(c0) - 65, ord(c1) - 65
        return [self.grid[r][i0:i1 + 1] for r in range(r0, r1 + 1) if r in self.grid]

    def put_many(self, updates):
        for a1, values in updates:
            r0 = int(re.match(r"ENGINE_SCORES!A(\d+)", a1).group(1))
            for k, row in enumerate(values):   # like the real Sheet: 55.0 comes back as 55
                self.grid[r0 + k] = [int(v) if isinstance(v, float) and v.is_integer() else v for v in row]


def rows(day, score=55.0):
    return [{"row_id": f"{day}|quant|{t}", "asof_date": day, "ticker": t, "engine": "quant",
             "engine_version": "0.1.0", "status": "OK", "raw_score": score, "prob_beat_spy_20d": score,
             "horizon_days": 20, "reason": "r", "data_cutoff": "2026-12-03", "run_id": "R", "created_utc": "T"}
            for t in ("NVDA", "MU")]


def test_append_then_rerun_preserves_original():
    s = FakeSheet()
    assert write_scores(rows("2026-12-04"), s) == {"updated": 0, "added": 2, "preserved": 0}
    assert write_scores(rows("2026-12-05"), s) == {"updated": 0, "added": 2, "preserved": 0}
    assert write_scores(rows("2026-12-04", score=60.0), s) == {"updated": 0, "added": 0, "preserved": 2}
    assert sorted(s.grid) == [1, 2, 3, 4, 5]                 # no duplicates, no blank rows
    assert s.grid[2][COLUMNS.index("raw_score")] == 55


def test_wrong_header_writes_nothing():
    s = FakeSheet(header=["something", "else"])
    with pytest.raises(RuntimeError, match="header"):
        write_scores(rows("2026-12-04"), s)
    assert sorted(s.grid) == [1]


def test_empty_scores_are_written_as_blank():
    s = FakeSheet()
    r = rows("2026-12-04")
    r[0].update(status="NO_DATA", raw_score=None, prob_beat_spy_20d=None)
    write_scores(r, s)
    assert s.grid[2][COLUMNS.index("prob_beat_spy_20d")] == ""


class AppendSheet:
    """A generic tab with a server-side append, like the real Sheets API."""

    def __init__(self, cols):
        self.rows = [list(cols)]
        self.appended = []

    def get(self, a1):
        if a1.endswith("1:B1") or a1.endswith("A1:B1"):
            return [self.rows[0]]
        if "!A2:A" in a1:
            return [[r[0]] for r in self.rows[1:]]
        return [list(r) for r in self.rows[1:]]

    def put_many(self, updates):
        raise AssertionError("new rows must go through append")

    def append(self, a1, values):
        self.appended.append(values)
        self.rows.extend(list(v) for v in values)


def test_generic_rows_are_appended_server_side_and_collisions_are_caught():
    from lab.sheet_writer import write_rows
    s = AppendSheet(["id", "v"])
    assert write_rows("X", ["id", "v"], [{"id": "a", "v": 1}], "id", s) == {"updated": 0, "added": 1}
    assert s.appended == [[["a", 1]]]

    class Racing(AppendSheet):       # another job appends the same ID between our read and our write
        def append(self, a1, values):
            self.rows.append(["b", 9])
            super().append(a1, values)
    r = Racing(["id", "v"])
    with pytest.raises(RuntimeError, match="read-back"):
        write_rows("X", ["id", "v"], [{"id": "b", "v": 2}], "id", r)


def test_duplicate_ids_in_one_write_are_refused():
    from lab.sheet_writer import write_rows
    s = AppendSheet(["id", "v"])
    with pytest.raises(RuntimeError, match="duplicate"):
        write_rows("X", ["id", "v"], [{"id": "a", "v": 1}, {"id": "a", "v": 2}], "id", s)
    assert s.rows == [["id", "v"]]
