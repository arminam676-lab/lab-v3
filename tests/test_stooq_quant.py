"""Temporal boundaries, unsafe archives and saved-model identity are research safety checks."""
import json
from pathlib import Path
import subprocess
import sys
import zipfile

import lightgbm as lgb
import numpy as np
import pandas as pd
import pytest

from lab.research.score_saved_quant import score, sha256
from lab.research.stooq_quant import (HOLDOUT, archive_members, independent_dates,
                                      load_archive, make_labels, read_bars, yearly_splits)


def test_world_archive_is_rejected_before_training(tmp_path):
    archive = tmp_path / "world.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("data/daily/world/index/spx.txt", "untrusted text is never executed")
    with pytest.raises(ValueError, match="d_us_txt.zip"):
        load_archive(archive, ("SPY", "MSFT"))
    assert list(tmp_path.iterdir()) == [archive]


def test_ambiguous_symbol_is_rejected(tmp_path):
    archive = tmp_path / "duplicates.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("a/msft.us.txt", "")
        z.writestr("b/msft.us.txt", "")
    with zipfile.ZipFile(archive) as z, pytest.raises(ValueError, match="Ambiguous"):
        archive_members(z)


def test_stooq_vol_header_and_holdout_clipping(tmp_path):
    archive = tmp_path / "us.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("msft.us.txt", "<TICKER>,<PER>,<DATE>,<TIME>,<OPEN>,<HIGH>,<LOW>,<CLOSE>,<VOL>,<OPENINT>\n"
                   "MSFT.US,D,20261204,000000,100,102,99,101,100000,0\n"
                   "MSFT.US,D,20261207,000000,101,999,100,998,100000,0\n")
    with zipfile.ZipFile(archive) as z:
        bars = read_bars(z, "msft.us.txt")
    assert list(bars.index) == [pd.Timestamp("2026-12-04")]
    assert bars.iloc[0].volume == 100000


def test_label_excludes_overnight_gap_and_unmatured_and_missing_outcomes():
    cal = pd.bdate_range("2026-09-01", periods=50)
    spy = pd.DataFrame({c: 100.0 for c in ("open", "high", "low", "close", "volume")}, index=cal)
    stock = spy.copy()
    stock.loc[cal[1], "open"] = 120.0
    stock.loc[cal[20], "close"] = 110.0
    labels = make_labels({"SPY": spy, "MSFT": stock}, cal)
    assert labels.loc[cal[0], "MSFT"] == 0  # close-to-close would incorrectly be positive
    assert labels.iloc[-20:].isna().all().all()
    stock.loc[cal[8], "volume"] = 0
    assert pd.isna(make_labels({"SPY": spy, "MSFT": stock}, cal).loc[cal[0], "MSFT"])


def test_walk_forward_purges_outcome_ends_and_embargoes_five_sessions():
    cal = pd.bdate_range("2016-01-01", "2026-12-04")
    folds = list(yearly_splits(cal, cal[:-20]))
    assert len(folds) == 4
    for train_end, days in folds:
        train_pos, test_pos = cal.get_loc(train_end), cal.get_loc(days[0])
        assert test_pos - train_pos - 1 == 25
        assert test_pos - (train_pos + 20) - 1 == 5
        assert cal[cal.get_loc(days[-1]) + 20] < pd.Timestamp(HOLDOUT)
    chosen = independent_dates(pd.DatetimeIndex(np.concatenate([d.values for _, d in folds])), cal)
    assert all(cal.get_loc(b) - cal.get_loc(a) >= 20 for a, b in zip(chosen, chosen[1:]))


def test_saved_model_fresh_process_and_hash_tampering(tmp_path):
    X = pd.DataFrame(np.random.default_rng(7).normal(size=(100, 3)), columns=["a", "b", "c"])
    y = (X.a > 0).astype(int)
    booster = lgb.train({"objective": "binary", "num_threads": 1, "verbosity": -1}, lgb.Dataset(X, y), 5)
    model = tmp_path / "model.txt"
    booster.save_model(str(model))
    digest = sha256(model)
    (tmp_path / "manifest.json").write_text(json.dumps({"model_sha256": digest, "feature_names": list(X.columns)}))
    request = tmp_path / "row.json"
    row = {"ticker": "MSFT", "data_cutoff": "2026-12-04", "asof_date": "2026-12-05",
           "feature_names": list(X.columns), "values": X.iloc[0].tolist()}
    request.write_text(json.dumps(row))
    fresh = subprocess.run([sys.executable, "-m", "lab.research.score_saved_quant", "--artifact", str(tmp_path),
                            "--request", str(request), "--expected-sha256", digest],
                           check=True, capture_output=True, text=True, timeout=60)
    assert json.loads(fresh.stdout)["raw_model_score"] == pytest.approx(booster.predict(X.iloc[:1])[0], abs=1e-12)
    row["feature_names"].reverse()
    request.write_text(json.dumps(row))
    with pytest.raises(ValueError, match="Feature order"):
        score(tmp_path, request, digest)
    model.write_text(model.read_text() + "\nTAMPERED\n")
    with pytest.raises(ValueError, match="SHA-256"):
        score(tmp_path, request, digest)
