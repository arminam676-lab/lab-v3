"""Offline, zero-service-cost Stooq Alpha158 research. No Sheet or book writes.

Run sample first, then train with the same archive. All generated files stay in outputs/.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time
import zipfile

# Required import order for the pinned Windows native runtime (see technician log).
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss, roc_auc_score

from lab.engines.quant import HORIZON, LGB_PARAMS, dump_qlib, qlib_features
from lab.research.score_saved_quant import sha256
from lab.validation import EMBARGO_DAYS, PLACEBO_ALERT_AUC, independent_periods, shuffled_answers

ROOT = Path(__file__).resolve().parents[2]
START, END, HOLDOUT = "2016-01-01", "2026-12-04", "2026-12-07"
ROUNDS = 100
SAMPLE = ("SPY", "MSFT", "AAPL", "NVDA")
# Fixed before inspecting any performance. Cross-sector convenience sample, not historical membership.
UNIVERSE = tuple("AAPL MSFT AMZN META NVDA AVGO AMD INTC MU TSM ORCL IBM CSCO QCOM TXN "
                 "LLY PFE NVO JNJ MRK ABBV AMGN UNH CVS TMO ABT GILD BMY "
                 "JPM BAC WFC C GS MS BLK AXP V MA "
                 "XOM CVX COP SLB CAT DE GE HON UPS UNP LMT RTX BA "
                 "WMT COST TGT HD LOW MCD SBUX NKE KO PEP PG CL "
                 "NEE DUK SO DLR AMT PLD DIS CMCSA TTWO CACI BWXT COHR FN TGTX NBIS".split())
DELISTED_PROBES = ("LEH", "ENRNQ", "SIVBQ", "FRCB", "ATVI", "TWTR")
BAR_FIELDS = ["open", "high", "low", "close", "volume"]


def write_json(path: Path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def archive_members(z: zipfile.ZipFile, requested=None) -> dict[str, str]:
    result = {}
    for name in z.namelist():
        basename = name.replace("\\", "/").rsplit("/", 1)[-1].lower()
        if basename.endswith(".us.txt"):
            ticker = basename[:-7].upper()
            if requested is not None and ticker not in requested:
                continue
            if ticker in result:
                raise ValueError(f"Ambiguous duplicate US symbol: {ticker}")
            result[ticker] = name
    return result


def read_bars(z: zipfile.ZipFile, member: str) -> pd.DataFrame:
    # Never extract an archive's paths or execute content from it.
    with z.open(member) as stream:
        df = pd.read_csv(stream)
    df.columns = [str(c).strip("<>").lower() for c in df.columns]
    df = df.rename(columns={"vol": "volume"})
    required = {"date", *BAR_FIELDS}
    if not required.issubset(df.columns):
        raise ValueError(f"Missing OHLCV columns in {member}")
    if "per" in df and not df["per"].astype(str).eq("D").all():
        raise ValueError(f"Non-daily rows in {member}")
    df.index = pd.to_datetime(df.pop("date").astype(str), format="%Y%m%d", errors="raise")
    if df.index.has_duplicates or not df.index.is_monotonic_increasing:
        raise ValueError(f"Duplicate or unsorted dates in {member}")
    df = df.loc[START:END, BAR_FIELDS].apply(pd.to_numeric, errors="raise")
    if df.empty:
        return df
    p = df[["open", "high", "low", "close"]]
    valid = (np.isfinite(df).all(axis=1) & (p > 0).all(axis=1) & (df.volume >= 0)
             & (df.high >= p.max(axis=1)) & (df.low <= p.min(axis=1)))
    if not valid.all():
        raise ValueError(f"Invalid OHLCV bars in {member}: {int((~valid).sum())}")
    if df.index.max() >= pd.Timestamp(HOLDOUT):
        raise ValueError("Locked holdout entered price panel")
    return df


def load_archive(path: Path, tickers, require_all=True) -> tuple[dict, list, dict]:
    history, coverage = {}, []
    with zipfile.ZipFile(path) as z:
        members = archive_members(z, set(tickers) | set(DELISTED_PROBES))
        missing = [t for t in tickers if t not in members]
        if missing and require_all:
            raise ValueError(f"Archive missing required US files {missing}. Need d_us_txt.zip, not d_world_txt.zip")
        for ticker in tickers:
            if ticker not in members:
                coverage.append({"ticker": ticker, "rows": 0, "status": "file_missing"})
                continue
            bars = read_bars(z, members[ticker])
            if not bars.empty:
                history[ticker] = bars
            coverage.append({"ticker": ticker, "member": members[ticker], "rows": len(bars),
                             "status": "loaded" if len(bars) else "no_rows_in_date_range",
                             "first": str(bars.index.min().date()) if len(bars) else None,
                             "last": str(bars.index.max().date()) if len(bars) else None})
        probes = {}
        for ticker in DELISTED_PROBES:
            if ticker not in members:
                probes[ticker] = {"present": False}
            else:
                b = read_bars(z, members[ticker])
                probes[ticker] = {"present": True, "rows_in_date_range": len(b),
                                  "first": str(b.index.min().date()) if len(b) else None,
                                  "last": str(b.index.max().date()) if len(b) else None}
    spy = history.get("SPY")
    if spy is None:
        raise ValueError("Archive has no SPY prices")
    if spy.empty or spy.index.max() < pd.Timestamp(END) - pd.Timedelta(days=5):
        raise ValueError("SPY is empty or stale")
    cal = spy.index
    for row in coverage:
        if row["ticker"] not in history:
            continue
        bars = history[row["ticker"]]
        row["missing_spy_sessions"] = int(len(cal.difference(bars.index)))
        row["interior_missing_spy_sessions"] = int(len(cal[(cal >= bars.index.min()) &
                                                         (cal <= bars.index.max())].difference(bars.index)))
        row["zero_volume_sessions"] = int(bars.volume.eq(0).sum())
        row["absolute_close_moves_over_50pct"] = int(bars.close.pct_change(fill_method=None).abs().gt(0.5).sum())
    return history, coverage, probes


def make_labels(history: dict, cal: pd.DatetimeIndex) -> pd.DataFrame:
    """Features at close t; enter open t+1; exit close t+20 (20 entry-inclusive sessions)."""
    spy = history["SPY"].reindex(cal)
    spy_return = spy.close.shift(-HORIZON) / spy.open.shift(-1) - 1
    labels = {}
    for ticker, bars in history.items():
        if ticker == "SPY":
            continue
        b = bars.reindex(cal)
        # Missing or zero-volume sessions cannot silently become stale tradable prices.
        traded = b[BAR_FIELDS].notna().all(axis=1) & b.volume.gt(0)
        full_path = traded.iloc[::-1].rolling(HORIZON + 1).sum().iloc[::-1].eq(HORIZON + 1)
        excess = b.close.shift(-HORIZON) / b.open.shift(-1) - 1 - spy_return
        labels[ticker] = (excess > 0).astype(float).where(excess.notna() & full_path)
    result = pd.DataFrame(labels, index=cal)
    result.index.name = "datetime"
    result.columns.name = "instrument"
    return result


def yearly_splits(cal: pd.DatetimeIndex, known: pd.DatetimeIndex):
    """Expanding walk-forward, 25 *actual SPY sessions* excluded before each test year."""
    for year in range(2023, 2027):
        test = known[known.year == year]
        if test.empty:
            continue
        start_pos = cal.get_loc(test[0])
        train_end = cal[start_pos - HORIZON - EMBARGO_DAYS - 1]
        yield train_end, test


def metrics(y, p):
    if y.nunique() != 2:
        raise ValueError("Evaluation needs both classes")
    return {"auc": float(roc_auc_score(y, p)), "brier": float(brier_score_loss(y, p)),
            "n_rows": len(y), "positive_rate": float(y.mean())}


def independent_dates(dates, cal):
    """Select forecast dates whose next-open-to-20th-close outcome windows do not overlap."""
    selected, last_position = [], -HORIZON
    for day in sorted(set(dates)):
        position = cal.get_loc(day)
        if position - last_position >= HORIZON:
            selected.append(day)
            last_position = position
    return pd.DatetimeIndex(selected)


def train(args):
    started = time.perf_counter()
    if sys.version_info[:2] != (3, 11):
        raise ValueError("Use Python 3.11 and requirements.txt")
    if not args.out.resolve().is_relative_to((ROOT / "outputs").resolve()):
        raise ValueError("Save artifacts under the Git-ignored outputs/ directory")
    args.out.mkdir(parents=True, exist_ok=False)
    sample, sample_coverage, _ = load_archive(args.archive, SAMPLE)
    if any(len(b) < 252 for b in sample.values()):
        raise ValueError("Sample needs at least one year of daily data per symbol")
    import exchange_calendars as xc
    expected = xc.get_calendar("XNYS").sessions_in_range(sample["SPY"].index[0], END).tz_localize(None)
    if not sample["SPY"].index.equals(expected):
        raise ValueError("SPY calendar has missing or unexpected NYSE sessions")
    digest = sha256(args.archive)
    write_json(args.out / "sample-check.json", {"passed": True, "archive_sha256": digest,
                                               "coverage": sample_coverage})
    print("Sample passed: SPY, MSFT, AAPL, NVDA", flush=True)
    if args.sample_only:
        return
    # A broader batch is loaded only after the sample above passes all checks.
    history, coverage, probes = load_archive(args.archive, ("SPY", *UNIVERSE), require_all=False)
    universe = [t for t in UNIVERSE if t in history]
    if len(universe) < 40:
        raise ValueError("Need at least 40 stocks for the broader batch")
    cal = history["SPY"].index
    panel = {}
    for ticker in universe:
        b = history[ticker].reindex(cal).copy()  # no forward/back fills
        b.loc[b.volume.eq(0), BAR_FIELDS] = np.nan
        b["vwap"] = (b.high + b.low + b.close) / 3  # existing engine's HLC3 proxy, not actual VWAP
        b["factor"], b["spyclose"] = 1.0, history["SPY"].close
        panel[ticker] = b
    with tempfile.TemporaryDirectory(dir=args.out) as tmp:
        dump_qlib(cal, panel, Path(tmp))
        data = qlib_features(Path(tmp), cal[0], cal[-1])
    X = data.drop(columns="EXCESS20")  # discard the engine's old close-to-close label
    if X.shape[1] != 158:
        raise ValueError(f"Expected Alpha158, got {X.shape[1]} features")
    labels = make_labels(history, cal)
    y = labels.stack(future_stack=True).reindex(X.index)
    # Require 60 consecutive traded sessions for the longest Alpha158 lookback.
    warm = pd.DataFrame({t: panel[t].close.notna().rolling(60).sum().eq(60) for t in universe})
    warm.index.name, warm.columns.name = "datetime", "instrument"
    usable = warm.stack(future_stack=True).reindex(X.index).fillna(False)
    X, y = X.loc[usable], y.loc[usable]
    dates = X.index.get_level_values("datetime")
    known = cal[:-HORIZON]
    params = dict(LGB_PARAMS, force_col_wise=True)
    reports, predictions = [], []
    placebo_labels = {k: shuffled_answers(y, k) for k in (1, 2, 3)}
    for train_end, test_days in yearly_splits(cal, known):
        tr = (dates <= train_end) & y.notna().to_numpy()
        te = dates.isin(test_days) & y.notna().to_numpy()
        for yp in placebo_labels.values():
            te &= yp.notna().to_numpy()
        booster = lgb.train(params, lgb.Dataset(X.loc[tr], y.loc[tr]), num_boost_round=ROUNDS)
        p = booster.predict(X.loc[te], num_threads=2)
        result = metrics(y.loc[te], p)
        placebo_predictions, placebo_rows = [], {}
        for k, yp in placebo_labels.items():
            ptr = tr & yp.notna().to_numpy()
            pb = lgb.train(params, lgb.Dataset(X.loc[ptr], yp.loc[ptr]), num_boost_round=ROUNDS)
            pp = pb.predict(X.loc[te], num_threads=2)
            placebo_predictions.append({"shift": k, **metrics(yp.loc[te], pp)})
            placebo_rows[f"placebo_{k}_label"] = yp.loc[te]
            placebo_rows[f"placebo_{k}_score"] = pp
        test_first = cal.get_loc(test_days[0])
        last_train = cal.get_loc(train_end)
        assert test_first - last_train - 1 == HORIZON + EMBARGO_DAYS
        assert cal[last_train + HORIZON] < test_days[0]
        assert cal[cal.get_loc(test_days[-1]) + HORIZON] < pd.Timestamp(HOLDOUT)
        report = {"train_end_feature_date": str(train_end.date()),
                  "train_end_outcome_date": str(cal[last_train + HORIZON].date()),
                  "test_first_feature_date": str(test_days[0].date()),
                  "test_last_feature_date": str(test_days[-1].date()),
                  "test_last_outcome_date": str(cal[cal.get_loc(test_days[-1]) + HORIZON].date()),
                  "gap_sessions": HORIZON + EMBARGO_DAYS,
                  "train_rows": int(tr.sum()), "test_sessions": len(test_days),
                  "full_nonoverlapping_20_session_periods": len(test_days) // HORIZON,
                  "repo_approximate_blocks": independent_periods(test_days, HORIZON),
                  **result, "placebos": placebo_predictions}
        reports.append(report)
        predictions.append(pd.DataFrame({"label": y.loc[te], "score": p,
                                         "training_base_rate": float(y.loc[tr].mean()), **placebo_rows}))
        print(json.dumps(report), flush=True)
    if not reports:
        raise ValueError("No historical test windows")
    oos = pd.concat(predictions).sort_index()
    oos.to_csv(args.out / "unseen-predictions.csv")
    final = y.notna().to_numpy() & dates.isin(known)
    booster = lgb.train(params, lgb.Dataset(X.loc[final], y.loc[final]), num_boost_round=ROUNDS)
    model = args.out / "model.txt"
    booster.save_model(str(model))
    cutoff = cal[-1]
    score_date = cutoff + pd.Timedelta(days=1)
    if not cutoff < score_date < pd.Timestamp(HOLDOUT):
        raise ValueError("Score must precede the locked holdout")
    row = X.loc[(cutoff, "MSFT")]
    request = {"ticker": "MSFT", "data_cutoff": str(cutoff.date()), "asof_date": str(score_date.date()),
               "feature_names": list(X.columns),
               "values": [None if pd.isna(v) else float(v) for v in row]}
    write_json(args.out / "score-request.json", request)
    summary = metrics(oos.label, oos.score)
    summary["mean_fold_auc"] = float(np.mean([r["auc"] for r in reports]))
    summary["placebos_pooled"] = [{"shift": k, **metrics(oos[f"placebo_{k}_label"],
                                                          oos[f"placebo_{k}_score"])} for k in (1, 2, 3)]
    summary["coin_flip_brier"] = float(brier_score_loss(oos.label, np.full(len(oos), 0.5)))
    summary["training_base_rate_brier"] = float(brier_score_loss(oos.label, oos.training_base_rate))
    disjoint = independent_dates(oos.index.get_level_values("datetime"), cal)
    independent = oos.loc[oos.index.get_level_values("datetime").isin(disjoint)]
    independent_summary = metrics(independent.label, independent.score)
    independent_summary["placebos"] = [{"shift": k, **metrics(independent[f"placebo_{k}_label"],
                                                              independent[f"placebo_{k}_score"])} for k in (1, 2, 3)]
    placebo_mean = float(np.mean([p["auc"] for r in reports for p in r["placebos"]]))
    manifest = {"created_utc": datetime.now(timezone.utc).isoformat(),
                "model_sha256": sha256(model), "archive_sha256": digest,
                "requirements_sha256": sha256(ROOT / "requirements.txt"),
                "training_script_sha256": sha256(Path(__file__)),
                "python": platform.python_version(), "lightgbm": lgb.__version__,
                "feature_names": list(X.columns), "params": params, "rounds": ROUNDS,
                "price_start": str(cal[0].date()), "price_end": str(cutoff.date()),
                "stocks_requested": len(UNIVERSE), "stocks_with_training_rows":
                int(X.loc[final].index.get_level_values("instrument").nunique()),
                "final_training_rows": int(final.sum()),
                "final_last_feature_date": str(known[-1].date()),
                "final_last_outcome_date": str(cal[-1].date()),
                "unseen": summary, "folds": reports, "placebo_mean_fold_auc": placebo_mean,
                "independent_20_session_periods": len(disjoint),
                "independent_forecast_dates": [str(d.date()) for d in disjoint],
                "independent_results": independent_summary,
                "placebo_alert": placebo_mean > PLACEBO_ALERT_AUC,
                "full_nonoverlapping_20_session_periods": sum(r["full_nonoverlapping_20_session_periods"] for r in reports),
                "coverage": coverage, "delisted_probes_present": probes,
                "data_policy": {"source": "https://stooq.com/db/d/?b=d_us_txt",
                                "terms": "https://stooq.com/db/h/",
                                "permission": "Personal use only; commercial use prohibited",
                                "filling": "None. Missing and zero-volume bars stay missing",
                                "adjustments": "Provider snapshot consumed as supplied; no extra adjustment or fabricated factors",
                                "adjustment_factor_history": "Not supplied; dividend methodology and point-in-time vintages unverified",
                                "benchmark": "SPY ETF OHLCV, not the cash S&P 500 index"},
                "limitations": ["Today's convenience universe: survivorship and selection bias remain",
                                "Delisted probes are a coverage audit, not a complete historical constituent universe",
                                "Provider-adjusted snapshot; adjustment factors and point-in-time vintages not supplied",
                                "HLC3 is the existing engine's VWAP proxy",
                                "Overlapping daily outcomes and correlated stocks are not independent observations",
                                "Raw LightGBM output is not a calibrated probability",
                                "Historical results do not approve deployment"],
                "cost_gbp": 0}
    write_json(args.out / "manifest.json", manifest)
    fresh = subprocess.run([sys.executable, "-m", "lab.research.score_saved_quant", "--artifact", str(args.out),
                            "--request", str(args.out / "score-request.json"),
                            "--expected-sha256", manifest["model_sha256"]],
                           cwd=ROOT, check=True, capture_output=True, text=True, timeout=120)
    reloaded = json.loads(fresh.stdout)
    if not np.isclose(reloaded["raw_model_score"], booster.predict(row.to_frame().T, num_threads=2)[0], atol=1e-12, rtol=0):
        raise ValueError("Fresh-process score differs from original model")
    write_json(args.out / "reloaded-score.json", reloaded)
    manifest["elapsed_seconds"] = time.perf_counter() - started
    manifest["fresh_process_reload_verified"] = True
    write_json(args.out / "manifest.json", manifest)
    (args.out / "environment.txt").write_text(subprocess.check_output([sys.executable, "-m", "pip", "freeze"], text=True))
    print(json.dumps({"unseen": summary, "placebo_mean_fold_auc": placebo_mean,
                      "reloaded_score": reloaded, "elapsed_seconds": manifest["elapsed_seconds"]}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sample-only", action="store_true")
    args = parser.parse_args()
    train(args)


if __name__ == "__main__":
    main()
