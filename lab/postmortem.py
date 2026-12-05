"""Weekly, descriptive review of original live misses. No training or orders.

Only publishes a bounded JSON receipt in RUN_LOG_V3. Human calls are deliberately
not read here (private HUMAN_REPORT already judges them).
"""
from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
import json
from math import isfinite
import os
from statistics import mean

from lab.news_receipts import LONDON, rows_from_grid, utc_time
from lab.schema import ENGINES, COLUMNS as SCORE_COLUMNS, make_row_id

HORIZONS = (5, 20)
DECISION_COLUMNS = ["decision_id", "decision_date", "role", "ticker", "stance", "action",
                    "conviction", "cited_numbers", "reason", "agent_run_id", "created_utc"]


def _number(value):
    try:
        v = float(value)
        return v if isfinite(v) else None
    except (ValueError, TypeError):
        return None


def _windows(day, market, horizon, us, uk):
    i = bisect_left(us, day)
    if i + horizon > len(us) or us[i] != day:
        return None
    end = us[i + horizon - 1]
    if market == "US":
        entry = day
    elif market == "LSE":
        j = bisect_right(uk, day)
        if j >= len(uk):
            return None
        entry = uk[j]
    else:
        return None  # no verified executable session convention for these assets
    return (entry, end) if entry <= end else None


def mature_outcomes(outs, markets, day, us, uk):
    """Reject legacy, ambiguous, short-window, stale-entry and future rows.

    Include only full US benchmark endpoints and the expected first market
    session, not last-close fallback. A missing case is not a miss.
    """
    from lab.scoring import outcome_id, current_outcomes
    rows = current_outcomes(outs)
    counts = Counter(str(o.get("outcome_id")) for o in rows)
    results = {}
    end_review = date.fromisoformat(day)
    for o in rows:
        ds, ticker = str(o.get("date", "")), str(o.get("ticker", ""))
        h = _number(o.get("horizon_days"))
        oid = str(o.get("outcome_id", ""))
        if h not in HORIZONS or ticker not in markets or counts[oid] != 1:
            continue
        h = int(h)
        if oid != outcome_id(ds, ticker, h):
            continue
        window = _windows(ds, markets[ticker], h, us, uk)
        stamp = utc_time(o.get("created_utc"))
        exc = _number(o.get("excess_return_pct"))
        stock = _number(o.get("stock_return_pct"))
        spy = _number(o.get("spy_return_pct"))
        if (window is None or stamp is None or exc is None or stock is None or spy is None
                or abs((stock - spy) - exc) > 0.002
                or tuple(map(str, (o.get("from_date"), o.get("to_date")))) != window
                or not date.fromisoformat(window[1]) < stamp.date() < end_review):
            continue
        results[(ds, ticker, h)] = dict(outcome_id=oid, excess_pct=exc,
                                         recorded=stamp.date().isoformat(), to_date=window[1])
    return results


def _rank_review(cohorts, outcomes, start, horizon):
    n, reversed_days, tied_days = 0, 0, 0
    worst = None
    for ds, scores in sorted(cohorts.items()):
        pairs = [(s, outcomes[(ds, s["ticker"], horizon)]) for s in scores
                 if (ds, s["ticker"], horizon) in outcomes]
        # Include the entire matched same-day cohort, but only if at least one
        # full outcome was newly recorded/revised during this review week.
        if len(pairs) < 5 or not any(o["recorded"] >= start for _, o in pairs):
            continue
        ordered = sorted(pairs, key=lambda p: (p[0]["raw_score"], p[0]["ticker"]))
        k = len(ordered) // 3
        lo, hi = ordered[k - 1][0]["raw_score"], ordered[-k][0]["raw_score"]
        if lo >= hi:
            continue  # tied score thresholds: no defensible rank groups
        low = [p for p in ordered if p[0]["raw_score"] <= lo]
        high = [p for p in ordered if p[0]["raw_score"] >= hi]
        low_avg = mean(p[1]["excess_pct"] for p in low)
        high_avg = mean(p[1]["excess_pct"] for p in high)
        spread = round(high_avg - low_avg, 3)
        n += 1
        if spread == 0:
            tied_days += 1
        if spread >= 0:
            continue
        reversed_days += 1
        # Representative counterexample from this same cross-section.
        a, ao = min(high, key=lambda p: (p[1]["excess_pct"], p[0]["ticker"]))
        b, bo = max(low, key=lambda p: (p[1]["excess_pct"], p[0]["ticker"]))
        def example(score, outcome):
            return dict(ticker=score["ticker"], score=score["raw_score"],
                        excess_pct=outcome["excess_pct"], forecast_id=score["forecast_id"],
                        outcome_id=outcome["outcome_id"], to_date=outcome["to_date"])
        case = dict(forecast_date=ds, matched=len(pairs), scored=len(scores),
                    n_high=len(high), n_low=len(low), high_avg_excess_pct=round(high_avg, 3),
                    low_avg_excess_pct=round(low_avg, 3), high_minus_low_pp=spread,
                    high_example=example(a, ao), low_example=example(b, bo))
        if worst is None or spread < worst["high_minus_low_pp"]:
            worst = case
    return dict(compared_dates=n, reversed_dates=reversed_days, tied_dates=tied_days, worst=worst)


