"""The paper books: positions, cash, fills and daily value (NAV) -- all done by code.

Books (Lab v3 rule 2), all starting from config/book_start.csv (real holdings at the 4 Dec close):
  HOLD          never trades
  ENGINES_ONLY  code trades on the cards, no AI (one ADD of the best card and one TRIM of the
                worst card per day, conviction 2, through the same size formula and rule check)
  COMMITTEE     the CIO's decisions
  YOU           Armin's real trades: each morning the brief task copies his eToro holdings into
                ETORO_SNAPSHOT; code turns every change in units into a FILLED YOU order at
                eToro's own price (value / units). Deposits and withdrawals are not trades.

Fills (rule 7): an order fills at the official OPEN of the first session of its own market that
starts after the order was made (orders are made ~08:40 UTC: US stocks fill the same day's open,
London stocks the next day's open). Prices come from the Sheet's HISTORY tab; London prices are
pence x GBP/USD / 100. Units = dollars / fill price; EXIT sells every unit held.
"""
from __future__ import annotations

import csv
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
BOOKS = ["HOLD", "ENGINES_ONLY", "COMMITTEE", "YOU", "TREND_200D"]
FX = "CURRENCY:GBPUSD"
START_DATE = "2026-12-04"

NAV_COLUMNS = ["nav_id", "date", "book", "nav_usd", "cash_usd", "vs_hold_usd", "return_since_start_pct",
               "positions", "priced_at_start_price", "price_date", "note", "run_id", "created_utc"]


def load_start(path: Path = ROOT / "config" / "book_start.csv") -> dict[str, dict]:
    with open(path, newline="") as f:
        start = {}
        for r in csv.DictReader(f):
            t = r["ticker"]
            if not t or t in start:
                raise ValueError(f"Duplicate or missing starting ticker: {t!r}")
            start[t] = {"units": float(r["units"]), "start_price": float(r["start_price_usd"]),
                        "tradeable": r["tradeable"] == "yes"}
        return start


def usd_bar(history: dict[str, pd.DataFrame], holding: dict, day: pd.Timestamp, field: str) -> float | None:
    df = history.get(holding.get("price_ticker", ""))
    if df is None or day not in df.index or field not in df or pd.isna(df.loc[day, field]):
        return None
    v = float(df.loc[day, field])
    if not math.isfinite(v) or v <= 0:
        return None
    if holding.get("currency") == "GBX":
        fx = history.get(FX)
        if fx is None:
            return None
        rate = fx["close"].loc[:day]
        if rate.empty:
            return None
        fx_rate = float(rate.iloc[-1])
        if not math.isfinite(fx_rate) or fx_rate <= 0:
            return None
        v = v / 100.0 * fx_rate
    return v if math.isfinite(v) and v > 0 else None


def last_close_usd(history: dict[str, pd.DataFrame], holding: dict, upto: pd.Timestamp) -> tuple[float | None, str]:
    df = history.get(holding.get("price_ticker", ""))
    if df is None:
        return None, ""
    days = df.index[df.index <= upto]
    for d in reversed(days[-5:]):
        v = usd_bar(history, holding, d, "close")
        if v is not None:
            return v, d.strftime("%Y-%m-%d")
    return None, ""


def fill_session(history: dict[str, pd.DataFrame], holding: dict, decision_date: str) -> pd.Timestamp | None:
    """First session of the stock's own market that opens after the order (made ~08:40 UTC)."""
    df = history.get(holding.get("price_ticker", ""))
    if df is None:
        return None
    d = pd.Timestamp(decision_date)
    after = df.index[df.index >= d] if holding.get("market") == "US" else df.index[df.index > d]
    return after[0] if len(after) else None


