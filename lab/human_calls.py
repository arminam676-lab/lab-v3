"""Armin's morning calls vs the engines (judging only).

  python -m lab.human_calls --date YYYY-MM-DD      (Saturdays, after the engine report card)

Plain words:
- Each weekday before 08:00 London, Armin taps UP or DOWN per holding in Notion ("My morning
  calls"), without looking at the lab. At 08:01 a Claude task copies them to HUMAN_CALLS with a
  status: ON_TIME, LATE or MARKET_CLOSED. Only ON_TIME calls are judged.
- A call is RIGHT when the stock's own price moved its way over the next 5 or 20 trading days,
  measured exactly like every engine forecast (OUTCOMES, from the next open; stock_return_pct).
  A move of exactly 0 counts for nobody.
- The engines get the same kind of call: on each day, the house score's top half = UP, bottom
  half = DOWN (a score exactly on the middle = no call). Only the same stocks on the same days
  Armin called are compared, so it is like for like.
- FAIR TEST (the headline): the engines' score is a ranking, not an up/down forecast, and in a
  rising market even their bottom half mostly goes up. So the hit rates are NOT a fair contest.
  The fair test for both is the same skill: did the UP picks beat the DOWN picks? (average
  return of UP picks minus DOWN picks in each period; this cancels the market's overall move).
  Group you_vs_engines compares your spread with the engines' spread on the same calls.
  Hit rates stay as extra information, next to the "always UP" hit rate on the same calls.
- THE AI COMMITTEE: on the days and stocks where the CIO took a view (stance UP/DOWN in DECISIONS),
  both are judged on the committee's own question: did the stock beat the S&P 500 (excess return)?
  Your UP = beat, DOWN = lag. Few overlaps at first (at most 2 CIO views a day). The committee
  can't be trained; this is for judging whether the AI adds anything.
- Evidence is counted in separate 5- or 20-day periods, like the engine report card: 60 daily
  calls on one stock are not 60 separate results. Verdict needs 6+ periods.

Nothing here changes engine votes, calibration or any order. Locked-holdout days are judged
here, which is what the holdout is for.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

import numpy as np

HUMAN_CALL_COLUMNS = ["call_id", "date", "ticker", "call", "confidence", "reason", "notion_edited_utc",
                      "status", "horizon_days", "created_utc"]
HUMAN_REPORT_COLUMNS = ["report_id", "date", "group", "horizon_days", "n_calls", "n_periods", "hit_rate_pct",
                        "compare_hit_rate_pct", "compare_label", "edge_pct", "up_minus_down_pct",
                        "prob_real_pct", "verdict", "note", "created_utc"]
HORIZONS = (5, 20)
MIN_PERIODS = 6
SURE = 0.95

GROUPS = ["you_vs_engines", "you", "engines_same_calls", "agree", "disagree", "you_vs_committee",
          "you_sure_1", "you_sure_2", "you_sure_3"]


def engine_calls(cards: list[dict]) -> dict[tuple[str, str], str]:
    """{(date, ticker): UP/DOWN} from the house score: top half UP, bottom half DOWN, per day."""
    by_day: dict[str, list[tuple[str, float]]] = {}
    for c in cards:
        v = c.get("house_score")
        if v in ("", None):
            continue
        by_day.setdefault(str(c["asof_date"])[:10], []).append((str(c["ticker"]), float(v)))
    out = {}
    for d, rows in by_day.items():
        if len(rows) < 2:
            continue
        mid = float(np.median([v for _, v in rows]))
        for t, v in rows:
            if v > mid:
                out[(d, t)] = "UP"
            elif v < mid:
                out[(d, t)] = "DOWN"
    return out


def committee_calls(decisions: list[dict]) -> dict[tuple[str, str], str]:
    """{(date, ticker): UP/DOWN} from the CIO's stance in DECISIONS (HOLD rows have no stance)."""
    out = {}
    for d in decisions:
        if str(d.get("role", "")).strip() != "CIO":
            continue
        st = str(d.get("stance", "")).strip().upper()
        if st in ("UP", "DOWN"):
            out[(str(d.get("decision_date", "")).lstrip("'")[:10], str(d.get("ticker", "")).strip())] = st
    return out


def _right(call: str, ret: float) -> bool | None:
    if ret == 0:
        return None
    return (ret > 0) == (call == "UP")


