"""Macro engine v0.1: market mood (calm or stressed) and how each stock behaves in each mood.

1. Market mood: a 3-state (calm / normal / stressed) Markov-switching model (Hamilton 1989; statsmodels) fitted on the VIX
   fear index since 2005. It gives the chance that today is a "stressed" day. Only information
   up to each day is used ("filtered" probabilities), so the past is never judged with hindsight.
2. For each stock: its average 20-day return versus the S&P 500 on calm days and on stressed
   days in our price history. Expected = mood-weighted mix of the two.
3. Points: stocks ranked against each other on that expected value (0-100). Status RAW:
   not yet turned into a tested probability.
The reason line also names the macro factor each stock moved with most over the past year
(rates, oil, the dollar, fear, credit stress), so you can learn what drives each holding.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from lab.data.fred import SERIES, fetch_series
from lab.engines.base import Engine
from lab.engines.quant import HORIZON, MAX_STALE_DAYS, SPY, build_panel

REGIME_START = "2005-01-01"
MIN_WINDOWS = 120
BETA_DAYS = 252


def mood_model(vix: pd.Series, fit_before: str | None = None) -> tuple[pd.Series, str]:
    """3-state Markov model on log VIX: calm / normal / stressed.

    Fits parameters through the permitted training cutoff, then filters newer VIX
    observations using the frozen parameters. Returns stressed-state probabilities
    and today's most likely mood.
    """
    import warnings
    from statsmodels.tsa.regime_switching.markov_regression import MarkovRegression

    y = np.log(vix.dropna())
    train = y if fit_before is None else y.loc[y.index < pd.Timestamp(fit_before)]
    if len(train) < MIN_WINDOWS or not np.isfinite(train.std()) or train.std() <= 0:
        raise ValueError("not enough pre-holdout VIX history to fit regimes")
    y = (y - train.mean()) / train.std()
    train = y.loc[train.index]
    model = MarkovRegression(train, k_regimes=3, switching_variance=True)
    # start from a sensible guess (three fear levels that tend to persist); without it the
    # optimiser can collapse into a meaningless solution
    guess = {"p[0->0]": 0.97, "p[1->0]": 0.02, "p[2->0]": 0.01, "p[0->1]": 0.02, "p[1->1]": 0.96,
             "p[2->1]": 0.04, "const[0]": np.quantile(train, 0.2), "const[1]": np.quantile(train, 0.6),
             "const[2]": np.quantile(train, 0.92), "sigma2[0]": 0.2, "sigma2[1]": 0.2, "sigma2[2]": 0.2}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        res = model.fit(start_params=np.array([guess[n] for n in model.param_names]), em_iter=30, disp=False)
    params = dict(zip(model.param_names, np.asarray(res.params)))
    order = np.argsort([params[f"const[{k}]"] for k in range(3)])   # low, middle, high fear
    # After the lock begins, filter current observations with the frozen
    # pre-lock parameters and normalization. Do not refit on the holdout.
    if len(train) < len(y):
        filtered = MarkovRegression(y, k_regimes=3, switching_variance=True).filter(res.params)
    else:
        filtered = res
    probs = np.asarray(filtered.filtered_marginal_probabilities)
    today = int(np.argmax(probs[-1]))
    mood = {order[0]: "calm", order[1]: "normal", order[2]: "stressed"}[today]
    return pd.Series(probs[:, order[2]], index=y.index), mood


class MacroEngine(Engine):
    name = "macro"
    version = "0.1.2"

    def __init__(self, history=None, macro: dict[str, pd.Series] | None = None):
        self._history, self._macro = history, macro   # tests pass data in

    def score(self, asof_date: str, holdings: list[dict]) -> list[dict]:
        history = self._history
        if history is None:
            from lab.data.history import load_history_cached
            history = load_history_cached()
        asof = pd.Timestamp(asof_date)
        spy_dates = history[SPY].index[history[SPY].index < asof] if SPY in history else []
        if len(spy_dates) == 0:
            return [self.row(asof_date, h["ticker"], "NO_DATA", reason="no S&P 500 history") for h in holdings]
        cutoff = spy_dates[-1]
        cutoff_s = cutoff.strftime("%Y-%m-%d")
        if (asof - cutoff).days > MAX_STALE_DAYS:
            return [self.row(asof_date, h["ticker"], "NO_DATA", reason=f"price history stale (last {cutoff_s})",
                             data_cutoff=cutoff_s) for h in holdings]
        from lab.data.history import quarantined
        if quarantined(history[SPY], cutoff):
            return [self.row(asof_date, h["ticker"], "NO_DATA", reason="SPY cutoff bar failed HISTORY quality checks",
                             data_cutoff=cutoff_s) for h in holdings]
        macro = self._macro or {sid: fetch_series(sid, REGIME_START, cutoff_s) for sid in SERIES}
        macro = {k: v.loc[:cutoff] for k, v in macro.items()}

        from lab.validation import load_holdout, mature_training_dates
        start, _ = load_holdout()
        p_stress, mood = mood_model(macro["VIXCLS"], fit_before=start)
        p_now = float(p_stress.iloc[-1])

        cal, panel, skipped = build_panel(history, holdings, cutoff)
        train_dates = mature_training_dates(cal, HORIZON)
        spy_ret = history[SPY]["close"].reindex(cal).pct_change(fill_method=None)
        p_cal = p_stress.reindex(cal, method="ffill")
        factors = pd.DataFrame({
            "VIXCLS": macro["VIXCLS"].reindex(cal, method="ffill").diff(),
            "DGS10": macro["DGS10"].reindex(cal, method="ffill").diff(),
            "DCOILBRENTEU": macro["DCOILBRENTEU"].reindex(cal, method="ffill").pct_change(),
            "DTWEXBGS": macro["DTWEXBGS"].reindex(cal, method="ffill").pct_change(),
            "BAMLH0A0HYM2": macro["BAMLH0A0HYM2"].reindex(cal, method="ffill").diff(),
        })

        expected, notes = {}, {}
        for t, df in panel.items():
            close = df["close"]
            fwd = close.shift(-HORIZON) / close - (df["spyclose"].shift(-HORIZON) / df["spyclose"])
            ok = fwd.notna() & p_cal.notna() & cal.isin(train_dates)
            if ok.sum() < MIN_WINDOWS:
                skipped[t] = "not enough history"
                continue
            w = p_cal[ok]
            stress_mean = float((w * fwd[ok]).sum() / w.sum()) if w.sum() > 1 else 0.0
            calm_mean = float(((1 - w) * fwd[ok]).sum() / (1 - w).sum())
            expected[t] = p_now * stress_mean + (1 - p_now) * calm_mean
            same, label = (stress_mean, "stressed") if p_now >= 0.5 else (calm_mean, "non-stressed")
            excess = (close.pct_change(fill_method=None) - spy_ret).rename("y")
            reg = pd.concat([excess, factors], axis=1).loc[cal < pd.Timestamp(start)].dropna().iloc[-BETA_DAYS:]
            driver = ""
            if len(reg) > 60:
                X = (reg[factors.columns] - reg[factors.columns].mean()) / reg[factors.columns].std()
                X = np.column_stack([np.ones(len(X)), X.to_numpy()])
                beta, *_ = np.linalg.lstsq(X, reg["y"].to_numpy(), rcond=None)
                k = int(np.argmax(np.abs(beta[1:])))
                driver = f"; moves most with {SERIES[factors.columns[k]]} ({'same' if beta[1 + k] > 0 else 'opposite'} direction)"
            notes[t] = (f"mood {mood} (stress chance {p_now:.0%}); in {label} markets it averaged "
                        f"{same:+.1%} vs S&P per 20 days ({int(ok.sum())} overlapping windows){driver}")

        ranked = sorted(expected, key=expected.get)
        pts = {t: round(100 * i / max(1, len(ranked) - 1), 1) for i, t in enumerate(ranked)}
        rows = []
        for h in holdings:
            t = h["ticker"]
            if t in pts and len(ranked) >= 3:
                rows.append(self.row(asof_date, t, "RAW", raw=pts[t], data_cutoff=cutoff_s,
                                     reason=f"points {pts[t]:.0f}/100; {notes[t]}; not yet a probability"))
            else:
                rows.append(self.row(asof_date, t, "NO_DATA", data_cutoff=cutoff_s,
                                     reason=skipped.get(t, "too few stocks to rank")))
        return rows
