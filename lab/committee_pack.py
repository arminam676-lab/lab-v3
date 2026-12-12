"""Committee evidence pack: one row per holding per day (+ _MARKET, + _COMPLETE) in COMMITTEE_PACK.

Rule of the lab: AI never does data work or arithmetic. Code gathers and computes every number
here; the AI committee (08:07 London) only reasons over it.

  python -m lab.committee_pack --date YYYY-MM-DD --sheet   (daily job, after fills + NAV)
  python -m lab.committee_pack --date YYYY-MM-DD           (local: builds rows, writes a CSV only)

What it reads (never HUMAN_CALLS / HUMAN_REPORT: the committee stays blind to Armin's calls):
  CARDS, ENGINE_SCORES (today), HISTORY (up to the day before), V3_ORDERS, CORP_ACTIONS,
  ETORO_SNAPSHOT (prices only, as the NAV step does), V3_NAV, ENGINE_TRACK, CALIBRATION,
  NEWS_FORMS + RUN_LOG_V3 (news receipts), config/event_calendar.json.
No look-ahead: everything is cut at 06:10 London on the pack date (news receipts and forms by
their timestamps; orders made before the date; HISTORY closes before the date).
No Alpha Vantage, no FRED download (VIX / 10-year yield stay blank unless HISTORY carries them).

Writing: first write only. If the tab already has rows for the date, nothing is written. Rows go
directly after the last filled row by explicit range, then are read back and compared; the
_COMPLETE row (row_count = rows above it for the date) is written last, after the check.
Every evidence section that cannot be built is left blank and named in data_gaps; it never
stops the other sections. Exit code 1 on any failure; one RUN_LOG_V3 row with step "pack".
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

TAB = "COMMITTEE_PACK"
MARKET = "_MARKET"
COMPLETE = "_COMPLETE"
LONDON = ZoneInfo("Europe/London")
CUTOFF_LOCAL = time(6, 10)          # what exists at 06:10 London on the pack date
REASON_CHARS = 300
RECENT_SESSIONS = 10
NEWS_DAYS, NEWS_MAX, NEWS_COUNT_DAYS = 3, 3, 7
STALE_PRICE_DAYS = 5
FORBIDDEN_TABS = ("HUMAN_CALLS", "HUMAN_REPORT")
NAV_BOOKS = ["COMMITTEE", "ENGINES_ONLY", "HOLD", "TREND_200D", "SPY_BENCHMARK"]
ENGINES = ["quant", "fundamental", "macro", "news"]
OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "committee_pack"

PACK_COLUMNS = [
    # who / when
    "pack_id", "asof_date", "ticker", "market",
    # today's card and engine views
    "house_score", "engines_with_score", "disagreement",
    "quant_score", "fundamental_score", "macro_score", "news_score",
    "quant_reason", "fundamental_reason", "macro_reason", "news_reason",
    # price facts, HISTORY up to the day before asof_date
    "price_date", "ret_1d_pct", "ret_5d_pct", "ret_20d_pct", "ret_60d_pct",
    "excess_vs_spy_5d_pct", "excess_vs_spy_20d_pct", "pct_vs_200d_avg", "vol_20d_pct", "max_drawdown_60d_pct",
    # the books
    "committee_weight_pct", "engines_only_weight_pct", "hold_weight_pct",
    "committee_recent", "days_since_last_committee_action",
    # news and events
    "news_recent", "news_count_7d", "events_next_14d",
    # _MARKET row only
    "vix_last", "vix_change_5d", "dgs10_last", "dgs10_change_5d", "macro_mood",
    "nav_date", "committee_nav_usd", "committee_return_pct", "engines_only_nav_usd", "engines_only_return_pct",
    "hold_nav_usd", "hold_return_pct", "trend_200d_nav_usd", "trend_200d_return_pct",
    "spy_benchmark_nav_usd", "spy_benchmark_return_pct", "committee_cash_pct",
    "engine_track", "calibration",
    # bookkeeping
    "data_gaps", "row_count", "run_id", "created_utc",
]
assert len(PACK_COLUMNS) <= 60 and len(set(PACK_COLUMNS)) == len(PACK_COLUMNS)


# ---------------------------------------------------------------- small helpers

def col_letter(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


LAST_COL = col_letter(len(PACK_COLUMNS))


def cutoff_time(day: str) -> datetime:
    return datetime.combine(date.fromisoformat(day), CUTOFF_LOCAL, LONDON)


def _num(v) -> float | None:
    if v in (None, "") or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _r(x, nd=2):
    return None if x is None or not math.isfinite(x) else round(x, nd)


def _cell(v):
    return "" if v is None else v


def _same(a, b) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return str(a) == str(b)


class GuardedClient:
    """Wraps the Sheets client so the pack can never read Armin's own calls."""

    def __init__(self, client):
        self._c = client

    def get(self, a1):
        if a1.split("!")[0].strip("'").upper().startswith(FORBIDDEN_TABS):
            raise PermissionError("the committee pack must never read HUMAN_* tabs")
        return self._c.get(a1)

    def __getattr__(self, name):
        return getattr(self._c, name)