def judged_calls(calls: list[dict], outs: list[dict], eng: dict, h: int) -> list[dict]:
    """ON_TIME UP/DOWN calls with a matured h-day outcome, one per (date, ticker)."""
    ret, exc = {}, {}
    for o in outs:
        if int(float(o["horizon_days"])) != h or o.get("stock_return_pct") in ("", None):
            continue
        k = (str(o["date"])[:10], str(o["ticker"]))
        ret[k] = float(o["stock_return_pct"])
        if o.get("excess_return_pct") not in ("", None):
            exc[k] = float(o["excess_return_pct"])
    seen, out = set(), []
    for c in calls:
        key = (str(c["date"]).lstrip("'")[:10], str(c["ticker"]).strip())
        call = str(c.get("call", "")).strip().upper()
        if str(c.get("status", "")).strip().upper() != "ON_TIME" or call not in ("UP", "DOWN"):
            continue
        if key in seen or key not in ret:
            continue
        r = ret[key]
        you = _right(call, r)
        if you is None:
            continue
        seen.add(key)
        e = eng.get(key)
        out.append({"date": key[0], "ticker": key[1], "call": call, "ret": r, "exc": exc.get(key),
                    "sure": str(c.get("confidence", "")).strip(), "you_right": you,
                    "eng_call": e, "eng_right": _right(e, r) if e else None})
    return out


def _periods(rows: list[dict], h: int, value) -> list[float]:
    """Average a per-row value inside each separate h-day period; one number per period."""
    from lab.validation import block_of
    per: dict[int, list[float]] = {}
    for r in rows:
        v = value(r)
        if v is not None:
            per.setdefault(block_of(r["date"], h), []).append(float(v))
    return [float(np.mean(v)) for _, v in sorted(per.items())]


def _prob_positive(x: list[float]) -> float | None:
    """One-sided chance (0-1) the true average of x is above 0 (t-test over periods)."""
    from scipy.stats import t as tdist
    a = np.array(x, dtype=float)
    if len(a) < 3 or a.std(ddof=1) == 0:
        return None
    tt = a.mean() / (a.std(ddof=1) / np.sqrt(len(a)))
    return float(tdist.cdf(tt, df=len(a) - 1))


def _spread_by_period(rows: list[dict], h: int, who: str) -> dict[int, float]:
    """{period: average return of `who`'s UP picks minus its DOWN picks} (periods with both)."""
    from lab.validation import block_of
    per: dict[int, list[dict]] = {}
    for r in rows:
        per.setdefault(block_of(r["date"], h), []).append(r)
    out = {}
    for b, v in per.items():
        up = [r["ret"] for r in v if r[who] == "UP"]
        dn = [r["ret"] for r in v if r[who] == "DOWN"]
        if up and dn:
            out[b] = float(np.mean(up) - np.mean(dn))
    return out


def _verdict(out: dict, series: list[float]) -> dict:
    p = _prob_positive(series)
    if p is not None:
        out["prob_real_pct"] = round(100 * p, 1)
    if out["n_periods"] < MIN_PERIODS:
        out["note"] += f"; need {MIN_PERIODS}+ periods before any verdict"
    elif p is not None and p >= SURE:
        out["verdict"] = "beats the comparison"
    elif p is not None and p <= 1 - SURE:
        out["verdict"] = "worse than the comparison"
    else:
        out["note"] += "; can't tell from luck yet"
    return out


def _up_minus_down(rows: list[dict], h: int, who: str) -> float | None:
    from lab.validation import block_of
    per: dict[int, list[dict]] = {}
    for r in rows:
        per.setdefault(block_of(r["date"], h), []).append(r)
    spreads = []
    for v in per.values():
        up = [r["ret"] for r in v if r[who] == "UP"]
        dn = [r["ret"] for r in v if r[who] == "DOWN"]
        if up and dn:
            spreads.append(np.mean(up) - np.mean(dn))
    return round(float(np.mean(spreads)), 3) if spreads else None


def _row(day, group, h, rows, hit_key, compare, label, now, verdict_from=None, up_down_who=None,
         verdict_series=None, note=""):
    from lab.validation import independent_periods
    n = len(rows)
    out = {"report_id": f"{day}|{group}|{h}", "date": day, "group": group, "horizon_days": h, "n_calls": n,
           "n_periods": independent_periods([r["date"] for r in rows], h) if n else 0,
           "hit_rate_pct": None, "compare_hit_rate_pct": None, "compare_label": label, "edge_pct": None,
           "up_minus_down_pct": None, "prob_real_pct": None, "verdict": "no evidence yet",
           "note": "no matured calls yet", "created_utc": now}
    if not n:
        return out
    out["hit_rate_pct"] = round(100 * float(np.mean([r[hit_key] for r in rows])), 1)
    if compare is not None:
        out["compare_hit_rate_pct"] = round(100 * float(np.mean([compare(r) for r in rows])), 1)
        out["edge_pct"] = round(out["hit_rate_pct"] - out["compare_hit_rate_pct"], 1)
    if up_down_who:
        out["up_minus_down_pct"] = _up_minus_down(rows, h, up_down_who)
    out["note"] = f"{n} calls in {out['n_periods']} separate {h}-day periods" + (f"; {note}" if note else "")
    if verdict_series is not None:
        return _verdict(out, verdict_series(rows))
    if verdict_from is not None:
        return _verdict(out, _periods(rows, h, verdict_from))
    return out


