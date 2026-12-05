"""Fundamental engine v0.1: a points formula from published, replicated company signals.

Signals (each one is a well-known finding from the finance literature; higher = better):
  gross_profitability  gross profit / total assets              (Novy-Marx 2013)
  roa                  net income / total assets                  (profitability)
  roa_change           this year's ROA minus last year's          (improving business)
  low_accruals         -(net income - operating cash flow) / assets   (Sloan 1996: cash-backed profits)
  low_asset_growth     -(asset growth over the year)              (investment factor, Cooper et al. 2008)
  earnings_surprise    last quarter's reported EPS vs analysts' estimate, if reported in the last 90 days
                       (Alpha Vantage; optional, limited to 25 calls a day)

How the points work: for each signal, the holdings are ranked against each other (0 = worst,
1 = best). A stock's points = 100 x the weighted average of its ranks. Needs at least 3 signals.
The weights come from config/fundamental_weights.json, set by lab/research/library_weights.py
from how well each signal worked in 2006-2025 in two published libraries (Chen-Zimmermann and
Jensen-Kelly-Pedersen), separately for US and UK stocks. Signals that stopped working get 0.
Accounts come from SEC EDGAR, using only filings that were public before the scoring date.

Status RAW: the points are real, but nobody has yet tested how points turn into a chance of
beating the S&P 500. That is done in the back-testing step; until then the probability stays empty.
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from lab.engines.base import Engine

CACHE = Path(__file__).resolve().parent.parent.parent / "data_cache"
WEIGHTS_FILE = Path(__file__).resolve().parent.parent.parent / "config" / "fundamental_weights.json"


def load_weights(path: Path = WEIGHTS_FILE) -> dict[str, dict[str, float]]:
    return json.loads(path.read_text())["weights"]
MAX_ACCOUNTS_AGE_DAYS = 550   # latest annual accounts older than ~18 months -> no score
SURPRISE_WINDOW_DAYS = 90
AV_MAX_CALLS = 15             # stay under Alpha Vantage's 25 a day (6 more go to splits/dividends)
AV_REFRESH_DAYS = 7
MIN_SIGNALS = 3

CONCEPTS = {
    "assets": [("us-gaap", "Assets"), ("ifrs-full", "Assets")],
    "net_income": [("us-gaap", "NetIncomeLoss"), ("ifrs-full", "ProfitLoss"),
                   ("us-gaap", "ProfitLoss")],
    "cfo": [("us-gaap", "NetCashProvidedByUsedInOperatingActivities"),
            ("ifrs-full", "CashFlowsFromUsedInOperatingActivities")],
    "gross_profit": [("us-gaap", "GrossProfit"), ("ifrs-full", "GrossProfit")],
    "revenue": [("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"), ("us-gaap", "Revenues"),
                ("ifrs-full", "Revenue")],
    "cost_of_revenue": [("us-gaap", "CostOfRevenue"), ("us-gaap", "CostOfGoodsAndServicesSold"),
                        ("ifrs-full", "CostOfSales")],
}
FLOW = {"net_income", "cfo", "gross_profit", "revenue", "cost_of_revenue"}
LABELS = {"gross_profitability": "gross profitability", "roa": "return on assets",
          "roa_change": "improving profitability", "low_accruals": "cash-backed profits",
          "low_asset_growth": "low asset growth", "earnings_surprise": "latest earnings surprise"}


# ---------- data fetching (SEC EDGAR, Alpha Vantage) ----------

def _get_json(url: str, headers: dict | None = None) -> dict:
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


class EdgarClient:
    def __init__(self, user_agent: str):
        self.h = {"User-Agent": user_agent}
        self._ciks: dict[str, int] | None = None

    def cik(self, ticker: str) -> int | None:
        if self._ciks is None:
            d = _get_json("https://www.sec.gov/files/company_tickers.json", self.h)
            self._ciks = {v["ticker"].upper(): int(v["cik_str"]) for v in d.values()}
        return self._ciks.get(ticker.upper())

    def facts(self, cik: int) -> dict:
        time.sleep(0.15)  # SEC asks for at most 10 requests a second
        return _get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", self.h)


class AlphaVantageEarnings:
    """Last reported quarter's EPS surprise, cached on disk so each ticker is fetched at most weekly."""

    def __init__(self, key: str, cache_dir: Path = CACHE / "av_earnings"):
        self.key, self.dir, self.calls = key, cache_dir, 0
        self.dir.mkdir(parents=True, exist_ok=True)

    def quarters(self, ticker: str, today: date) -> list[dict] | None:
        f = self.dir / f"{ticker}.json"
        if f.exists():
            cached = json.loads(f.read_text())
            if (today - date.fromisoformat(cached["fetched"])).days < AV_REFRESH_DAYS:
                return cached["quarterlyEarnings"]
        if not self.key or self.calls >= AV_MAX_CALLS:
            return json.loads(f.read_text())["quarterlyEarnings"] if f.exists() else None
        self.calls += 1
        q = urllib.parse.urlencode({"function": "EARNINGS", "symbol": ticker, "apikey": self.key})
        d = _get_json(f"https://www.alphavantage.co/query?{q}")
        if "quarterlyEarnings" not in d:   # daily limit or unknown ticker: keep any old copy
            self.calls = AV_MAX_CALLS if "rate limit" in str(d).lower() else self.calls
            return json.loads(f.read_text())["quarterlyEarnings"] if f.exists() else None
        f.write_text(json.dumps({"fetched": today.isoformat(), "quarterlyEarnings": d["quarterlyEarnings"]}))
        return d["quarterlyEarnings"]