def apply_fills(orders: list[dict], history: dict[str, pd.DataFrame], holdings: dict[str, dict],
                positions_before: dict[str, dict[str, float]]) -> list[dict]:
    """Fill every PENDING_FILL order whose fill session is now in HISTORY. Returns changed rows."""
    changed = []
    for o in sorted(orders, key=lambda o: (o["decision_date"], o["order_id"])):
        if o["status"] != "PENDING_FILL":
            continue
        h = holdings.get(o["ticker"])
        day = fill_session(history, h, o["decision_date"]) if h else None
        price = usd_bar(history, h, day, "open") if day is not None else None
        if price is None or price <= 0:
            continue
        held = positions_before.setdefault(o["book"], {}).get(o["ticker"], 0.0)
        if o["action"] == "EXIT":
            units = -held
        else:
            units = float(o["trade_usd"]) / price
            if units < 0:
                units = max(units, -held)
        positions_before[o["book"]][o["ticker"]] = held + units
        o.update(status="FILLED", fill_date=day.strftime("%Y-%m-%d"), fill_price_usd=round(price, 4),
                 units=round(units, 6))
        changed.append(o)
    return changed


def book_state(book: str, start: dict[str, dict], orders: list[dict], corp: list[dict] | None = None,
               upto: str | None = None) -> tuple[dict[str, float], float]:
    """(units per ticker, cash) for one book: start units, then in date order its FILLED orders,
    splits (units x factor) and cash dividends (units held the day before x amount in USD)."""
    units = {t: v["units"] for t, v in start.items() if t not in ("CASH",)}
    cash = start["CASH"]["units"] if "CASH" in start else 0.0
    events = []
    for e in corp or []:
        if upto is None or str(e["date"]) <= upto:
            events.append((str(e["date"]), 0, e))            # corporate actions before that day's trades
    if book != "HOLD":
        for o in orders:
            if o["book"] == book and o["status"] == "FILLED" and (upto is None or str(o.get("fill_date") or "") <= upto):
                events.append((str(o.get("fill_date") or ""), 1, o))
    for _, kind, x in sorted(events, key=lambda z: (z[0], z[1])):
        if kind == 1:
            u, p, cost = float(x["units"]), float(x["fill_price_usd"]), float(x["est_cost_usd"] or 0)
            units[x["ticker"]] = units.get(x["ticker"], 0.0) + u
            cash -= u * p + cost
        elif x["kind"] == "SPLIT" and x.get("factor") and x["ticker"] in units:
            units[x["ticker"]] *= float(x["factor"])
        elif x["kind"] == "DIVIDEND" and x.get("amount_usd") not in (None, "") and units.get(x["ticker"], 0) > 0:
            cash += units[x["ticker"]] * float(x["amount_usd"])
    return units, cash

COMPLETE = "_COMPLETE"   # marker row the brief task writes last; a day without it is ignored


def complete_snapshots(snapshots: list[dict]) -> list[dict]:
    """Only days whose snapshot has the _COMPLETE marker with a matching row count."""
    rows_by_day: dict[str, list[dict]] = {}
    for r in snapshots:
        rows_by_day.setdefault(str(r["date"]), []).append(r)
    ok = []
    for day, rows in rows_by_day.items():
        marks = [r for r in rows if r["symbol"] == COMPLETE]
        real = [r for r in rows if r["symbol"] != COMPLETE]
        symbols = [r.get("symbol") for r in real]
        if (len(marks) != 1 or any(not isinstance(s, str) or not s or s.strip() != s for s in symbols)
                or len(symbols) != len(set(symbols))):
            continue
        try:
            count = float(marks[0]["units"])
        except (KeyError, TypeError, ValueError):
            continue
        if count == len(real):
            ok += real
    return ok


def snapshot_prices(snapshots: list[dict], upto: pd.Timestamp) -> dict[str, float]:
    """Latest eToro price (value / units) per symbol from complete snapshots dated on or before upto."""
    out: dict[str, tuple[str, float]] = {}
    for r in complete_snapshots(snapshots):
        d, u, v = str(r["date"]), float(r["units"] or 0), float(r["value_usd"] or 0)
        if pd.Timestamp(d) > upto or u <= 0:
            continue
        if r["symbol"] not in out or d >= out[r["symbol"]][0]:
            out[r["symbol"]] = (d, v / u)
    return {k: v[1] for k, v in out.items()}


ETORO_TRADE_COLUMNS = ["trade_id", "symbol", "close_date", "close_rate", "units", "fees", "net_profit",
                       "is_mirror", "created_utc"]


def _closed_between(closed: list[dict] | None, sym: str, after: str, upto: str) -> list[dict]:
    return [c for c in (closed or []) if c.get("symbol") == sym and after < str(c.get("close_date", ""))[:10] <= upto
            and str(c.get("is_mirror", "")).upper() not in ("TRUE", "YES", "1")]