def _cio_review(decisions, cards, outcomes, start, horizon):
    n, misses, ties = 0, 0, 0
    worst = None
    keys = Counter((str(d.get("decision_date", "")).lstrip("'"), d.get("ticker"))
                   for d in decisions if d.get("role") == "CIO")
    for d in sorted(decisions, key=lambda r: str(r.get("decision_id", ""))):
        ds, ticker = str(d.get("decision_date", "")).lstrip("'"), d.get("ticker")
        stance = d.get("stance")
        if (d.get("role") != "CIO" or stance not in ("UP", "DOWN")
                or keys[(ds, ticker)] != 1 or d.get("decision_id") != f"{ds}|CIO|{ticker}"
                or not d.get("agent_run_id")):
            continue
        card, o = cards.get((ds, ticker)), outcomes.get((ds, ticker, horizon))
        stamp = utc_time(d.get("created_utc"))
        if card is None or o is None or o["recorded"] < start or stamp is None:
            continue
        local = stamp.astimezone(LONDON)
        card_stamp = utc_time(card.get("created_utc"))
        if (card_stamp is None or stamp <= card_stamp
                or local.date().isoformat() != ds or local.time() < time(8, 7)
                or stamp >= datetime.combine(date.fromisoformat(ds), time(8, 40), timezone.utc)):
            continue
        actual = o["excess_pct"]
        if actual == 0:
            ties += 1
            continue
        n += 1
        if (actual > 0) == (stance == "UP"):
            continue
        misses += 1
        count = _number(card.get("engines_with_score"))
        disagreement = _number(card.get("disagreement"))
        risk = str(card.get("risk_level", "")).upper()
        flags = []
        if count is not None and count < 2:
            flags.append("FEWER_THAN_TWO_ENGINES")
        if disagreement is not None and disagreement > 30:
            flags.append("DISAGREEMENT_GT_30")
        if risk == "HIGH":
            flags.append("HIGH_RISK")
        case = dict(forecast_date=ds, ticker=ticker, stance=stance, conviction=_number(d.get("conviction")),
                    excess_pct=actual, decision_id=d["decision_id"], card_id=card["card_id"],
                    outcome_id=o["outcome_id"], to_date=o["to_date"],
                    house_score=_number(card.get("house_score")), engines_with_score=count,
                    disagreement=disagreement, risk_level=risk if risk in ("LOW", "MEDIUM", "HIGH") else None,
                    observed_flags=flags)
        if worst is None or abs(actual) > abs(worst["excess_pct"]):
            worst = case
    return dict(judged_calls=n, missed_calls=misses, zero_excess_calls=ties, worst=worst)