# ---------- turning filings into signals (point in time) ----------

def annual_values(facts: dict, concept: str, cutoff: date) -> dict[date, float]:
    """{fiscal-year end: value} from annual reports filed on or before cutoff (as first reported).

    Companies sometimes switch the name of a line between years (e.g. Broadcom moved from
    NetIncomeLoss to ProfitLoss in 2025), so each year takes the first accepted name that has it.
    """
    merged: dict[date, float] = {}
    for tax, name in CONCEPTS[concept]:
        for k, val in _one_concept(facts, concept, tax, name, cutoff).items():
            merged.setdefault(k, val)
    return merged


def _one_concept(facts: dict, concept: str, tax: str, name: str, cutoff: date) -> dict[date, float]:
    units = facts.get("facts", {}).get(tax, {}).get(name, {}).get("units", {})
    unit = next((u for u in units if u not in ("shares", "pure")), None)
    if unit is None:
        return {}
    out: dict[date, tuple[date, float]] = {}
    for e in units[unit]:
        if e.get("form") not in ("10-K", "20-F", "40-F") or not e.get("filed"):
            continue
        filed, end = date.fromisoformat(e["filed"]), date.fromisoformat(e["end"])
        if filed > cutoff:
            continue
        if concept in FLOW:
            if not e.get("start"):
                continue
            if not 330 <= (end - date.fromisoformat(e["start"])).days <= 400:
                continue
        if end not in out or filed < out[end][0]:   # keep the first report of each year
            out[end] = (filed, float(e["val"]))
    return {k: v[1] for k, v in out.items()}


def company_signals(facts: dict, cutoff: date) -> tuple[dict[str, float], str, date | None]:
    return signals_from_values({c: annual_values(facts, c, cutoff) for c in CONCEPTS}, cutoff)


def signals_from_values(v: dict[str, dict[date, float]], cutoff: date) -> tuple[dict[str, float], str, date | None]:
    """The five signals from {concept: {year end: value}} (SEC or Bloomberg), using public years only."""
    years = sorted(set(v["assets"]) & set(v["net_income"]), reverse=True)
    if not years:
        return {}, "no annual accounts filed before this date", None
    y0 = years[0]
    if (cutoff - y0).days > MAX_ACCOUNTS_AGE_DAYS:
        return {}, f"latest annual accounts are old (year ending {y0})", y0
    a0, ni0 = v["assets"][y0], v["net_income"][y0]
    if a0 <= 0:
        return {}, "invalid total assets", y0
    s: dict[str, float] = {"roa": ni0 / a0}
    gp = v["gross_profit"].get(y0)
    if gp is None and y0 in v["revenue"] and y0 in v["cost_of_revenue"]:
        gp = v["revenue"][y0] - v["cost_of_revenue"][y0]
    if gp is not None:
        s["gross_profitability"] = gp / a0
    if y0 in v["cfo"]:
        s["low_accruals"] = -(ni0 - v["cfo"][y0]) / a0
    y1 = next((y for y in years[1:] if 300 <= (y0 - y).days <= 430), None)
    if y1 is not None and v["assets"][y1] > 0:
        s["roa_change"] = s["roa"] - v["net_income"][y1] / v["assets"][y1]
        s["low_asset_growth"] = -(a0 / v["assets"][y1] - 1)
    return s, "", y0


def earnings_surprise(quarters: list[dict] | None, cutoff: date) -> float | None:
    for q in quarters or []:
        try:
            reported = date.fromisoformat(q["reportedDate"])
            surprise = float(q["surprisePercentage"])
        except (KeyError, TypeError, ValueError):
            continue
        if reported <= cutoff:
            return surprise if (cutoff - reported).days <= SURPRISE_WINDOW_DAYS else None
    return None