def you_orders_from_snapshots(snapshots: list[dict], start: dict[str, dict], now: str,
                              corp: list[dict] | None = None, closed: list[dict] | None = None) -> list[dict]:
    """Every change in Armin's eToro units between snapshots = one FILLED YOU order at eToro's price.
    Splits between two snapshots are applied to the earlier units first, so they are not trades.
    Sales use eToro's real closed trades (ETORO_TRADES) when they exist: their fees become the
    cost, and their close price replaces the snapshot guess when it is clearly in dollars
    (within 20% of the last snapshot price). A full exit no longer reuses yesterday's price
    silently: without a closed-trade record it is marked as an estimate."""
    splits = [e for e in (corp or []) if e["kind"] == "SPLIT" and e.get("factor")]
    by_day: dict[str, dict[str, tuple[float, float]]] = {}
    for r in complete_snapshots(snapshots):
        by_day.setdefault(str(r["date"]), {})          # a day with only cash still counts (everything sold)
        if r["symbol"] in ("CASH", "COPY_SLEEVE"):
            continue
        u = float(r["units"] or 0)
        by_day.setdefault(str(r["date"]), {})[r["symbol"]] = (u, float(r["value_usd"] or 0) / u if u else 0.0)
    prev = {t: (v["units"], v["start_price"]) for t, v in start.items() if t not in ("CASH", "COPY_SLEEVE")}
    out, prev_day = [], START_DATE
    for day in sorted(by_day):
        prev_seen = prev_day
        for e in splits:
            if prev_day < str(e["date"]) <= day and e["ticker"] in prev:
                u, p = prev[e["ticker"]]
                prev[e["ticker"]] = (u * float(e["factor"]), p / float(e["factor"]) if p else p)
        prev_day = day
        now_pos = by_day[day]
        for sym in sorted(set(prev) | set(now_pos)):
            u0, p0 = prev.get(sym, (0.0, 0.0))
            u1, p1 = now_pos.get(sym, (0.0, p0))
            diff = u1 - u0
            if abs(diff) < 1e-6:
                continue
            price = p1 or p0
            action = ("BUY" if u0 == 0 else "ADD") if diff > 0 else ("EXIT" if u1 == 0 else "TRIM")
            cost, note = 0.0, "real eToro trade (from snapshots)"
            if diff < 0:
                cl = _closed_between(closed, sym, prev_seen, day)
                if cl:
                    cost = round(sum(float(c.get("fees") or 0) for c in cl), 2)
                    units_c = sum(abs(float(c.get("units") or 0)) for c in cl)
                    rate = (sum(abs(float(c.get("units") or 0)) * float(c.get("close_rate") or 0) for c in cl) / units_c
                            if units_c else 0)
                    if rate and p0 and 0.8 <= rate / p0 <= 1.25:
                        price = rate
                        note = "real eToro trade (close price and fees from eToro history)"
                    else:
                        note = "real eToro trade (fees from eToro history; price from snapshot)"
                elif u1 == 0:
                    note = "real eToro exit; price ESTIMATED from the last snapshot (no closed-trade record yet)"
            out.append({"order_id": f"{day}|YOU|{sym}", "decision_date": day, "book": "YOU", "ticker": sym,
                        "action": action, "conviction": None, "house_score": None, "vol_20d_pct": None,
                        "signal": None, "calm": None, "trade_pct": None, "trade_usd": round(diff * price, 2),
                        "est_cost_usd": cost, "status": "FILLED", "reject_reason": note,
                        "fill_date": day, "fill_price_usd": round(price, 4), "units": round(diff, 6),
                        "rules_version": "", "created_utc": now})
        prev = {sym: now_pos.get(sym, (0.0, prev.get(sym, (0, 0))[1])) for sym in set(prev) | set(now_pos)}
    return out