# ---------------------------------------------------------------- price facts

def price_facts(history, holding: dict, upto: pd.Timestamp) -> tuple[dict, list[str]]:
    """Returns from the holding's own closes up to `upto` (local currency, as HISTORY stores them)."""
    from lab.combiner import volatility_20d
    from lab.data.history import quarantined
    out = {k: None for k in ("price_date", "ret_1d_pct", "ret_5d_pct", "ret_20d_pct", "ret_60d_pct",
                             "excess_vs_spy_5d_pct", "excess_vs_spy_20d_pct", "pct_vs_200d_avg",
                             "vol_20d_pct", "max_drawdown_60d_pct")}
    if history is None:
        return out, ["prices: HISTORY unavailable"]
    pt = holding.get("price_ticker", "")
    df = history.get(pt) if pt else None
    if df is None:
        return out, ["prices: no daily price series" + ("" if pt else " (no price mapping)")]
    visible = df.loc[:upto]
    if visible.empty:
        return out, ["prices: no close before the pack date"]
    last_day = visible.index[-1]
    if quarantined(df, last_day):
        return out, [f"prices: latest bar {last_day.date()} failed HISTORY quality checks"]
    c = visible["close"]
    if pd.isna(c.iloc[-1]):
        return out, [f"prices: latest close {last_day.date()} missing"]
    gaps = []
    out["price_date"] = last_day.strftime("%Y-%m-%d")
    if (upto - last_day).days > STALE_PRICE_DAYS:
        gaps.append(f"prices: last close {out['price_date']} is stale")
    spy = history.get("SPY")
    spy_c = spy["close"].loc[:upto].dropna() if spy is not None and holding.get("price_ticker") != "SPY" else None

    def ret(n):
        if len(c) <= n or pd.isna(c.iloc[-1 - n]) or c.iloc[-1 - n] <= 0:
            return None, None
        return 100 * (float(c.iloc[-1]) / float(c.iloc[-1 - n]) - 1), c.index[-1 - n]

    for n in (1, 5, 20, 60):
        v, start = ret(n)
        out[f"ret_{n}d_pct"] = _r(v)
        if v is None and n != 60:
            gaps.append(f"prices: no {n}-day return")
        if n in (5, 20) and v is not None and spy_c is not None:
            s0, s1 = spy_c.loc[:start], spy_c.loc[:last_day]
            if len(s0) and len(s1) and s0.iloc[-1] > 0:
                out[f"excess_vs_spy_{n}d_pct"] = _r(v - 100 * (float(s1.iloc[-1]) / float(s0.iloc[-1]) - 1))
    if out["ret_60d_pct"] is None:
        gaps.append("prices: fewer than 61 closes")
    closes = c.dropna()
    if len(closes) >= 200:
        avg = float(closes.iloc[-200:].mean())
        out["pct_vs_200d_avg"] = _r(100 * (float(closes.iloc[-1]) / avg - 1))
    else:
        gaps.append(f"prices: only {len(closes)} closes for the 200-day average")
    out["vol_20d_pct"] = volatility_20d(history, holding, upto.strftime("%Y-%m-%d"))
    window = closes.iloc[-61:]
    if len(window) >= 21:
        out["max_drawdown_60d_pct"] = _r(100 * float((window / window.cummax() - 1).min()))
    return out, gaps


# ---------------------------------------------------------------- calendar helpers

