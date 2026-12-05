"""Daily run: turn an engine's points into a TESTED probability, only when that's been earned.

Rules (all must hold, otherwise the row is left exactly as the engine wrote it):
- the engine has a file config/calibration/<engine>.json, which the back-test only writes for
  READY engines, and which a person reviews and commits by hand;
- the file was fitted on the SAME engine version that wrote today's row (a changed engine must be
  back-tested again);
- the row is RAW with points. OK rows (the quant engine's own model probability) are never touched.
"""
from __future__ import annotations

import json
from pathlib import Path

from lab.learning.calibration import predict_from_dict

CALIB_DIR = Path(__file__).resolve().parent.parent.parent / "config" / "calibration"


def load_calibrations(calib_dir: Path = CALIB_DIR) -> dict[str, dict]:
    if not calib_dir.is_dir():
        return {}
    cals = {}
    for f in sorted(calib_dir.glob("*.json")):
        d = json.loads(f.read_text())
        if d.get("engine") != f.stem:
            raise ValueError(f"{f.name} says engine {d.get('engine')!r}; file name and engine must match")
        cals[f.stem] = d
    return cals


def apply_calibrations(rows: list[dict], cals: dict[str, dict]) -> list[dict]:
    """Return new rows; a RAW row becomes OK with a tested probability when the rules above hold."""
    out = []
    for r in rows:
        c = cals.get(r["engine"])
        raw = r.get("raw_score")
        if (c is None or r["status"] != "RAW" or not isinstance(raw, (int, float))
                or str(c["engine_version"]) != str(r["engine_version"])):
            out.append(r)
            continue
        prob = float(predict_from_dict(c["prob"], [raw])[0])
        note = (f"; tested probability {prob:g}% from back-test of {c['rows']} rows "
                f"({c['first_day']} to {c['last_day']}, skill {c['skill']})")
        out.append(dict(r, status="OK", prob_beat_spy_20d=prob, reason=str(r["reason"]) + note))
    return out