def review(day, scores, cards, decisions, outs, markets, us, uk):
    """Read-only calculation on live score/card cohorts and stored outcomes.

    Rows are descriptive and overlap; report card owns statistical verdicts.
    """
    from lab.earnings_policy import current_scores
    from lab.run_learning import house_rows
    start = (date.fromisoformat(day) - timedelta(days=7)).isoformat()
    outcomes = mature_outcomes(outs, markets, day, us, uk)
    eligible = current_scores(scores, house_rows(cards), source="live", tickers=set(markets))
    cohorts = defaultdict(lambda: defaultdict(list))
    valid_cards = {(str(c["asof_date"]), c["ticker"]): c for c in cards
                   if c.get("card_id") == f"{c['asof_date']}|{c['ticker']}"}
    matched_cards = {}
    for s in eligible:
        ds, ticker, who = str(s["asof_date"]), s["ticker"], s["engine"]
        if ds >= day or s.get("status") not in ("RAW", "OK"):
            continue
        value = _number(s.get("raw_score"))
        if value is None or not 0 <= value <= 100:
            continue
        if who == "house":
            card = valid_cards.get((ds, ticker))
            if card is None:
                continue
            fid = card["card_id"]
            matched_cards[(ds, ticker)] = card
        else:
            fid = make_row_id(ds, who, ticker)
            if s.get("row_id") != fid:
                continue
        cohorts[who][ds].append(dict(ticker=ticker, raw_score=value, forecast_id=fid))
    results = []
    for h in HORIZONS:
        ranks = {who: _rank_review(cohorts[who], outcomes, start, h) for who in ENGINES + ["house"]}
        cio = _cio_review(decisions, matched_cards, outcomes, start, h)
        results.append(dict(horizon_days=h, ranks=ranks, cio=cio))
    any_results = any(r["cio"]["judged_calls"] or r["cio"]["zero_excess_calls"]
                      or any(x["compared_dates"] for x in r["ranks"].values()) for r in results)
    return dict(method="postmortem-v1", status="DIAGNOSTIC_ONLY" if any_results else "NO_ELIGIBLE_RESULTS",
                recorded_from=start, recorded_before=day, horizons=results,
                note="Current live cohorts; complete expected windows only; matched subsets (minimum 5). "
                     "New/revised stored outcomes in the last 7 complete UTC days. "
                     "Counts overlap, examples are descriptive, flags are observed conditions not causes. "
                     "Judging only: never use holdout cases to tune or change beliefs, votes or orders.")


def run(day, client):
    from lab.combiner import CARD_COLUMNS
    from lab.scoring import OUTCOME_COLUMNS
    from lab.universe import load_holdings
    import exchange_calendars as xc
    markets = {h["ticker"]: h["market"] for h in load_holdings()}
    def read(tab, cols, last):
        return rows_from_grid(client.get(f"{tab}!A:{last}"), cols, tab)
    scores = read("ENGINE_SCORES", SCORE_COLUMNS, "M")
    cards = read("CARDS", CARD_COLUMNS, "U")
    decisions = read("DECISIONS", DECISION_COLUMNS, "K")
    outs = read("OUTCOMES", OUTCOME_COLUMNS, "J")
    # Only dates actually asked for by the recorded score batches; ignore
    # malformed dates before building the exchange calendar range.
    dates = []
    for s in scores:
        try:
            ds = date.fromisoformat(str(s.get("asof_date")))
            if ds.isoformat() == s["asof_date"] and ds < date.fromisoformat(day):
                dates.append(ds.isoformat())
        except (ValueError, TypeError):
            pass
    first = min(dates, default=(date.fromisoformat(day) - timedelta(days=30)).isoformat())
    us, uk = ([x.strftime("%Y-%m-%d") for x in xc.get_calendar(name).sessions_in_range(first, day)]
              for name in ("XNYS", "XLON"))
    return review(day, scores, cards, decisions, outs, markets, us, uk)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--date", required=True)
    p.add_argument("--read-only", action="store_true", help="print only; never publish a receipt")
    a = p.parse_args(argv)
    from lab.health import COLUMNS, make_row
    from lab.sheet_writer import SheetsClient, write_rows
    client = SheetsClient()
    now = datetime.now(timezone.utc)
    try:
        if date.fromisoformat(a.date).isoformat() != a.date:
            raise ValueError("date format")
    except ValueError:
        p.error("--date must be YYYY-MM-DD")
    if not a.read_only and a.date != now.astimezone(LONDON).date().isoformat():
        p.error("historical reviews must use --read-only")
    try:
        result = run(a.date, client)
        status, detail = "success", json.dumps(result, separators=(",", ":"), allow_nan=False)
    except Exception as exc:
        status, detail = "failure", f"postmortem could not verify inputs: {type(exc).__name__}"
    print(detail)
    if not a.read_only:
        run_id = os.environ.get("GITHUB_RUN_ID", "")
        key = f"{run_id}|{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}" if run_id else now.isoformat()
        url = f"{os.environ.get('GITHUB_SERVER_URL', '')}/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/{run_id}" if run_id else ""
        row = make_row("postmortem", status, a.date, detail, url, now.strftime("%Y-%m-%dT%H:%M:%SZ"), key)
        write_rows("RUN_LOG_V3", COLUMNS, [row], "log_id", client)
    return 1 if status == "failure" else 0


if __name__ == "__main__":
    raise SystemExit(main())