def _sessions(start: pd.Timestamp, end: pd.Timestamp) -> list[pd.Timestamp]:
    """New York sessions in [start, end]; plain weekdays if the calendar cannot answer."""
    if end < start:
        return []
    try:
        import exchange_calendars as xc
        return list(xc.get_calendar("XNYS").sessions_in_range(start, end))
    except Exception:
        return list(pd.bdate_range(start, end))


def committee_history(orders: list[dict], ticker: str, day: str) -> tuple[str, int | None]:
    """Last 10 NY sessions of COMMITTEE orders (made before the pack date), newest first,
    and NY sessions since the last COMMITTEE order that was not rejected (blank if none)."""
    asof = pd.Timestamp(day)
    recent = _sessions(asof - pd.Timedelta(days=30), asof - pd.Timedelta(days=1))[-RECENT_SESSIONS:]
    first = recent[0].strftime("%Y-%m-%d") if recent else day
    mine = sorted((o for o in orders if o.get("book") == "COMMITTEE" and o.get("ticker") == ticker
                   and str(o.get("decision_date", "")) < day),
                  key=lambda o: (str(o["decision_date"]), str(o.get("order_id", ""))), reverse=True)
    parts = []
    for o in mine:
        if str(o["decision_date"]) < first:
            break
        conv = _num(o.get("conviction"))
        text = f"{str(o['decision_date'])[5:]} {o.get('action', '')} c{'' if conv is None else int(conv)} {o.get('status', '')}"
        if o.get("status") == "REJECTED" and str(o.get("reject_reason", "")).strip():
            text += f": {str(o['reject_reason']).strip()[:60]}"
        parts.append(text)
    acted = [o for o in mine if o.get("status") != "REJECTED"]
    since = None
    if acted:
        last = pd.Timestamp(str(acted[0]["decision_date"]))
        since = len(_sessions(last + pd.Timedelta(days=1), asof))
    return "; ".join(parts), since


# ---------------------------------------------------------------- news

def valid_news_runs(logs: list[dict], day: str, tickers: set[str], cut: datetime) -> dict[str, datetime]:
    """{run_id: completion time} for every day's news run with a valid OK receipt, as of `cut`."""
    from lab.news_receipts import completion
    d0 = date.fromisoformat(day)
    runs = {}
    for k in range(NEWS_COUNT_DAYS + 1):
        d = d0 - timedelta(days=k)
        receipt, _ = completion(logs, d, tickers, cut)
        if receipt:
            runs[receipt["run_id"]] = receipt["completed"]
    return runs


def news_evidence(forms: list[dict], runs: dict[str, datetime], tickers: set[str], cut: datetime
                  ) -> dict[str, tuple[str, int]]:
    from lab.news_receipts import form_available, utc_time
    seen, good = set(), {}
    for f in forms:
        run = f.get("agent_run_id")
        fid = f.get("form_id")
        if run not in runs or not fid or fid in seen or not form_available(f, runs[run]):
            continue
        seen.add(fid)
        t = str(f.get("ticker", "")).strip().upper()
        pub = utc_time(f.get("published_utc"))
        if t not in tickers or pub is None or pub > cut or pub < cut - timedelta(days=NEWS_COUNT_DAYS):
            continue
        good.setdefault(t, []).append((pub, f))
    out = {}
    for t, items in good.items():
        items.sort(key=lambda x: x[0], reverse=True)
        recent = [f for p, f in items if p >= cut - timedelta(days=NEWS_DAYS)][:NEWS_MAX]
        text = " || ".join(" | ".join(str(f.get(k, "")).strip() for k in
                                      ("published_utc", "event_type", "direction", "magnitude",
                                       "already_priced", "headline", "one_line_why")) for f in recent)
        out[t] = (text, len(items))
    return out


# ---------------------------------------------------------------- events

def event_text(events: list[dict]) -> str:
    return "; ".join(f"{e['date']} {e['subject']} {e['kind']} {e['status']}: {e['label'][:80]}" for e in events)


# ---------------------------------------------------------------- learning summaries

def _holdout() -> tuple[str, str]:
    import json
    h = json.loads((Path(__file__).resolve().parent.parent / "config" / "holdout.json").read_text())
    return h["start"], h["end"]


