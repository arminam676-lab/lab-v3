"""Quant engine v0.1: Microsoft Qlib's Alpha158 price signals + a LightGBM tree model.

How it works, in plain words:
1. Take each stock's daily prices (open, high, low, close, volume), in US dollars.
2. Qlib turns them into its 158 standard signals (momentum, volatility, volume patterns, ...).
3. A LightGBM tree model learns which signal patterns came before a stock beat the S&P 500
   over the next 20 trading days. It only learns from days whose 20-day result was already known.
4. For the latest day it gives each stock a probability (0-100) of beating the S&P 500.

Rough first version: trained only on the Sheet's ~2 years of our own holdings. Retrained on
WRDS (thousands of stocks, decades) later. The validation AUC is shown in every reason line,
so a weak model is visible (0.50 = no better than chance).
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from lab.engines.base import Engine

HORIZON = 20          # trading days ahead
VALID_DAYS = 60       # most recent label-known days kept aside to check the model
EMBARGO = HORIZON     # gap between training and checking periods, so their 20-day windows don't overlap
MAX_STALE_DAYS = 5    # calendar days the newest price may lag behind the scoring date
SPY = "SPY"
FX = "CURRENCY:GBPUSD"

LGB_PARAMS = dict(objective="binary", learning_rate=0.05, num_leaves=15, min_data_in_leaf=50,
                  feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, lambda_l2=1.0,
                  seed=7, deterministic=True, verbose=-1, num_threads=2)


def _inst(ticker: str) -> str:
    return re.sub(r"[^A-Z0-9]", "_", ticker.upper())


def build_panel(history: dict[str, pd.DataFrame], holdings: list[dict], cutoff: pd.Timestamp):
    """USD daily bars for every holding with full OHLCV, on the US (SPY) trading calendar, up to cutoff."""
    spy = history[SPY].loc[:cutoff]
    cal = spy.index
    fx = history[FX]["close"].reindex(cal, method="ffill") if FX in history else None
    panel, skipped = {}, {}
    for h in holdings:
        t, src = h["ticker"], h.get("price_ticker", "")
        df = history.get(src)
        if df is None:
            skipped[t] = "no price history in the Sheet"
            continue
        if df[["open", "high", "low", "volume"]].isna().all().any():
            skipped[t] = "history has closing prices only (needs open/high/low/volume)"
            continue
        df = df.loc[:cutoff].reindex(cal, method="ffill", limit=3)
        if h.get("currency") == "GBX":
            if fx is None:
                skipped[t] = "no GBP/USD history to convert pence to dollars"
                continue
            for c in ("open", "high", "low", "close"):
                df[c] = df[c] / 100.0 * fx
        df["vwap"] = (df["high"] + df["low"] + df["close"]) / 3.0
        df["spyclose"] = spy["close"]
        df["factor"] = 1.0
        panel[t] = df
    return cal, panel, skipped


def dump_qlib(cal: pd.DatetimeIndex, panel: dict[str, pd.DataFrame], root: Path) -> None:
    """Write the panel in Qlib's own on-disk format (calendar, instrument list, float32 .bin per field)."""
    (root / "calendars").mkdir(parents=True)
    (root / "instruments").mkdir()
    (root / "calendars" / "day.txt").write_text("\n".join(d.strftime("%Y-%m-%d") for d in cal) + "\n")
    lines = []
    for t, df in panel.items():
        inst = _inst(t)
        valid = df["close"].dropna()
        if valid.empty:
            continue
        first, last = valid.index[0], valid.index[-1]
        lines.append(f"{inst}\t{first:%Y-%m-%d}\t{last:%Y-%m-%d}")
        d = root / "features" / inst.lower()
        d.mkdir(parents=True)
        start = cal.get_loc(first)
        sub = df.loc[first:last]
        for f in ("open", "high", "low", "close", "volume", "vwap", "factor", "spyclose"):
            arr = np.hstack([[start], sub[f].to_numpy(dtype="float64")]).astype("<f")
            arr.tofile(d / f"{f}.day.bin")
    (root / "instruments" / "all.txt").write_text("\n".join(lines) + "\n")


