"""Score an ordered feature row using a hash-pinned local LightGBM model; never fit."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

# Load the native LightGBM runtime before NumPy/pandas on Windows.
import lightgbm as lgb
import numpy as np


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def score(artifact: Path, request: Path, expected_sha256: str) -> dict:
    manifest = json.loads((artifact / "manifest.json").read_text())
    model_path = artifact / "model.txt"
    actual = sha256(model_path)
    if actual != expected_sha256 or actual != manifest["model_sha256"]:
        raise ValueError("Model SHA-256 does not match the approved file")
    row = json.loads(request.read_text())
    if row["feature_names"] != manifest["feature_names"]:
        raise ValueError("Feature order does not match the saved model")
    if not row["data_cutoff"] < row["asof_date"] < "2026-12-07":
        raise ValueError("Research score must use prior data and precede the locked holdout")
    values = np.array([[np.nan if v is None else v for v in row["values"]]], dtype=float)
    if values.shape[1] != len(manifest["feature_names"]) or np.isinf(values).any():
        raise ValueError("Invalid feature values")
    booster = lgb.Booster(model_file=str(model_path))
    if booster.feature_name() != manifest["feature_names"]:
        raise ValueError("Model feature schema differs from manifest")
    p = float(booster.predict(values, num_threads=2)[0])
    return {"ticker": row["ticker"], "asof_date": row["asof_date"],
            "data_cutoff": row["data_cutoff"], "raw_model_score": p,
            "score_0_100": round(100 * p, 4), "model_sha256": actual,
            "interpretation": "Uncalibrated research model output; not a proven probability"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(score(args.artifact, args.request, args.expected_sha256), indent=2))


if __name__ == "__main__":
    main()