def value_book(units: dict[str, float], cash: float, start: dict[str, dict], history, holdings: dict[str, dict],
               upto: pd.Timestamp, snap: dict[str, float] | None = None) -> tuple[float, dict[str, float], list[str], str]:
    """NAV, weights (% of NAV), tickers valued at their start price, latest price date used.

    Price order: daily close in HISTORY, else the latest eToro snapshot price (IGLN, ANT, the copy
    sleeve), else the 4 Dec start price (listed as stale).
    """
    values, stale, last = {}, [], ""
    snap = snap or {}
    for t, u in units.items():
        if abs(u) < 1e-12:
            continue
        price, d = (None, "")
        if t in holdings:   # any holding with a daily close in HISTORY (e.g. ETH) is valued at it
            price, d = last_close_usd(history, holdings[t], upto)
        if price is None and t in snap:
            price = snap[t]
        if price is None:
            price = start[t]["start_price"] if t in start else 0.0
            stale.append(t)
        last = max(last, d)
        values[t] = u * price
    nav = sum(values.values()) + cash
    weights = {t: 100 * v / nav for t, v in values.items()} if nav else {}
    return nav, weights, stale, last


def engines_only_decisions(cards: list[dict]) -> list[dict]:
    """No AI: ADD the best card and TRIM the worst card, conviction 2, if the evidence points that way."""
    scored = [c for c in cards if c.get("house_score") not in (None, "") and int(c.get("engines_with_score") or 0) >= 2]
    if not scored:
        return []
    best = max(scored, key=lambda c: float(c["house_score"]))
    worst = min(scored, key=lambda c: float(c["house_score"]))
    out = []
    if float(best["house_score"]) > 50:
        out.append({"ticker": best["ticker"], "action": "ADD", "conviction": 2})
    if float(worst["house_score"]) < 50 and worst["ticker"] != best["ticker"]:
        out.append({"ticker": worst["ticker"], "action": "TRIM", "conviction": 2})
    return out


TREND_DAYS = 200


def trend_signal(history: dict[str, pd.DataFrame], holding: dict, upto: pd.Timestamp) -> tuple[bool | None, str]:
    """(close above its 200-day average?, detail). None when there are fewer than 200 closes."""
    df = history.get(holding.get("price_ticker", ""))
    if df is None:
        return None, "no price history"
    from lab.data.history import quarantined
    visible = df.loc[:upto]
    if not visible.empty and quarantined(df, visible.index[-1]):
        return None, "latest price bar failed HISTORY quality checks"
    c = visible["close"].dropna()
    if len(c) < TREND_DAYS:
        return None, f"only {len(c)} closes"
    avg = float(c.iloc[-TREND_DAYS:].mean())
    last = float(c.iloc[-1])
    return last > avg, f"close {last:.2f} vs 200-day average {avg:.2f}"


def trend_orders(day: str, start: dict[str, dict], units: dict[str, float], cash: float, nav: float,
                 history, holdings: dict[str, dict], upto: pd.Timestamp, rules: dict, now: str) -> list[dict]:
    """A simple, famous rule (no AI, no engines): hold a stock only while its price is above its
    200-day average. Below -> EXIT. Back above while not held -> BUY back to its 4 Dec weight.
    Sales are counted before buys; buys are cut down to the cash available."""
    from lab.orders import ORDER_COLUMNS, cost_pct
    start_nav = sum(v["units"] * v["start_price"] for v in start.values())
    sells, buys = [], []
    for t, v in start.items():
        h = holdings.get(t)
        if not v["tradeable"] or h is None:
            continue
        above, detail = trend_signal(history, h, upto)
        if above is None:
            continue
        price, _ = last_close_usd(history, h, upto)
        if price is None:
            continue
        held = units.get(t, 0.0)
        row = {c: None for c in ORDER_COLUMNS}
        row.update(order_id=f"{day}|TREND_200D|{t}", decision_date=day, book="TREND_200D", ticker=t,
                   conviction="", house_score="", vol_20d_pct="", signal="", calm="", status="PENDING_FILL",
                   reject_reason=f"rule: {detail}", fill_date="", rules_version=rules.get("version", ""), created_utc=now)
        market = h.get("market", "US")
        if not above and held > 0:
            usd = round(held * price, 2)
            row.update(action="EXIT", trade_pct=round(-100 * usd / nav, 3), trade_usd=-usd,
                       est_cost_usd=round(usd * cost_pct(market, "sell", rules) / 100, 2))
            sells.append(row)
        elif above and held <= 1e-9:
            usd = round(v["units"] * v["start_price"] / start_nav * nav, 2)
            row.update(action="BUY", trade_usd=usd, _market=market)
            buys.append(row)
    cash_left = cash + sum(-r["trade_usd"] - r["est_cost_usd"] for r in sells)
    for r in buys:
        market = r.pop("_market")
        rate = cost_pct(market, "buy", rules) / 100
        usd = min(r["trade_usd"], max(0.0, cash_left) / (1 + rate))
        if usd < rules["size"]["min_trade_pct"] / 100 * nav:
            r.update(status="REJECTED", reject_reason=f"not enough cash (${cash_left:,.0f} left)", trade_usd=None)
            continue
        usd = round(usd, 2)
        cost = round(usd * rate, 2)
        cash_left -= usd + cost
        r.update(trade_usd=usd, est_cost_usd=cost, trade_pct=round(100 * usd / nav, 3))
    return sells + buys