def track_text(rows: list[dict], day: str) -> str:
    """Engine track records for the committee. Live (holdout) results are judged only, never fed back into
    daily decisions, so engine_live rows are left out while the locked holdout runs (config/holdout.json)."""
    start, end = _holdout()
    in_holdout = start <= day <= end
    rows = [r for r in rows if str(r.get("date", "")) <= day and str(r.get("kind", "")).startswith("engine_")
            and not (in_holdout and str(r.get("kind")) == "engine_live")
            and str(r.get("horizon_days", "")).split(".")[0] == "20"]
    if not rows:
        return ""
    newest = max(str(r["date"]) for r in rows)
    parts = []
    order = {w: i for i, w in enumerate(ENGINES + ["house"])}
    for r in sorted((r for r in rows if str(r["date"]) == newest),
                    key=lambda r: (order.get(r.get("who"), 99), str(r.get("kind")))):
        corr = _num(r.get("avg_rank_corr"))
        n = _num(r.get("n_days"))
        parts.append(f"{r.get('who')} {str(r.get('kind')).replace('engine_', '')} 20d: corr "
                     f"{'n/a' if corr is None else f'{corr:+.3f}'} n={'' if n is None else int(n)}")
    return f"as of {newest}: " + "; ".join(parts)


def calibration_text(rows: list[dict], day: str) -> str:
    from lab.earnings_policy import current_learning
    rows = [r for r in current_learning(rows, "calibration_id") if str(r.get("date", "")) <= day]
    if not rows:
        return ""
    r = max(rows, key=lambda r: str(r["date"]))
    return (f"as of {r['date']}: usable {r.get('usable', '')}; brier_test {r.get('brier_test', '')} "
            f"(coin flip {r.get('brier_test_coinflip', '')}, base rate {r.get('brier_test_baserate', '')})")


MOOD = re.compile(r"mood (calm|normal|stressed) \(stress chance (\d+%)\)")


# ---------------------------------------------------------------- build

