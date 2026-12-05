"""Splits and cash dividends (Alpha Vantage DIVIDENDS and SPLITS), applied to every book by code.

- SPLIT on its effective date: every book's units of that stock x split factor (value unchanged),
  and Armin's eToro snapshot units are compared after the same adjustment, so a split is never
  mistaken for a trade.
- DIVIDEND on its ex-date: cash += units held the day before x amount (in US dollars). This is
  done for every book that holds the stock, and for the S&P 500 benchmark (SPY's dividends are
  reinvested into SPY, so the benchmark is a total return).
- London amounts: Alpha Vantage may give pence or pounds. The amount is read both ways and the
  one that gives a sensible yield (0.05%-15% of the price that day) is used; if neither or both
  fit, the dividend is skipped and flagged.

Calls: each ticker is refreshed at most every 7 days, at most MAX_CALLS calls a run (2 per ticker),
so together with earnings the lab stays under Alpha Vantage's 25 calls a day.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

CACHE = Path(__file__).resolve().parent.parent / "data_cache" / "av_corp"
REFRESH_DAYS = 7
MAX_CALLS = 6
START = "2026-12-04"
CORP_COLUMNS = ["event_id", "ticker", "kind", "date", "amount_local", "factor", "amount_usd", "note", "created_utc"]


def av_symbol(h: dict) -> str:
    t = h["ticker"]
    return t.replace(".L", ".LON") if h.get("market") == "LSE" else t


class AVCorporate:
    def __init__(self, key: str, cache_dir: Path = CACHE, max_calls: int = MAX_CALLS):
        self.key, self.dir, self.calls, self.max = key, cache_dir, 0, max_calls
        self.dir.mkdir(parents=True, exist_ok=True)

    def get(self, function: str, symbol: str, today: date) -> list[dict]:
        f = self.dir / f"{symbol}_{function}.json"
        cached = json.loads(f.read_text()) if f.exists() else None
        if cached and (today - date.fromisoformat(cached["fetched"])).days < REFRESH_DAYS:
            return cached["data"]
        if not self.key or self.calls >= self.max:
            return cached["data"] if cached else []
        self.calls += 1
        q = urllib.parse.urlencode({"function": function, "symbol": symbol, "apikey": self.key})
        with urllib.request.urlopen(f"https://www.alphavantage.co/query?{q}", timeout=60) as r:
            d = json.load(r)
        if "data" not in d:
            if "rate limit" in str(d).lower():
                self.calls = self.max
            return cached["data"] if cached else []
        f.write_text(json.dumps({"fetched": today.isoformat(), "data": d["data"]}))
        return d["data"]


def raw_events(client, holdings: list[dict], today: date) -> list[dict]:
    out = []
    for h in holdings + [{"ticker": "SPY", "market": "US"}]:
        if h.get("market") not in ("US", "LSE"):
            continue
        sym = av_symbol(h)
        for d in client.get("SPLITS", sym, today):
            try:
                out.append({"ticker": h["ticker"], "kind": "SPLIT", "date": d["effective_date"],
                            "factor": float(d["split_factor"])})
            except (KeyError, ValueError):
                pass
        for d in client.get("DIVIDENDS", sym, today):
            try:
                out.append({"ticker": h["ticker"], "kind": "DIVIDEND", "date": d["ex_dividend_date"],
                            "amount_local": float(d["amount"]), "market": h.get("market")})
            except (KeyError, ValueError):
                pass
    return [e for e in out if e["date"] > START]


def price_on(history, h: dict, day: str, field: str = "close") -> float | None:
    df = history.get(h.get("price_ticker", "SPY" if h.get("ticker") == "SPY" else ""))
    if df is None:
        return None
    s = df[field].loc[:pd.Timestamp(day)].dropna()
    return float(s.iloc[-1]) if len(s) else None


def resolve(events: list[dict], holdings: dict[str, dict], history, now: str) -> list[dict]:
    """Add amount_usd to dividends (pence/pounds check for London) and make sheet rows."""
    rows = []
    for e in events:
        h = holdings.get(e["ticker"], {"ticker": e["ticker"], "price_ticker": e["ticker"], "market": "US"})
        row = {"event_id": f"{e['ticker']}|{e['kind']}|{e['date']}", "ticker": e["ticker"], "kind": e["kind"],
               "date": e["date"], "amount_local": e.get("amount_local"), "factor": e.get("factor"),
               "amount_usd": None, "note": "", "created_utc": now}
        if e["kind"] == "DIVIDEND":
            if e.get("market") == "LSE":
                px = price_on(history, h, e["date"])          # pence
                fx = price_on(history, {"price_ticker": "CURRENCY:GBPUSD"}, e["date"])
                if not px or not fx:
                    row["note"] = "skipped: no price or GBP/USD that day"
                else:
                    as_pence, as_pounds = e["amount_local"] / px, e["amount_local"] * 100 / px
                    ok = [k for k, y in (("pence", as_pence), ("pounds", as_pounds)) if 0.0005 <= y <= 0.15]
                    if len(ok) != 1:
                        row["note"] = f"skipped: unclear unit (pence yield {as_pence:.4%}, pounds yield {as_pounds:.4%})"
                    else:
                        pounds = e["amount_local"] / 100 if ok[0] == "pence" else e["amount_local"]
                        row["amount_usd"] = round(pounds * fx, 6)
                        row["note"] = f"amount read as {ok[0]}"
            else:
                row["amount_usd"] = e["amount_local"]
        rows.append(row)
    return rows
