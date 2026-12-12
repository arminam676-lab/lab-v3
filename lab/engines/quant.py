"""Quant engine v0.1: Microsoft Qlib's Alpha158 price signals + a LightGBM tree model.

How it works, in plain words:
1. Take each stock's daily prices (open, high, low, close, volume), in US dollars.
2. Qlib turns them into its 158 standard signals (momentum, volatility, volume patterns, ...).
3. A LightGBM tree model learns which signal patterns came before a stock beat the S&P 500
   over the next 20 trading days. It only learns from days whose 20-day result was already known.
4. For the latest day it gives each stock a probability (0-100) of beating the S&P 500.

Honest checking (v0.2, see fit_honestly): settings are chosen on purged walk-forward windows,
the score shown is from a later window never used to choose anything, a placebo run on
shuffled answers must come out near 0.50, and the final model learns only from days whose
answers matured before the locked holdout. Rough version: trained only on the Sheet's ~2 years of our own holdings;
retrained on a broad free universe or WRDS later.
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from lab.engines.base import Engine

HORIZON = 20          # trading days ahead
TUNE_WINDOWS = 3      # purged walk-forward windows used to choose the number of trees
TUNE_DAYS = 30        # label-known days per tuning window
REPORT_DAYS = 40      # newest label-known days, never used to choose anything: the honest check
MIN_TRAIN_DAYS = 120  # trading days of training before the first tuning window
FEW_PERIODS = 10     # fewer separate 20-day periods than this: an AUC cannot be told from 0.50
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
    from lab.data.history import quarantined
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
        if quarantined(df, cutoff):
            skipped[t] = "latest price bar failed HISTORY quality checks"
            continue
        if df[["open", "high", "low", "volume"]].isna().all().any():
            skipped[t] = "history has closing prices only (needs open/high/low/volume)"
            continue
        df = df.loc[:cutoff].reindex(cal, method="ffill", limit=3)
        if h.get("currency") == "GBX":
            if fx is None or pd.isna(fx.loc[cutoff]):
                skipped[t] = "no valid GBP/USD close to convert pence to dollars"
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


def _auc(y: pd.Series, p) -> float:
    from sklearn.metrics import roc_auc_score
    return float(roc_auc_score(y, p)) if y.nunique() == 2 else float("nan")



def within_day_auc(y: pd.Series, p) -> tuple[float, int]:
    """Mean AUC computed separately on each day (stocks ranked against each other that day).

    This is what the combiner uses: it only ever ranks today's holdings against each other.
    The pooled AUC also rewards/penalises guessing whether the whole group beats the S&P 500
    on a given day, which the cards never use. Returns (mean AUC, number of days with both answers).
    """
    s = pd.Series(np.asarray(p, dtype=float), index=y.index)
    aucs = []
    for _, idx in y.groupby(level="datetime").groups.items():
        yd = y.loc[idx]
        if yd.nunique() == 2:
            aucs.append(_auc(yd, s.loc[idx]))
    return (float(np.mean(aucs)) if aucs else float("nan")), len(aucs)


def _train(X, y, rounds: int, valid=None):
    import lightgbm as lgb
    if valid is None:
        return lgb.train(LGB_PARAMS, lgb.Dataset(X, y), num_boost_round=rounds)
    return lgb.train(LGB_PARAMS, lgb.Dataset(X, y), num_boost_round=rounds,
                     valid_sets=[lgb.Dataset(*valid)], callbacks=[lgb.early_stopping(30, verbose=False)])


def placebo_auc(X: pd.DataFrame, y: pd.Series, train, test, rounds: int) -> float | None:
    """Average test AUC over 3 runs where every stock gets another stock's answers.
    An honest split gives about 0.50; a split that leaks gives clearly more."""
    from lab.validation import shuffled_answers
    if y.index.get_level_values("instrument").nunique() < 3:
        return None
    aucs = []
    for k in (1, 2, 3):
        yp = shuffled_answers(y, k)
        ok_tr, ok_te = train & yp.notna().to_numpy(), test & yp.notna().to_numpy()
        if yp[ok_tr].nunique() == 2 and yp[ok_te].nunique() == 2:
            b = _train(X[ok_tr], yp[ok_tr], rounds)
            aucs.append(_auc(yp[ok_te], b.predict(X[ok_te])))
    return float(np.mean(aucs)) if aucs else None


def fit_honestly(X: pd.DataFrame, y: pd.Series, label_known: pd.DatetimeIndex, placebo: bool = True) -> dict | None:
    """Choose settings on purged walk-forward windows, report on a later untouched window,
    then train the final model on all eligible pre-lock matured labels.

    1. TUNE: up to 3 windows of 30 label-known days. For each, train only on days ending
       HORIZON + EMBARGO (25) trading days before it and let early stopping pick the number of
       trees. Settings = median of those picks.
    2. REPORT: the last 40 label-known days, never used to choose anything. Train with the
       chosen settings on days ending 25 trading days before it; its AUC is the honest score.
    3. PLACEBO: repeat the report step with every stock given another stock's answers.
       It must come out near 0.50; if not, something leaks.
    4. FINAL: retrain on all label-known days (the newest days are no longer wasted).
    """
    from lab.validation import EMBARGO_DAYS, PLACEBO_ALERT_AUC, independent_periods, walk_forward

    gap = HORIZON + EMBARGO_DAYS
    tunes, report = walk_forward(label_known, n_windows=TUNE_WINDOWS, window=TUNE_DAYS, report=REPORT_DAYS,
                                 gap=gap, min_train=MIN_TRAIN_DAYS)
    if not tunes:
        return None
    dates = X.index.get_level_values("datetime")
    known = y.notna().to_numpy() & dates.isin(label_known)

    def rows(start, end):
        return (dates >= start) & (dates <= end) & known

    picks, tune_aucs = [], []
    for train_end, win in tunes:
        tr, te = rows(label_known[0], train_end), rows(win[0], win[-1])
        if y[tr].nunique() < 2 or y[te].nunique() < 2:
            continue
        b = _train(X[tr], y[tr], 400, valid=(X[te], y[te]))
        picks.append(max(10, b.best_iteration or 400))
        tune_aucs.append(_auc(y[te], b.predict(X[te], num_iteration=b.best_iteration)))
    if not picks:
        return None
    rounds = int(np.median(picks))

    out = {"rounds": rounds, "tune_windows": len(picks), "tune_auc": float(np.nanmean(tune_aucs)),
           "report_auc": None, "report_days": 0, "report_periods": 0, "report_within_day_auc": None,
           "placebo_auc": None, "leak_warning": False}
    if report is not None:
        train_end, win = report
        tr, te = rows(label_known[0], train_end), rows(win[0], win[-1])
        if y[tr].nunique() == 2 and y[te].nunique() == 2:
            b = _train(X[tr], y[tr], rounds)
            pred = b.predict(X[te])
            out["report_auc"] = _auc(y[te], pred)
            out["report_within_day_auc"], _ = within_day_auc(y[te], pred)
            out["report_days"] = len(win)
            out["report_periods"] = independent_periods(win, HORIZON)
            if placebo:
                out["placebo_auc"] = placebo_auc(X, y, tr, te, rounds)
                if out["placebo_auc"] is not None:
                    out["leak_warning"] = out["placebo_auc"] > PLACEBO_ALERT_AUC

    final = rows(label_known[0], label_known[-1])
    out["booster"] = _train(X[final], y[final], rounds)
    out["n_train"] = int(final.sum())
    out["train_end"] = label_known[-1]
    return out


def describe_fit(fit: dict) -> str:
    """One plain line for the reason column.

    The untouched check covers only a few separate 20-day periods, so say so next to the AUC:
    a value like 0.47 from 2 periods cannot be told apart from a coin flip (0.50).
    """
    parts = []
    if fit.get("leak_warning"):
        parts.append(f"LEAK WARNING: placebo AUC {fit['placebo_auc']:.2f} should be near 0.50")
    if fit.get("report_auc") is not None:
        wd = fit.get("report_within_day_auc")
        wd_s = f", within-day {wd:.2f}" if wd is not None and np.isfinite(wd) else ""
        n = fit.get("report_periods") or 0
        few = ": too few to tell from chance" if n < FEW_PERIODS else ""
        parts.append(f"untouched check AUC {fit['report_auc']:.2f} pooled{wd_s} (0.50 = chance) "
                     f"from only {n} separate 20-day periods{few}")
    else:
        parts.append("no untouched check yet (too little history)")
    if fit.get("placebo_auc") is not None and not fit.get("leak_warning"):
        parts.append(f"placebo {fit['placebo_auc']:.2f} ok")
    parts.append(f"tuning AUC {fit['tune_auc']:.2f} (optimistic: same windows set the tree count)")
    return "; ".join(parts)


class QuantEngine(Engine):
    name = "quant"
    version = "0.2.2"

    def __init__(self, history: dict[str, pd.DataFrame] | None = None, placebo: bool = True):
        self._history = history  # tests pass history in; live runs read the Sheet
        self.placebo = placebo   # the back-test turns this off to save time (checked live and in tests)
        self.last_fit: dict | None = None

    def _load_history(self) -> dict[str, pd.DataFrame]:
        if self._history is None:
            from lab.data.history import load_history_cached
            self._history = load_history_cached()
        return self._history

    def score(self, asof_date: str, holdings: list[dict]) -> list[dict]:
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

        from lab.data.history import quarantined
        if quarantined(history[SPY], cutoff):
            return [self.row(asof_date, h["ticker"], "NO_DATA", reason="SPY cutoff bar failed HISTORY quality checks",
                             data_cutoff=cutoff_s) for h in holdings]
        cal, panel, skipped = build_panel(history, holdings, cutoff)
        with tempfile.TemporaryDirectory() as tmp:
            dump_qlib(cal, panel, Path(tmp))
            data = qlib_features(Path(tmp), cal[0], cutoff)

        from lab.validation import mature_training_dates
        label_known = mature_training_dates(cal, HORIZON)  # labels must mature before the lock
        y = (data["EXCESS20"] > 0).astype(float).where(data["EXCESS20"].notna())
        X = data.drop(columns=["EXCESS20"])
        fit = fit_honestly(X, y, label_known, placebo=self.placebo)
        if fit is None:
            return [self.row(asof_date, h["ticker"], "NO_DATA", reason="not enough history to train",
                             data_cutoff=cutoff_s) for h in holdings]
        booster = fit["booster"]
        dates = data.index.get_level_values("datetime")
        today = X[dates == cutoff]
        probs = booster.predict(today) if len(today) else []
        by_inst = dict(zip(today.index.get_level_values("instrument"), probs))
        self.last_fit = {k: v for k, v in fit.items() if k != "booster"}
        check = describe_fit(fit)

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
                reason=(f"Alpha158+LightGBM, {fit['n_train']} stock-days to "
                        f"{fit['train_end']:%Y-%m-%d}; {check}")[:300]))
        return rows