def rank_points(signals: dict[str, dict[str, float]],
                weights: dict[str, dict[str, float]] | None = None
                ) -> dict[str, tuple[float, list[tuple[str, float]]]]:
    """Rank each signal across companies (0 worst .. 1 best); points = 100 x weighted average rank.

    weights: {ticker: {signal: weight}}; None = every signal counts equally.
    """
    ranks: dict[str, dict[str, float]] = {t: {} for t in signals}
    names = {n for s in signals.values() for n in s}
    for n in names:
        have = sorted((s[n], t) for t, s in signals.items() if n in s)
        if len(have) < 2:
            continue
        for i, (_, t) in enumerate(have):
            ranks[t][n] = i / (len(have) - 1)
    out = {}
    for t, r in ranks.items():
        if len(r) < MIN_SIGNALS:
            continue
        w = {n: (weights[t].get(n, 0.0) if weights else 1.0) for n in r}
        total = sum(w.values())
        if total <= 0:
            continue
        pts = round(100 * sum(w[n] * r[n] for n in r) / total, 1)
        out[t] = (pts, sorted(((n, v) for n, v in r.items() if w[n] > 0), key=lambda kv: kv[1]))
    return out


# ---------- the engine ----------

class FundamentalEngine(Engine):
    name = "fundamental"
    version = "0.2.0"

    def __init__(self, edgar=None, earnings=None, weights=None, bloomberg=None):
        self.edgar, self.earnings = edgar, earnings   # tests pass fakes in
        self.weights = weights
        self.bloomberg = bloomberg                     # {ticker: rows}; None = read data/bloomberg/

    def score(self, asof_date: str, holdings: list[dict]) -> list[dict]:
        cutoff = date.fromisoformat(asof_date) - timedelta(days=1)
        cutoff_s = cutoff.isoformat()
        if self.edgar is None:
            ua = os.environ.get("SEC_USER_AGENT", "").strip()
            if not ua:
                return [self.row(asof_date, h["ticker"], "NO_DATA", reason="SEC_USER_AGENT secret missing")
                        for h in holdings]
            self.edgar = EdgarClient(ua)
        if self.earnings is None:
            self.earnings = AlphaVantageEarnings(os.environ.get("ALPHAVANTAGE_API_KEY", ""))

        if self.bloomberg is None:
            from lab.data.bloomberg import load_accounts
            self.bloomberg, problems = load_accounts({h["ticker"] for h in holdings})
            for p in problems:
                print(f"bloomberg file check: {p}")
        signals: dict[str, dict[str, float]] = {}
        notes: dict[str, str] = {}
        for h in holdings:
            t, sec = h["ticker"], h.get("sec_ticker", "")
            if not sec:
                if t not in self.bloomberg:
                    notes[t] = "not an SEC filer; needs Bloomberg or WRDS accounts"
                    continue
                from lab.data.bloomberg import values_from_rows
                s, why, y0 = signals_from_values(values_from_rows(self.bloomberg[t], cutoff), cutoff)
                if why:
                    notes[t] = f"Bloomberg: {why}"
                    continue
                signals[t] = s
                notes[t] = f"Bloomberg accounts for year ending {y0}"
                continue
            try:
                cik = self.edgar.cik(sec)
                if cik is None:
                    notes[t] = f"{sec} not found on SEC EDGAR"
                    continue
                s, why, y0 = company_signals(self.edgar.facts(cik), cutoff)
            except Exception as exc:
                notes[t] = f"EDGAR error: {type(exc).__name__}"
                continue
            if why:
                notes[t] = why
                continue
            try:
                surprise = earnings_surprise(self.earnings.quarters(sec, date.today()), cutoff)
            except Exception:
                surprise = None
            if surprise is not None:
                s["earnings_surprise"] = surprise
            signals[t] = s
            notes[t] = f"accounts for year ending {y0}"

        market_w = self.weights or load_weights()
        per_stock = {h["ticker"]: market_w["UK" if h.get("market") == "LSE" else "US"] for h in holdings}
        points = rank_points(signals, {t: per_stock[t] for t in signals})
        rows = []
        for h in holdings:
            t = h["ticker"]
            if t not in points:
                why = notes.get(t) if t not in signals else f"only {len(signals[t])} signals (needs {MIN_SIGNALS})"
                rows.append(self.row(asof_date, t, "NO_DATA", reason=why or "no data", data_cutoff=cutoff_s))
                continue
            pts, ordered = points[t]
            weakest, strongest = LABELS[ordered[0][0]], LABELS[ordered[-1][0]]
            rows.append(self.row(
                asof_date, t, "RAW", raw=pts, data_cutoff=cutoff_s,
                reason=(f"points {pts:.0f}/100 from {len(ordered)} signals vs other holdings, weighted by "
                        f"2006-2025 evidence (Chen-Zimmermann, JKP); best: {strongest}; worst: {weakest}; "
                        f"{notes[t]}; not yet converted to a probability")))
        return rows