RECON_COLUMNS = ["recon_id", "date", "etoro_total_usd", "lab_you_usd", "gap_usd", "etoro_cash_usd", "lab_cash_usd",
                 "cash_gap_usd", "etoro_copy_usd", "lab_copy_usd", "unmatched_symbols", "note", "created_utc"]


def reconcile_you(snapshots: list[dict], start: dict[str, dict], you_orders: list[dict], now: str,
                  corp: list[dict] | None = None, known: set[str] | None = None) -> list[dict]:
    """One row per complete eToro snapshot: the real account vs the lab's YOU book, both at
    eToro's own prices that day. Units match by construction (YOU trades come from the units),
    so a gap is cash (deposits, withdrawals, fees, interest) or the copy sleeve moving, plus any
    eToro symbol the lab does not know. Judging only: the YOU book is not changed."""
    rows_by_day: dict[str, list[dict]] = {}
    for r in complete_snapshots(snapshots):
        rows_by_day.setdefault(str(r["date"]), []).append(r)
    known = known if known is not None else set(start)
    out = []
    for day, rows in sorted(rows_by_day.items()):
        real = {r["symbol"]: float(r["value_usd"] or 0) for r in rows}
        total = round(sum(real.values()), 2)
        units, cash = book_state("YOU", start, you_orders, corp, day)
        lab_hold = 0.0
        for r in rows:
            if r["symbol"] in ("CASH", "COPY_SLEEVE"):
                continue
            u = float(r["units"] or 0)
            if u:
                lab_hold += units.get(r["symbol"], 0.0) * float(r["value_usd"] or 0) / u
        lab_copy = float(start.get("COPY_SLEEVE", {}).get("units", 0)) * float(start.get("COPY_SLEEVE", {}).get("start_price", 0))
        lab_total = round(lab_hold + cash + lab_copy, 2)
        e_cash, e_copy = real.get("CASH", 0.0), real.get("COPY_SLEEVE", 0.0)
        unmatched = sorted(s for s in real if s not in known and s not in ("CASH", "COPY_SLEEVE"))
        unmatched += sorted(f"{t} (lab only)" for t, u in units.items()
                            if u > 1e-9 and t not in real and t not in ("CASH", "COPY_SLEEVE"))
        cash_gap = round(e_cash - cash, 2)
        notes = []
        if abs(cash_gap) > 5:
            notes.append("cash differs: a deposit, withdrawal, fee, dividend or interest the lab has not seen")
        if abs(e_copy - lab_copy) > 5:
            notes.append("copy sleeve value moved (the lab keeps it at its 4 Dec value)")
        if unmatched:
            notes.append("holdings differ between eToro and the lab: check the holdings list and ticker names")
        out.append({"recon_id": day, "date": day, "etoro_total_usd": total, "lab_you_usd": lab_total,
                    "gap_usd": round(total - lab_total, 2), "etoro_cash_usd": round(e_cash, 2),
                    "lab_cash_usd": round(cash, 2), "cash_gap_usd": cash_gap, "etoro_copy_usd": round(e_copy, 2),
                    "lab_copy_usd": round(lab_copy, 2), "unmatched_symbols": ",".join(unmatched),
                    "note": "; ".join(notes) or "matches", "created_utc": now})
    return out
