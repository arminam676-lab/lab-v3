"""Daily book keeping, run by GitHub Actions.

  python -m lab.run_books orders --date YYYY-MM-DD   (~08:40 UTC, after the committee)
      CIO decisions (DECISIONS tab) -> sized, rule-checked COMMITTEE orders;
      the no-AI ENGINES_ONLY orders from the same cards; all written to V3_ORDERS.
  python -m lab.run_books fills-nav --date YYYY-MM-DD   (06:15 UTC, before the engines)
      fill pending orders at their opening price, then value all four books -> V3_NAV.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

import pandas as pd

from lab.ledger import (BOOKS, NAV_COLUMNS, apply_fills, book_state, engines_only_decisions, load_start,
                        trend_orders,
                        snapshot_prices, value_book, you_orders_from_snapshots)
from lab.orders import ORDER_COLUMNS, load_rules, make_orders
from lab.universe import load_holdings

CARD_TAB, DECISION_TAB, ORDER_TAB, NAV_TAB = "CARDS", "DECISIONS", "V3_ORDERS", "V3_NAV"


DATE_COLUMNS = {"date", "decision_date", "close_date"}


def sheet_date(v):
    """Google Sheets may store a typed date as a day number (46363 = 2026-12-07). Return YYYY-MM-DD text;
    leave anything that is not a plain day number unchanged."""
    text = str(v).strip().lstrip("'")
    try:
        n = float(text)
    except ValueError:
        return v
    if n.is_integer() and 30000 <= n <= 80000:          # 1982..2119: a Sheets date serial, not a year
        return (pd.Timestamp("1899-12-30") + pd.Timedelta(days=int(n))).strftime("%Y-%m-%d")
    return v


def read_tab(client, tab: str) -> list[dict]:
    values = client.get(f"{tab}!A1:Z")
    if not values:
        return []
    head = [str(h).strip() for h in values[0]]
    rows = [dict(zip(head, list(r) + [""] * (len(head) - len(r)))) for r in values[1:] if r and str(r[0]).strip()]
    for row in rows:
        for k in DATE_COLUMNS & row.keys():
            row[k] = sheet_date(row[k])
    return rows


def _num(v):
    return None if v in ("", None) else float(v)


def _orders(client) -> list[dict]:
    rows = read_tab(client, ORDER_TAB)
    for o in rows:
        for k in ("trade_usd", "est_cost_usd", "fill_price_usd", "units"):
            o[k] = _num(o.get(k))
    return rows


def _corp(client) -> list[dict]:
    rows = read_tab(client, "CORP_ACTIONS")
    for r in rows:
        r["date"] = str(r["date"])
    return rows


def do_orders(day: str, client, history, now: str) -> list[dict]:
    rules = load_rules()
    holdings = {h["ticker"]: h for h in load_holdings()}
    start = load_start()
    cards = [c for c in read_tab(client, CARD_TAB) if str(c.get("asof_date")) == day]
    by_ticker = {c["ticker"]: c for c in cards}
    existing = _orders(client)
    done_books = {o["book"] for o in existing if o["decision_date"] == day}
    cio = [d for d in read_tab(client, DECISION_TAB)
           if str(d.get("decision_date")) == day and d.get("role") == "CIO" and d.get("action") not in ("HOLD", "")]
    upto = pd.Timestamp(day) - pd.Timedelta(days=1)
    tradeable = {t for t, v in start.items() if v["tradeable"]}
    markets = {t: h.get("market", "US") for t, h in holdings.items()}
    new = []
    snap = snapshot_prices(read_tab(client, "ETORO_SNAPSHOT"), upto)
    corp = _corp(client)
    for book, decisions in (("COMMITTEE", cio), ("ENGINES_ONLY", engines_only_decisions(cards))):
        if book in done_books or not decisions:
            continue
        units, cash = book_state(book, start, existing, corp, day)
        nav, weights, _, _ = value_book(units, cash, start, history, holdings, upto, snap)
        new += make_orders(decisions, by_ticker, weights, nav, cash, markets, tradeable, day, now, book, rules)
    if "TREND_200D" not in done_books:
        units, cash = book_state("TREND_200D", start, existing, corp, day)
        nav, _, _, _ = value_book(units, cash, start, history, holdings, upto, snap)
        new += trend_orders(day, start, units, cash, nav, history, holdings, upto, rules, now)
    return new


def do_fills_nav(day: str, client, history, now: str, corp: list[dict] | None = None
                 ) -> tuple[list[dict], list[dict]]:
    holdings = {h["ticker"]: h for h in load_holdings()}
    start = load_start()
    corp = corp if corp is not None else _corp(client)
    upto = pd.Timestamp(day) - pd.Timedelta(days=1)
    snapshots = [s for s in read_tab(client, "ETORO_SNAPSHOT") if pd.Timestamp(str(s["date"])) <= upto]
    snap = snapshot_prices(snapshots, upto)
    orders = [o for o in _orders(client) if o["book"] != "YOU"]
    closed = read_tab(client, "ETORO_TRADES")
    you = you_orders_from_snapshots(snapshots, start, now, corp, closed)
    orders += you
    upto_s = upto.strftime("%Y-%m-%d")
    positions = {b: book_state(b, start, orders, corp, upto_s)[0] for b in BOOKS}
    filled = apply_fills(orders, history, holdings, positions) + you
    navs, hold_nav = [], None
    for book in BOOKS:
        units, cash = book_state(book, start, orders, corp, upto_s)
        nav, weights, stale, price_date = value_book(units, cash, start, history, holdings, upto, snap)
        start_nav, _, _, _ = value_book(*book_state("HOLD", start, []), start, history, holdings,
                                        pd.Timestamp("2026-12-04"))
        if book == "HOLD":
            hold_nav = nav
        navs.append({
            "nav_id": f"{day}|{book}", "date": day, "book": book, "nav_usd": round(nav, 2), "cash_usd": round(cash, 2),
            "vs_hold_usd": None, "return_since_start_pct": round(100 * (nav / start_nav - 1), 3) if start_nav else None,
            "positions": sum(1 for u in units.values() if abs(u) > 1e-9), "priced_at_start_price": " ".join(stale),
            "price_date": price_date,
            "note": ("YOU = 4 Dec holdings + real eToro trades from snapshots" if book == "YOU" and snapshots
                     else "YOU: no eToro snapshot yet, equals HOLD" if book == "YOU" else ""),
            "run_id": f"BOOKS-{now}", "created_utc": now})
    # the S&P 500 benchmark: the same starting money put into SPY at the 4 Dec close
    spy = history.get("SPY")
    if spy is not None and navs:
        c0 = spy["close"].loc[:pd.Timestamp("2026-12-04")]
        c1 = spy["close"].loc[:upto]
        if len(c0) and len(c1) and pd.notna(c0.iloc[-1]) and pd.notna(c1.iloc[-1]):
            start_nav = navs[0]["nav_usd"] / (1 + navs[0]["return_since_start_pct"] / 100)
            shares = start_nav / float(c0.iloc[-1])
            for e in sorted((e for e in corp if e["ticker"] == "SPY" and e["kind"] == "DIVIDEND"
                             and e.get("amount_usd") not in (None, "") and e["date"] <= upto_s), key=lambda e: e["date"]):
                px = spy["close"].loc[:pd.Timestamp(e["date"])]
                if len(px) and pd.notna(px.iloc[-1]) and px.iloc[-1] > 0:
                    shares *= 1 + float(e["amount_usd"]) / float(px.iloc[-1])   # dividend reinvested
            nav = shares * float(c1.iloc[-1])
            navs.append({"nav_id": f"{day}|SPY_BENCHMARK", "date": day, "book": "SPY_BENCHMARK",
                         "nav_usd": round(nav, 2), "cash_usd": 0.0, "vs_hold_usd": None,
                         "return_since_start_pct": round(100 * (nav / start_nav - 1), 3), "positions": 1,
                         "priced_at_start_price": "", "price_date": c1.index[-1].strftime("%Y-%m-%d"),
                         "note": "starting money in the S&P 500 (SPY, dividends reinvested)",
                         "run_id": f"BOOKS-{now}", "created_utc": now})
    for n in navs:
        n["vs_hold_usd"] = round(n["nav_usd"] - hold_nav, 2)
    from lab.ledger import RECON_COLUMNS, reconcile_you
    from lab.sheet_writer import write_rows
    recon = reconcile_you(snapshots, start, you, now, corp)
    if recon:
        write_rows("YOU_RECON", RECON_COLUMNS, recon, "recon_id", client)
        last = recon[-1]
        print(f"YOU vs eToro {last['date']}: gap ${last['gap_usd']:,.2f} ({last['note']})")
    return filled, navs


def refresh_corp(client, history, now: str) -> list[dict]:
    """Fetch splits/dividends (Alpha Vantage, cached, <= 6 calls) and store new ones in CORP_ACTIONS."""
    import os
    from datetime import date

    from lab.corporate import CORP_COLUMNS, AVCorporate, raw_events, resolve
    from lab.sheet_writer import write_rows
    holdings = load_holdings()
    try:
        events = raw_events(AVCorporate(os.environ.get("ALPHAVANTAGE_API_KEY", "")), holdings, date.today())
        rows = resolve(events, {h["ticker"]: h for h in holdings}, history, now)
    except Exception as exc:
        print(f"corporate actions: fetch failed ({type(exc).__name__}); using stored ones")
        rows = []
    stored = {r["event_id"] for r in _corp(client)}
    new = [r for r in rows if r["event_id"] not in stored]
    if new:
        write_rows("CORP_ACTIONS", CORP_COLUMNS, new, "event_id", client)
    print(f"corporate actions: {len(new)} new")
    return _corp(client) if new else _corp(client)


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("step", choices=["orders", "fills-nav"])
    p.add_argument("--date", required=True)
    a = p.parse_args(argv)
    from lab.data.history import load_history_cached
    from lab.sheet_writer import SheetsClient, write_rows
    client, history = SheetsClient(), load_history_cached()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if a.step == "orders":
        rows = do_orders(a.date, client, history, now)
        if rows:
            r = write_rows(ORDER_TAB, ORDER_COLUMNS, rows, "order_id", client)
            print(f"V3_ORDERS: {r['added']} added")
        for o in rows:
            print(f"{o['book']:<13}{o['ticker']:<8}{o['action']:<6}conv {o['conviction']}  {o['status']:<13}"
                  f"{'' if o['trade_usd'] is None else round(o['trade_usd'])} {o['reject_reason']}")
        if not rows:
            print("no new orders (no CIO actions today, or already done)")
    else:
        corp = refresh_corp(client, history, now)
        filled, navs = do_fills_nav(a.date, client, history, now, corp)
        if filled:
            write_rows(ORDER_TAB, ORDER_COLUMNS, filled, "order_id", client)
        print(f"fills posted: {len(filled)}")
        r = write_rows(NAV_TAB, NAV_COLUMNS, navs, "nav_id", client)
        for n in navs:
            print(f"{n['book']:<13} NAV ${n['nav_usd']:,.2f}  vs HOLD ${n['vs_hold_usd']:,.2f}  "
                  f"since start {n['return_since_start_pct']}%  stale: {n['priced_at_start_price']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
