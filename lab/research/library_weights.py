"""Set the fundamental engine's signal weights from two published, free factor libraries.

Sources (downloaded fresh each time this runs):
- Chen & Zimmermann, Open Source Asset Pricing, release 2026.10 (Hugging Face
  OpenSourceAP/CrossSection): monthly long-short returns of 200+ US signals.
- Jensen, Kelly & Pedersen, Global Factor Data (jkpfactors.com, public S3, CC BY-NC 4.0):
  monthly factor returns for 153 signals, here for the US (usa) and the UK (gbr).
Both libraries sign returns so that positive = the signal worked as published.

Rule (fixed before looking at the results):
  For each of our signals and each market, take the t-statistic of its average monthly
  long-short return over WINDOW (simple t = mean / standard error). Average the t across the
  libraries that cover that market. Weight = max(0, t), then scale weights to sum to 1.
  A signal that has not worked recently gets weight 0. If every t <= 0, weights are equal.

Outputs (committed to the repo):
  config/fundamental_weights.json   weights per market + the evidence behind them
  docs/library_signal_scoreboard.csv  every library signal's record (to choose more signals later)

Run: python -m lab.research.library_weights
"""
from __future__ import annotations

import io
import json
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
CZ_RELEASE = "Data-Release-2026.10"
CZ_URL = (f"https://huggingface.co/datasets/OpenSourceAP/CrossSection/resolve/{CZ_RELEASE}"
          "/Portfolios/Full%20Sets%20OP/PredictorLSretWide.parquet")
CZ_DOC = f"https://huggingface.co/datasets/OpenSourceAP/CrossSection/resolve/{CZ_RELEASE}/SignalDoc.csv"
JKP_URL = "https://jkpfactors-data.s3.amazonaws.com/public/%5B{r}%5D_%5Ball_factors%5D_%5Bmonthly%5D_%5Bvw_cap%5D.zip"
WINDOW = ("2006-01-01", "2025-12-31")

# our signal -> (Chen-Zimmermann acronym, JKP factor name)
SIGNAL_MAP = {
    "gross_profitability": ("GP", "gp_at"),
    "roa": ("roaq", "niq_at"),
    "roa_change": ("ChangeRoA", "niq_at_chg1"),
    "low_accruals": ("Accruals", "oaccruals_at"),
    "low_asset_growth": ("AssetGrowth", "at_gr1"),
    "earnings_surprise": ("EarningsSurprise", "niq_su"),
}


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=180) as r:
        return r.read()


def load_cz() -> tuple[pd.DataFrame, pd.DataFrame]:
    ls = pd.read_parquet(io.BytesIO(_get(CZ_URL)))
    ls["date"] = pd.to_datetime(ls["date"])
    doc = pd.read_csv(io.BytesIO(_get(CZ_DOC)))
    return ls.set_index("date") / 100.0, doc      # CZ returns are in percent


def load_jkp(region: str) -> pd.DataFrame:
    z = zipfile.ZipFile(io.BytesIO(_get(JKP_URL.format(r=region))))
    df = pd.read_csv(z.open(z.namelist()[0]), parse_dates=["date"])
    return df.pivot_table(index="date", columns="name", values="ret")


def t_stat(x: pd.Series) -> tuple[float, float, int]:
    x = x.dropna()
    x = x[(x.index >= WINDOW[0]) & (x.index <= WINDOW[1])]
    if len(x) < 36:
        return float("nan"), float("nan"), len(x)
    return float(x.mean()), float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))), len(x)


def weights_from_t(ts: dict[str, float]) -> dict[str, float]:
    pos = {k: max(0.0, v) for k, v in ts.items() if not np.isnan(v)}
    total = sum(pos.values())
    if total == 0:
        return {k: round(1 / len(pos), 4) for k in pos} if pos else {}
    return {k: round(v / total, 4) for k, v in pos.items()}


def build(cz: pd.DataFrame, jkp: dict[str, pd.DataFrame]) -> tuple[dict, pd.DataFrame]:
    evidence, t_by_market = {}, {"US": {}, "UK": {}}
    for ours, (cz_name, jkp_name) in SIGNAL_MAP.items():
        rows = {}
        if cz_name in cz:
            rows["cz_us"] = t_stat(cz[cz_name])
        for region, key in (("usa", "jkp_us"), ("gbr", "jkp_uk")):
            if jkp_name in jkp.get(region, {}):
                rows[key] = t_stat(jkp[region][jkp_name])
        evidence[ours] = {k: {"mean_monthly_pct": round(m * 100, 3), "t": round(t, 2), "months": n}
                          for k, (m, t, n) in rows.items()}
        us = [rows[k][1] for k in ("cz_us", "jkp_us") if k in rows and not np.isnan(rows[k][1])]
        uk = [rows["jkp_uk"][1]] if "jkp_uk" in rows and not np.isnan(rows["jkp_uk"][1]) else []
        t_by_market["US"][ours] = float(np.mean(us)) if us else float("nan")
        t_by_market["UK"][ours] = float(np.mean(uk)) if uk else float("nan")
    out = {
        "rule": "weight = max(0, average t-stat of the signal's monthly long-short return), scaled to sum to 1",
        "window": list(WINDOW),
        "sources": {"chen_zimmermann": CZ_RELEASE, "jkp": "jkpfactors.com public, all_factors, monthly, vw_cap"},
        "weights": {m: weights_from_t(t) for m, t in t_by_market.items()},
        "evidence": evidence,
    }
    board = []
    for name in cz.columns:
        m, t, n = t_stat(cz[name])
        board.append(("chen_zimmermann", "US", name, round(m * 100, 3), round(t, 2), n))
    for region, mkt in (("usa", "US"), ("gbr", "UK")):
        for name in jkp.get(region, pd.DataFrame()).columns:
            m, t, n = t_stat(jkp[region][name])
            board.append(("jkp", mkt, name, round(m * 100, 3), round(t, 2), n))
    board = pd.DataFrame(board, columns=["library", "market", "signal", "mean_monthly_pct", "t_stat", "months"])
    return out, board.sort_values(["market", "t_stat"], ascending=[True, False])


def main() -> None:
    cz, _ = load_cz()
    jkp = {r: load_jkp(r) for r in ("usa", "gbr")}
    out, board = build(cz, jkp)
    (ROOT / "config").mkdir(exist_ok=True)
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "config" / "fundamental_weights.json").write_text(json.dumps(out, indent=2) + "\n")
    board.to_csv(ROOT / "docs" / "library_signal_scoreboard.csv", index=False)
    print(json.dumps(out["weights"], indent=2))


if __name__ == "__main__":
    main()
