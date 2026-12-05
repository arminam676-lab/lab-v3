"""Offline registered comparison; unchanged MacroEngine versus historical mean.

Requires existing local Stooq archive, prior 78-stock manifest and public VIX CSV.
No downloads, Sheet access, production writes, model search or portfolio simulation.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import time
import zipfile

# The existing Windows runtime requires LightGBM before numpy/statsmodels imports.
import lightgbm  # noqa: F401
import numpy as np
import pandas as pd

from lab.engines.macro import MacroEngine, MIN_WINDOWS, REGIME_START
from lab.engines.quant import HORIZON, build_panel
from lab.data.fred import SERIES
from lab.experiment_register import load
from lab.validation import load_holdout, mature_training_dates

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = "20261205-macro-vs-history-78"
FIELDS = ["open", "high", "low", "close", "volume"]
VIX_SOURCE = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def read_inputs(archive, manifest, vix_file):
    prior = json.loads(Path(manifest).read_text())
    if sha256(archive) != prior["archive_sha256"]:
        raise ValueError("Stooq archive differs from the registered prior dataset")
    tickers = [r["ticker"] for r in prior["coverage"]]
    if len(tickers) != 79 or len(set(tickers)) != 79 or "SPY" not in tickers:
        raise ValueError("Expected exactly the prior 78 stocks plus SPY")
    start, _ = load_holdout()
    history = {}
    with zipfile.ZipFile(archive) as z:
        for row in prior["coverage"]:
            # Read known members in place; never extract archive paths.
            with z.open(row["member"]) as f:
                b = pd.read_csv(f)
            b.columns = [c.strip("<>").lower() for c in b.columns]
            b = b.rename(columns={"vol": "volume"})
            if not b["per"].eq("D").all():
                raise ValueError("Non-daily archive member")
            b.index = pd.to_datetime(b.pop("date").astype(str), format="%Y%m%d")
            b = b.loc[prior["price_start"]:prior["price_end"], FIELDS].apply(pd.to_numeric)
            if (not b.index.is_unique or not b.index.is_monotonic_increasing or b.empty
                    or b.index.max() >= pd.Timestamp(start)):
                raise ValueError("Invalid or holdout price calendar")
            p = b[FIELDS[:4]]
            if not (np.isfinite(b).all(axis=1) & p.gt(0).all(axis=1) & b.volume.ge(0)
                    & b.high.ge(p.max(axis=1)) & b.low.le(p.min(axis=1))).all():
                raise ValueError("Invalid OHLCV")
            if len(b) != row["rows"]:
                raise ValueError("Price coverage differs from prior manifest")
            history[row["ticker"]] = b
    raw = pd.read_csv(vix_file)
    vix = pd.Series(pd.to_numeric(raw.CLOSE).to_numpy(),
                    index=pd.to_datetime(raw.DATE, format="%m/%d/%Y"), name="VIXCLS")
    if not vix.index.is_unique or not vix.index.is_monotonic_increasing:
        raise ValueError("VIX dates must be ordered and unique")
    vix = vix.loc[REGIME_START:prior["price_end"]]
    if vix.empty or not (np.isfinite(vix) & vix.gt(0)).all() or vix.index.max() >= pd.Timestamp(start):
        raise ValueError("Invalid or holdout VIX observations")
    import exchange_calendars as xc
    cal = history["SPY"].index
    expected = xc.get_calendar("XNYS").sessions_in_range(cal[0], cal[-1]).tz_localize(None)
    if not cal.equals(expected):
        raise ValueError("SPY calendar differs from NYSE sessions")
    return history, vix, prior


def historical_mean(history, holdings, cutoff, vix):
    """Same mature label/missing-VIX mask and target as the unchanged engine."""
    cal, panel, _ = build_panel(history, holdings, cutoff)
    mature = cal.isin(mature_training_dates(cal, HORIZON))
    available_vix = vix.reindex(cal, method="ffill").notna()
    means, counts = {}, {}
    for ticker, b in panel.items():
        fwd = b.close.shift(-HORIZON) / b.close - b.spyclose.shift(-HORIZON) / b.spyclose
        ok = fwd.notna() & available_vix & mature
        counts[ticker] = int(ok.sum())
        if ok.sum() >= MIN_WINDOWS:
            means[ticker] = float(fwd[ok].mean())
    return means, counts


def outcome_table(history):
    """Continuous next-open excess returns, with a complete unfilled price path."""
    cal = history["SPY"].index
    spy = history["SPY"].reindex(cal)
    spy_return = spy.close.shift(-HORIZON) / spy.open.shift(-1) - 1
    result = {}
    for ticker, bars in history.items():
        if ticker == "SPY":
            continue
        b = bars.reindex(cal)
        traded = b[FIELDS].notna().all(axis=1) & b.volume.gt(0)
        # Include signal close as well as all twenty entry-through-exit sessions.
        full = traded.iloc[::-1].rolling(HORIZON + 1).sum().iloc[::-1].eq(HORIZON + 1)
        excess = b.close.shift(-HORIZON) / b.open.shift(-1) - 1 - spy_return
        result[ticker] = excess.where(full)
    return pd.DataFrame(result, index=cal)


def forecast_dates(cal):
    first = cal.searchsorted(pd.Timestamp("2023-01-01"))
    start, _ = load_holdout()
    return [cal[i] for i in range(first, len(cal) - HORIZON, HORIZON)
            if cal[i + HORIZON] < pd.Timestamp(start)]


def metrics(scores, outcomes):
    scores, outcomes = pd.Series(scores), pd.Series(outcomes)
    rho = scores.rank().corr(outcomes.rank())
    positive = outcomes.gt(0)
    n1, n0 = int(positive.sum()), int((~positive).sum())
    auc = ((scores.rank()[positive].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)
           if n1 and n0 else None)
    if not np.isfinite(rho):
        raise ValueError("Undefined ranking correlation; retain as a failed experiment")
    return float(rho), float(auc) if auc is not None else None


def bootstrap(periods, draws=10000):
    """Paired circular moving-block bootstrap, preserving stock dependence."""
    values = periods[["macro_rho", "baseline_rho"]].to_numpy()
    n = len(values)
    if n < 3:
        raise ValueError("Need at least three periods for uncertainty")
    rng = np.random.default_rng(20261205)
    starts = rng.integers(n, size=(draws, (n + 2) // 3))
    idx = ((starts[:, :, None] + np.arange(3)) % n).reshape(draws, -1)[:, :n]
    samples = values[idx].mean(axis=1)
    return {"method": "paired circular moving-block bootstrap", "draws": draws,
            "block_periods": 3, "seed": 20261205,
            "macro_rho_ci95": np.quantile(samples[:, 0], [.025, .975]).tolist(),
            "baseline_rho_ci95": np.quantile(samples[:, 1], [.025, .975]).tolist(),
            "delta_rho_ci95": np.quantile(samples[:, 0] - samples[:, 1], [.025, .975]).tolist()}


def run(args):
    started = time.perf_counter()
    if not any(r["id"] == EXPERIMENT and r["event"] == "register" for r in load()):
        raise ValueError("Register the experiment before running")
    if MacroEngine.version != "0.1.1":
        raise ValueError("Engine version changed; register a new experiment")
    if not args.out.resolve().is_relative_to((ROOT / "outputs").resolve()):
        raise ValueError("Raw artifacts must remain in ignored outputs/")
    args.out.mkdir(parents=True, exist_ok=False)
    history, vix, prior = read_inputs(args.archive, args.manifest, args.vix)
    cal = history["SPY"].index
    holdings = [{"ticker": t, "price_ticker": t, "currency": "USD", "market": "US"}
                for t in history if t != "SPY"]
    actual = outcome_table(history)
    periods, predictions, exclusions = [], [], []
    coverage = []
    for ticker, b in history.items():
        coverage.append({"ticker": ticker, "rows": len(b), "first": str(b.index[0].date()),
                         "last": str(b.index[-1].date()), "missing_spy_sessions": len(cal.difference(b.index)),
                         "zero_volume": int(b.volume.eq(0).sum()),
                         "close_moves_over_50pct": int(b.close.pct_change(fill_method=None).abs().gt(.5).sum())})
    for cutoff in forecast_dates(cal):
        i = cal.get_loc(cutoff)
        decision, end = cal[i + 1], cal[i + HORIZON]
        truncated = {t: b.loc[:cutoff].copy() for t, b in history.items()}
        v = vix.loc[:cutoff]
        if v.empty or (cutoff - v.index[-1]).days > 5:
            raise ValueError(f"VIX unavailable/stale at {cutoff}")
        factors = {sid: (v if sid == "VIXCLS" else pd.Series(index=pd.DatetimeIndex([]), dtype=float))
                   for sid in SERIES}
        rows = MacroEngine(history=truncated, macro=factors).score(str(decision.date()), holdings)
        macro = {r["ticker"]: r["raw_score"] for r in rows if r["status"] == "RAW"}
        baseline, counts = historical_mean(truncated, holdings, cutoff, v)
        valid = []
        for h in holdings:
            t = h["ticker"]
            reasons = []
            if t not in macro:
                reasons.append("macro_unavailable")
            if t not in baseline:
                reasons.append("baseline_insufficient_mature_history")
            if not np.isfinite(actual.loc[cutoff, t]):
                reasons.append("incomplete_outcome_path")
            if reasons:
                exclusions.append({"cutoff": str(cutoff.date()), "ticker": t, "reasons": ";".join(reasons)})
            else:
                valid.append(t)
        if len(valid) < 5:
            raise ValueError(f"Fewer than five paired stocks at {cutoff}")
        y = actual.loc[cutoff, valid]
        m, ma = metrics({t: macro[t] for t in valid}, y)
        b, ba = metrics({t: baseline[t] for t in valid}, y)
        last_train = mature_training_dates(cal[:i + 1], HORIZON)[-1]
        train_end = cal[cal.get_loc(last_train) + HORIZON]
        assert train_end <= cutoff < decision <= end < pd.Timestamp(load_holdout()[0])
        if periods:
            assert pd.Timestamp(periods[-1]["outcome_end"]) < decision
        record = {"cutoff": str(cutoff.date()), "decision": str(decision.date()),
                  "outcome_end": str(end.date()), "n_stocks": len(valid),
                  "macro_rho": m, "baseline_rho": b, "delta_rho": m - b,
                  "macro_auc": ma, "baseline_auc": ba,
                  "last_training_feature": str(last_train.date()),
                  "last_training_outcome": str(train_end.date()), "last_vix": str(v.index[-1].date())}
        periods.append(record)
        for t in valid:
            predictions.append({"cutoff": record["cutoff"], "ticker": t, "macro_points": macro[t],
                                "baseline_expected": baseline[t], "excess_return": float(y[t]),
                                "mature_training_windows": counts[t]})
        # Checkpoint every period so a failed run leaves evidence, not a silent omission.
        write_json(args.out / "completed-periods.json", periods)
        print(f"{len(periods):02d} {cutoff.date()} -> {end.date()} paired_stocks={len(valid)}", flush=True)
    frame = pd.DataFrame(periods)
    uncertainty = bootstrap(frame)
    means = {k: float(frame[k].mean()) for k in ("macro_rho", "baseline_rho", "delta_rho", "macro_auc", "baseline_auc")}
    edge = uncertainty["macro_rho_ci95"][0] > 0 and uncertainty["delta_rho_ci95"][0] > 0
    result = {"experiment_id": EXPERIMENT, "status": "positive" if edge else "no_edge",
              "n_periods": len(frame), "n_paired_stock_periods": len(predictions),
              "n_exclusions": len(exclusions), "n_stocks_requested": len(holdings),
              "n_stocks_evaluated": len({r["ticker"] for r in predictions}),
              "min_stocks_per_period": int(frame.n_stocks.min()), "max_stocks_per_period": int(frame.n_stocks.max()),
              "first_cutoff": frame.cutoff.iloc[0], "last_cutoff": frame.cutoff.iloc[-1],
              "first_entry": frame.decision.iloc[0], "last_outcome": frame.outcome_end.iloc[-1],
              "means": means, "uncertainty": uncertainty,
              "years": {str(y): {"n_periods": len(g), **{k: float(g[k].mean()) for k in means}}
                        for y, g in frame.groupby(pd.to_datetime(frame.cutoff).dt.year)},
              "vix": {"source": VIX_SOURCE, "rows": len(vix), "first": str(vix.index[0].date()),
                      "last": str(vix.index[-1].date()), "missing_price_sessions": len(cal.difference(vix.index))},
              "provenance": {"archive_sha256": sha256(args.archive), "prior_manifest_sha256": sha256(args.manifest),
                             "vix_sha256": sha256(args.vix), "script_sha256": sha256(__file__),
                             "engine_sha256": sha256(ROOT / "lab/engines/macro.py"),
                             "protocol_sha256": sha256(ROOT / "docs/MACRO_BASELINE_PROTOCOL.md"),
                             "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                             "created_utc": datetime.now(timezone.utc).isoformat(), "python": platform.python_version(),
                             "numpy": np.__version__, "pandas": pd.__version__},
              "cost_gbp": 0, "elapsed_seconds": time.perf_counter() - started}
    frame.to_csv(args.out / "periods.csv", index=False)
    pd.DataFrame(predictions).to_csv(args.out / "predictions.csv", index=False)
    pd.DataFrame(exclusions).to_csv(args.out / "exclusions.csv", index=False)
    pd.DataFrame(coverage).to_csv(args.out / "coverage.csv", index=False)
    write_json(args.out / "result.json", result)
    print(json.dumps(result, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "manifest", "vix", "out"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    try:
        run(args)
    except Exception as exc:
        # Preserve failure evidence without overwriting an earlier output directory.
        print(f"EXPERIMENT FAILED: {type(exc).__name__}: {exc}", flush=True)
        raise


if __name__ == "__main__":
    main()