def build_pack(day: str, client, history, holdings: list[dict], now: str, run_id: str,
               start: dict | None = None, event_path: Path | None = None) -> tuple[list[dict], list[str]]:
    """All rows for the day (holdings, _MARKET, _COMPLETE last) and the sections that failed."""
    from lab.run_books import read_tab
    client = GuardedClient(client)
    tickers = {h["ticker"] for h in holdings}
    upto = pd.Timestamp(day) - pd.Timedelta(days=1)
    upto_s = upto.strftime("%Y-%m-%d")
    cut = cutoff_time(day)
    failed: list[str] = []
    market_gaps: list[str] = []

    def section(name, fn, default):
        try:
            return fn()
        except Exception as exc:
            failed.append(f"{name} ({type(exc).__name__})")
            market_gaps.append(f"{name}: could not be built ({type(exc).__name__})")
            return default

    # today's cards and engine reasons
    cards = section("cards", lambda: {c["ticker"]: c for c in read_tab(client, "CARDS")
                                      if str(c.get("asof_date")) == day}, {})
    scores = section("engine_scores", lambda: {(r["engine"], r["ticker"]): r for r in read_tab(client, "ENGINE_SCORES")
                                               if str(r.get("asof_date")) == day}, {})
    if not cards:
        # never lock in an empty pack: fail now, so a later (backup) run writes it once the cards exist
        raise RuntimeError(f"no CARDS rows for {day} yet: pack not written (a later run will write it)")

    # orders and book weights (same inputs and cut as the fills + NAV step)
    orders = section("orders", lambda: [o for o in read_tab(client, "V3_ORDERS") if o.get("book") != "YOU"], None)
    weights: dict[str, dict[str, float]] = {}
    committee_cash = None

    def books():
        from lab.ledger import book_state, load_start, snapshot_prices, value_book
        from lab.run_books import _corp, _num as num
        st = start if start is not None else load_start()
        snaps = [s for s in read_tab(client, "ETORO_SNAPSHOT") if pd.Timestamp(str(s["date"])) <= upto]
        snap = snapshot_prices(snaps, upto)
        corp = _corp(client)
        ords = [dict(o) for o in orders]
        for o in ords:
            for k in ("trade_usd", "est_cost_usd", "fill_price_usd", "units"):
                o[k] = num(o.get(k))
        hmap = {h["ticker"]: h for h in holdings}
        out, cash_pct = {}, None
        for book in ("COMMITTEE", "ENGINES_ONLY", "HOLD"):
            units, cash = book_state(book, st, ords, corp, upto_s)
            nav, w, stale, _ = value_book(units, cash, st, history, hmap, upto, snap)
            out[book] = {t: (w.get(t, 0.0)) for t in units}
            out[book]["_stale"] = stale
            if book == "COMMITTEE" and nav:
                cash_pct = round(100 * cash / nav, 2)
        return out, cash_pct

    if orders is not None and history is not None:
        weights, committee_cash = section("book_weights", books, ({}, None))
    elif history is None:
        market_gaps.append("book weights: HISTORY unavailable")
    else:
        market_gaps.append("book weights: V3_ORDERS unavailable")

    # news, from runs with a valid OK receipt only
    def news():
        from lab.health import COLUMNS as LOG_COLUMNS
        from lab.news_receipts import FORM_COLUMNS, rows_from_grid
        logs = rows_from_grid(client.get("RUN_LOG_V3!A:G"), LOG_COLUMNS, "RUN_LOG_V3")
        runs = valid_news_runs(logs, day, tickers, cut)
        forms = rows_from_grid(client.get("NEWS_FORMS!A:N"), FORM_COLUMNS, "NEWS_FORMS")
        return news_evidence(forms, runs, tickers, cut), runs
    news_by_ticker, runs = section("news", news, (None, {}))
    if news_by_ticker is not None and not any(t.astimezone(LONDON).date().isoformat() == day for t in runs.values()):
        market_gaps.append("news: no valid news-reader receipt for this date by 06:10 London")

    # events
    from lab.event_calendar import BANKS, upcoming
    cal = upcoming(day, tickers, event_path) if event_path else upcoming(day, tickers)
    if cal.get("freshness") != "CURRENT":
        market_gaps.append(f"events: calendar {cal.get('freshness')}" +
                           (f" (checked {cal['checked_on']})" if cal.get("checked_on") else ""))
    bank_events = [e for e in cal.get("events", []) if e["subject"] in BANKS]
    cal_ok = cal.get("freshness") in ("CURRENT", "STALE")

    rows = []
    for h in holdings:
        t = h["ticker"]
        gaps = []
        card = cards.get(t, {})
        row = {c: None for c in PACK_COLUMNS}
        row.update(pack_id=f"{day}|{t}", asof_date=day, ticker=t, market=h.get("market", ""),
                   run_id=run_id, created_utc=now)
        if card:
            row["house_score"] = _num(card.get("house_score"))
            row["engines_with_score"] = _num(card.get("engines_with_score"))
            row["disagreement"] = _num(card.get("disagreement"))
            for e in ENGINES:
                row[f"{e}_score"] = _num(card.get(f"{e}_rank"))
        elif cards:
            gaps.append("no card today")
        for e in ENGINES:
            s = scores.get((e, t))
            if s:
                row[f"{e}_reason"] = str(s.get("reason", ""))[:REASON_CHARS]
            elif scores:
                gaps.append(f"no {e} score row")
        facts, pgaps = price_facts(history, h, upto)
        row.update(facts)
        gaps += pgaps
        if weights:
            for book, col in (("COMMITTEE", "committee_weight_pct"), ("ENGINES_ONLY", "engines_only_weight_pct"),
                              ("HOLD", "hold_weight_pct")):
                if t in weights.get(book, {}):
                    row[col] = _r(weights[book][t])
            if t in weights.get("HOLD", {}).get("_stale", []):
                gaps.append("weights: valued at the eToro snapshot or 4 Dec price (no daily close)")
        if orders is not None:
            row["committee_recent"], row["days_since_last_committee_action"] = committee_history(orders, t, day)
        if news_by_ticker is not None:
            text, n = news_by_ticker.get(t, ("", 0))
            row["news_recent"], row["news_count_7d"] = text, n
        if cal_ok:
            row["events_next_14d"] = event_text([e for e in cal["events"] if e["subject"] in (t, *BANKS)])
        row["data_gaps"] = "; ".join(gaps)
        rows.append(row)

    # _MARKET row
    m = {c: None for c in PACK_COLUMNS}
    m.update(pack_id=f"{day}|{MARKET}", asof_date=day, ticker=MARKET, market="US", run_id=run_id, created_utc=now)
    facts, pgaps = price_facts(history, {"price_ticker": "SPY"}, upto)
    for k in ("price_date", "ret_1d_pct", "ret_5d_pct", "ret_20d_pct", "ret_60d_pct", "pct_vs_200d_avg",
              "vol_20d_pct", "max_drawdown_60d_pct"):
        m[k] = facts[k]
    market_gaps = [g.replace("prices:", "SPY:") for g in pgaps] + market_gaps
    market_gaps.append("VIX and 10-year yield: no cached FRED copy in this job (not downloaded)")
    moods = {MOOD.search(str(s.get("reason", ""))) for (e, _), s in scores.items() if e == "macro"} - {None}
    moods = {f"{x.group(1)} (stress chance {x.group(2)})" for x in moods}
    if len(moods) == 1:
        m["macro_mood"] = next(iter(moods))
    else:
        market_gaps.append("macro mood: not in today's macro engine reasons" if not moods else
                           "macro mood: engine rows disagree")

    def navs():
        rows_ = [r for r in read_tab(client, "V3_NAV") if str(r.get("date", "")) <= day]
        latest = {}
        for r in rows_:
            if r.get("book") in NAV_BOOKS and str(r["date"]) >= str(latest.get(r["book"], {}).get("date", "")):
                latest[r["book"]] = r
        return latest
    latest = section("nav", navs, {})
    if latest:
        dates = sorted({str(r["date"]) for r in latest.values()})
        m["nav_date"] = dates[-1]
        if dates != [day]:
            market_gaps.append(f"V3_NAV: newest rows dated {', '.join(dates)}")
        for book in NAV_BOOKS:
            r = latest.get(book)
            key = book.lower()
            if r:
                m[f"{key}_nav_usd"] = _num(r.get("nav_usd"))
                m[f"{key}_return_pct"] = _num(r.get("return_since_start_pct"))
            else:
                market_gaps.append(f"V3_NAV: no {book} row")
    else:
        market_gaps.append("V3_NAV: no rows up to this date")
    m["committee_cash_pct"] = committee_cash
    m["engine_track"] = section("engine_track", lambda: track_text(read_tab(client, "ENGINE_TRACK"), day), "")
    m["calibration"] = section("calibration", lambda: calibration_text(read_tab(client, "CALIBRATION"), day), "")
    if not m["engine_track"]:
        market_gaps.append("engine track: no ENGINE_TRACK 20-day rows yet")
    if not m["calibration"]:
        market_gaps.append("calibration: no current CALIBRATION row yet")
    if cal_ok:
        m["events_next_14d"] = event_text(bank_events)
    m["data_gaps"] = "; ".join(dict.fromkeys(market_gaps))
    rows.append(m)

    done = {c: None for c in PACK_COLUMNS}
    done.update(pack_id=f"{day}|{COMPLETE}", asof_date=day, ticker=COMPLETE, row_count=len(rows),
                run_id=run_id, created_utc=now)
    rows.append(done)
    return rows, failed