def report(calls: list[dict], outs: list[dict], cards: list[dict], day: str, now: str,
           decisions: list[dict] | None = None) -> list[dict]:
    eng = engine_calls(cards)
    cio = committee_calls(decisions or [])
    always_up = lambda r: (r["ret"] > 0)  # noqa: E731
    hit_note = "hit rate is extra info, not a fair contest with the engines"
    rows = []
    for h in HORIZONS:
        j = judged_calls(calls, outs, eng, h)
        both = [r for r in j if r["eng_right"] is not None]
        agree = [r for r in both if r["call"] == r["eng_call"]]
        disagree = [r for r in both if r["call"] != r["eng_call"]]

        def spread_gap(rs, h=h):
            you, en = _spread_by_period(rs, h, "call"), _spread_by_period(rs, h, "eng_call")
            return [you[b] - en[b] for b in sorted(set(you) & set(en))]

        # headline fair test: your UP-minus-DOWN spread vs the engines' on the same calls
        r = _row(day, "you_vs_engines", h, both, "you_right", lambda r: r["eng_right"],
                 "engines' hit rate on the same calls", now, up_down_who="call",
                 verdict_series=spread_gap,
                 note="fair test: verdict compares your UP-minus-DOWN spread with the engines'")
        rows.append(r)
        rows.append(_row(day, "you", h, j, "you_right", always_up, "always UP on the same calls", now,
                         up_down_who="call",
                         verdict_series=lambda rs, h=h: list(_spread_by_period(rs, h, "call").values()),
                         note="verdict: did your UP picks beat your DOWN picks"))
        rows.append(_row(day, "engines_same_calls", h, both, "eng_right", always_up, "always UP on the same calls",
                         now, up_down_who="eng_call",
                         verdict_series=lambda rs, h=h: list(_spread_by_period(rs, h, "eng_call").values()),
                         note="verdict: did the engines' top half beat their bottom half; " + hit_note))
        rows.append(_row(day, "agree", h, agree, "you_right", always_up, "always UP on the same calls", now,
                         up_down_who="call",
                         verdict_series=lambda rs, h=h: list(_spread_by_period(rs, h, "call").values())))
        rows.append(_row(day, "disagree", h, disagree, "you_right", lambda r: r["eng_right"],
                         "engines right when you disagreed", now, note=hit_note,
                         verdict_from=lambda r: float(r["you_right"]) - float(r["eng_right"])))
        # the AI committee, on its own question (beat the S&P 500?), where the CIO took a view
        com = []
        for r in j:
            st = cio.get((r["date"], r["ticker"]))
            if st and r["exc"] not in (None, 0):
                com.append(dict(r, you_beat=(r["exc"] > 0) == (r["call"] == "UP"),
                                cio_beat=(r["exc"] > 0) == (st == "UP")))
        rows.append(_row(day, "you_vs_committee", h, com, "you_beat", lambda r: r["cio_beat"],
                         "AI committee right (vs the S&P 500) on the same calls", now,
                         note="judged on beating the S&P 500 (your UP = beat); few overlaps at first",
                         verdict_from=lambda r: float(r["you_beat"]) - float(r["cio_beat"])))
        for s_ in ("1", "2", "3"):
            rows.append(_row(day, f"you_sure_{s_}", h, [r for r in j if r["sure"] == s_], "you_right", always_up,
                             "always UP on the same calls", now, up_down_who="call"))
    return rows


def run(day: str, client, now: str) -> list[dict]:
    from lab.run_books import read_tab
    from lab.scoring import current_outcomes
    calls = read_tab(client, "HUMAN_CALLS")
    outs = current_outcomes(read_tab(client, "OUTCOMES"))
    cards = read_tab(client, "CARDS")
    decisions = read_tab(client, "DECISIONS")
    return report(calls, outs, cards, day, now, decisions)


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--date", required=True)
    a = p.parse_args(argv)
    from lab.sheet_writer import SheetsClient, write_rows
    client = SheetsClient()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = run(a.date, client, now)
    write_rows("HUMAN_REPORT", HUMAN_REPORT_COLUMNS, rows, "report_id", client)
    for r in rows:
        print(f"{r['group']:<20} h={r['horizon_days']:<3} calls={r['n_calls']:<4} periods={r['n_periods']:<3} "
              f"hit={r['hit_rate_pct']} vs {r['compare_hit_rate_pct']} -> {r['verdict']}: {r['note']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