def qlib_features(root: Path, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """Qlib's Alpha158 signals plus the 20-day excess return over SPY (the thing we predict)."""
    import qlib
    from qlib.contrib.data.handler import Alpha158

    qlib.init(provider_uri=str(root), region="us", kernels=1, logging_level="ERROR")
    label = ([f"Ref($close, -{HORIZON})/$close - Ref($spyclose, -{HORIZON})/$spyclose"], ["EXCESS20"])
    handler = Alpha158(instruments="all", start_time=start, end_time=end, label=label,
                       infer_processors=[], learn_processors=[])
    df = handler.fetch(col_set=["feature", "label"])
    df.columns = [c[1] for c in df.columns]
    return df.replace([np.inf, -np.inf], np.nan)


class QuantEngine(Engine):
    name = "quant"
    version = "0.1.0"

    def __init__(self, history: dict[str, pd.DataFrame] | None = None):
        self._history = history  # tests pass history in; live runs read the Sheet

    def _load_history(self) -> dict[str, pd.DataFrame]:
        if self._history is None:
            from lab.data.history import fetch_values, parse_history
            self._history = parse_history(fetch_values())
        return self._history

    def score(self, asof_date: str, holdings: list[dict]) -> list[dict]:
        import lightgbm as lgb
        from sklearn.metrics import roc_auc_score

        history = self._load_history()
        asof = pd.Timestamp(asof_date)
        if SPY not in history:
            return [self.row(asof_date, h["ticker"], "NO_DATA", reason="no S&P 500 (SPY) history") for h in holdings]
        spy_dates = history[SPY].index[history[SPY].index < asof]
        if len(spy_dates) == 0:
            return [self.row(asof_date, h["ticker"], "NO_DATA", reason="no history before this date") for h in holdings]
        cutoff = spy_dates[-1]
        cutoff_s = cutoff.strftime("%Y-%m-%d")
        if (asof - cutoff).days > MAX_STALE_DAYS:
            return [self.row(asof_date, h["ticker"], "NO_DATA", reason=f"price history stale (last {cutoff_s})",
                             data_cutoff=cutoff_s) for h in holdings]

        cal, panel, skipped = build_panel(history, holdings, cutoff)
        with tempfile.TemporaryDirectory() as tmp:
            dump_qlib(cal, panel, Path(tmp))
            data = qlib_features(Path(tmp), cal[0], cutoff)

        dates = data.index.get_level_values("datetime")
        label_known = cal[: max(0, len(cal) - HORIZON)]   # days whose 20-day result is already known
        if len(label_known) < VALID_DAYS + EMBARGO + 120:
            return [self.row(asof_date, h["ticker"], "NO_DATA", reason="not enough history to train",
                             data_cutoff=cutoff_s) for h in holdings]
        valid_start = label_known[-VALID_DAYS]
        train_end = label_known[-(VALID_DAYS + EMBARGO)]
        y = (data["EXCESS20"] > 0).astype(float).where(data["EXCESS20"].notna())
        X = data.drop(columns=["EXCESS20"])
        train = (dates <= train_end) & y.notna().to_numpy()
        valid = (dates >= valid_start) & (dates <= label_known[-1]) & y.notna().to_numpy()

        booster = lgb.train(LGB_PARAMS, lgb.Dataset(X[train], y[train]), num_boost_round=400,
                            valid_sets=[lgb.Dataset(X[valid], y[valid])],
                            callbacks=[lgb.early_stopping(30, verbose=False)])
        p_valid = booster.predict(X[valid], num_iteration=booster.best_iteration)
        auc = roc_auc_score(y[valid], p_valid) if y[valid].nunique() == 2 else float("nan")

        today = X[dates == cutoff]
        probs = booster.predict(today, num_iteration=booster.best_iteration) if len(today) else []
        by_inst = dict(zip(today.index.get_level_values("instrument"), probs))
        n_train = int(train.sum())

        rows = []
        for h in holdings:
            t = h["ticker"]
            if t in skipped:
                rows.append(self.row(asof_date, t, "NO_DATA", reason=skipped[t], data_cutoff=cutoff_s))
                continue
            p = by_inst.get(_inst(t))
            if p is None or np.isnan(p):
                rows.append(self.row(asof_date, t, "NO_DATA", reason=f"no complete signals on {cutoff_s}",
                                     data_cutoff=cutoff_s))
                continue
            rows.append(self.row(
                asof_date, t, "OK", prob=round(float(p) * 100, 1), data_cutoff=cutoff_s,
                reason=(f"Qlib Alpha158 + LightGBM; trained on {n_train} stock-days to {train_end:%Y-%m-%d}; "
                        f"check AUC {auc:.2f} (0.50 = chance); rough v0.1, small data")))
        return rows