# ---------------------------------------------------------------- write

def _verify(client, first: int, rows: list[dict]) -> None:
    got = client.get(f"{TAB}!A{first}:{LAST_COL}{first + len(rows) - 1}")
    for k, r in enumerate(rows):
        want = [_cell(r[c]) for c in PACK_COLUMNS]
        have = (list(got[k]) if k < len(got) else []) + [""] * len(PACK_COLUMNS)
        if not all(_same(g, w) for g, w in zip(have[:len(PACK_COLUMNS)], want)):
            raise RuntimeError(f"{TAB}: read-back mismatch for {r['pack_id']}")


def write_pack(rows: list[dict], client) -> dict:
    """First write only. Returns {"added": n} or {"added": 0, "existing": n}."""
    import urllib.error
    if not rows or rows[-1]["ticker"] != COMPLETE:
        raise RuntimeError("pack must end with its _COMPLETE row")
    day = rows[0]["asof_date"]
    try:
        grid = client.get(f"{TAB}!A1:{LAST_COL}")
    except urllib.error.HTTPError as exc:
        if exc.code == 400:
            raise RuntimeError("COMMITTEE_PACK tab missing") from exc
        raise
    if not grid or not any(str(v).strip() for v in grid[0]):
        if len(grid) > 1:
            raise RuntimeError(f"{TAB}: row 1 is empty but later rows are filled; review manually")
        client.put_many([(f"{TAB}!A1:{LAST_COL}1", [PACK_COLUMNS])])
        back = client.get(f"{TAB}!A1:{LAST_COL}1")
        if not back or [str(h).strip() for h in back[0]] != PACK_COLUMNS:
            raise RuntimeError(f"{TAB}: header read-back failed")
        grid = [list(PACK_COLUMNS)]
    elif [str(h).strip() for h in grid[0]] != PACK_COLUMNS:
        raise RuntimeError(f"{TAB} header does not match; nothing written")
    from lab.run_books import sheet_date
    today = [r for r in grid[1:] if r and (str(r[0]).startswith(day + "|")
                                           or (len(r) > 1 and str(sheet_date(r[1])) == day))]
    if today:
        tick = PACK_COLUMNS.index("ticker")
        if not any(len(r) > tick and r[tick] == COMPLETE for r in today):
            raise RuntimeError(f"{TAB}: {len(today)} rows for {day} without _COMPLETE; partial pack, review manually")
        return {"added": 0, "existing": len(today)}
    first = len(grid) + 1
    body, done = rows[:-1], rows[-1]
    if hasattr(client, "ensure_rows"):
        client.ensure_rows(TAB, first + len(rows))
    client.put_many([(f"{TAB}!A{first}:{LAST_COL}{first + len(body) - 1}",
                      [[_cell(r[c]) for c in PACK_COLUMNS] for r in body])])
    _verify(client, first, body)
    end = first + len(body)
    client.put_many([(f"{TAB}!A{end}:{LAST_COL}{end}", [[_cell(done[c]) for c in PACK_COLUMNS]])])
    _verify(client, end, [done])
    return {"added": len(rows)}


# ---------------------------------------------------------------- CLI

def log_run(client, day: str, status: str, detail: str, now: str) -> None:
    from lab.health import COLUMNS, make_row
    from lab.sheet_writer import write_rows
    url = (f"{os.environ.get('GITHUB_SERVER_URL', '')}/{os.environ.get('GITHUB_REPOSITORY', '')}"
           f"/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    run_key = f"{run_id}|{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}" if run_id else ""
    row = make_row("pack", status, day, detail[:500], url, now, run_key)
    write_rows("RUN_LOG_V3", COLUMNS, [row], "log_id", client)
    print(f"RUN_LOG_V3: pack {row['status']}: {row['detail']}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--date", required=True)
    p.add_argument("--sheet", action="store_true", help="write COMMITTEE_PACK (today's London date only)")
    a = p.parse_args(argv)
    now_dt = datetime.now(timezone.utc)
    now = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    client = None
    try:
        from lab.sheet_writer import SheetsClient
        from lab.universe import load_holdings
        date.fromisoformat(a.date)
        if a.sheet and a.date != now_dt.astimezone(LONDON).date().isoformat():
            raise RuntimeError("live pack only for today's London date")
        client = SheetsClient()
        try:
            from lab.data.history import load_history_cached
            history = load_history_cached()
        except Exception as exc:
            print(f"HISTORY unavailable ({type(exc).__name__}); price facts left blank")
            history = None
        rows, failed = build_pack(a.date, client, history, load_holdings(), now, f"PACK-{now}")
        if a.sheet:
            result = write_pack(rows, client)
            detail = (f"{result['added']} rows written" if result["added"]
                      else f"already written ({result['existing']} rows); nothing changed")
        else:
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            path = OUT_DIR / f"{a.date}.csv"
            with open(path, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=PACK_COLUMNS)
                w.writeheader()
                for r in rows:
                    w.writerow({k: _cell(r[k]) for k in PACK_COLUMNS})
            detail = f"{len(rows)} rows built; local file {path}, Sheet not touched"
        if failed:
            detail += "; sections missing: " + ", ".join(failed)
        status = "partial" if failed else "success"
        print(f"committee pack {a.date}: {detail}")
    except Exception as exc:
        status, detail = "failure", f"{type(exc).__name__}: {exc}"[:300]
        print(f"committee pack FAILED: {detail}")
    if a.sheet and client is not None:
        try:
            log_run(client, a.date, status, detail, now)
        except Exception as exc:
            print(f"RUN_LOG_V3 pack row not written ({type(exc).__name__})")
            status = "failure"
    return 1 if status == "failure" else 0


if __name__ == "__main__":
    sys.exit(main())
