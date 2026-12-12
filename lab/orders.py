"""Size formula and rule check for paper orders (Lab v3 rules 4-6, config/rules_v3.json).

The CIO only says: which stock, which direction (BUY/ADD = up, TRIM/EXIT = down) and conviction
1-3. Everything numeric happens here, in code:

  trade % of fund = base 3 x signal x (conviction / 3) x calm
    signal = (house score - 50) / 50          (0 = no signal, 1 = all engines at the top)
    calm   = sqrt(30 / 20-day volatility %), kept between 0.5 and 1.5
  COMMITTEE book (v2, from 2026-12-14, approved by Armin 12 Dec): the committee weighs ALL the
  evidence, not only the house score, so its size does not use the house score:
    trade % of fund = committee base 3 x (conviction / 3) x calm
  and the committee may act against the house score (that disagreement is logged, never blocked).
  ENGINES_ONLY keeps the house-score formula above.
  then: capped at 3% per trade; below 0.5% -> no trade; a stock may not exceed 15% of the fund;
  EXIT sells the whole position; cash may never go below 0 after costs (sales are processed
  first, so their proceeds can pay for that day's buys).

Every decision comes back as an order row with status PENDING_FILL or REJECTED (with the reason).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

RULES_FILE = Path(__file__).resolve().parent.parent / "config" / "rules_v3.json"
UP, DOWN = {"BUY", "ADD"}, {"TRIM", "EXIT"}

ORDER_COLUMNS = [
    "order_id", "decision_date", "book", "ticker", "action", "conviction", "house_score", "vol_20d_pct",
    "signal", "calm", "trade_pct", "trade_usd", "est_cost_usd", "status", "reject_reason",
    "fill_date", "fill_price_usd", "units", "rules_version", "created_utc",
]


def load_rules(path: Path = RULES_FILE) -> dict:
    return json.loads(path.read_text())


def cost_pct(market: str, side: str, rules: dict) -> float:
    key = {"LSE": "LSE", "CRYPTO": "CRYPTO"}.get(market, "US")
    return rules["costs_pct"][f"{key}_{'buy' if side == 'buy' else 'sell'}"]


def size_pct(house_score: float, vol: float | None, conviction: int, rules: dict) -> tuple[float, float, float]:
    """(trade %, signal, calm). Trade % is unsigned; direction comes from the action."""
    s = rules["size"]
    signal = abs(house_score - 50) / 50
    calm = 1.0 if not vol else min(s["calm_max"], max(s["calm_min"], math.sqrt(s["calm_reference_vol_pct"] / vol)))
    pct = min(s["max_trade_pct"], s["base_pct"] * signal * (conviction / 3) * calm)
    return round(pct, 3), round(signal, 3), round(calm, 3)


def committee_size_pct(vol: float | None, conviction: int, rules: dict) -> tuple[float, float, float]:
    """(trade %, signal, calm) for the COMMITTEE book: conviction-led, house score not used (signal = 1)."""
    s = rules["size"]
    base = rules.get("committee_size", {}).get("base_pct", s["base_pct"])
    calm = 1.0 if not vol else min(s["calm_max"], max(s["calm_min"], math.sqrt(s["calm_reference_vol_pct"] / vol)))
    pct = min(s["max_trade_pct"], base * (conviction / 3) * calm)
    return round(pct, 3), 1.0, round(calm, 3)


def make_orders(decisions: list[dict], cards: dict[str, dict], weights: dict[str, float], nav: float,
                cash: float, markets: dict[str, str], tradeable: set[str], asof_date: str,
                created_utc: str, book: str = "COMMITTEE", rules: dict | None = None) -> list[dict]:
    """Turn the CIO's decisions into order rows (PENDING_FILL or REJECTED), applying every rule."""
    rules = rules or load_rules()
    s = rules["size"]
    conviction_led = book == "COMMITTEE" and bool(rules.get("committee_size", {}).get("conviction_led"))
    out, cash_left = [], cash
    # count actions in the CIO's order, but process sales first so their proceeds can fund buys
    numbered = list(enumerate(decisions, 1))
    numbered.sort(key=lambda nd: 0 if str(nd[1].get("action", "")).upper() in DOWN else 1)
    for n, d in numbered:
        t, action = d["ticker"], str(d["action"]).upper()
        conv = int(d.get("conviction") or 0)
        card = cards.get(t, {})
        row = {"order_id": f"{asof_date}|{book}|{t}", "decision_date": asof_date, "book": book, "ticker": t,
               "action": action, "conviction": conv, "house_score": card.get("house_score"),
               "vol_20d_pct": card.get("vol_20d_pct"), "signal": None, "calm": None, "trade_pct": None,
               "trade_usd": None, "est_cost_usd": None, "status": "REJECTED", "reject_reason": "",
               "fill_date": "", "fill_price_usd": None, "units": None,
               "rules_version": rules["version"], "created_utc": created_utc}
        reason = ""
        if n > rules["max_actions_per_day"]:
            reason = f"more than {rules['max_actions_per_day']} actions today"
        elif action not in UP | DOWN:
            reason = f"unknown action {action}"
        elif conv not in rules["conviction_levels"]:
            reason = "conviction must be 1, 2 or 3"
        elif not card or card.get("asof_date") != asof_date:
            reason = "no card for today"
        elif not conviction_led and card.get("house_score") in (None, ""):
            reason = "no card with a house score for today"
        elif t not in tradeable:
            reason = "not tradeable (no daily price)"
        if reason:
            row["reject_reason"] = reason
            row["_n"] = n
            out.append(row)
            continue
        hs = float(card["house_score"]) if card.get("house_score") not in (None, "") else 50.0
        vol = float(card["vol_20d_pct"]) if card.get("vol_20d_pct") not in (None, "") else None
        if conviction_led:
            pct, signal, calm = committee_size_pct(vol, conv, rules)
        else:
            pct, signal, calm = size_pct(hs, vol, conv, rules)
        row.update(signal=signal, calm=calm)
        current = weights.get(t, 0.0)
        if action == "EXIT":
            pct = current
        if action in DOWN:
            pct = min(pct, current)
        if action in UP:
            pct = min(pct, max(0.0, s["max_position_pct"] - current))
        if not conviction_led and ((action in UP and hs <= 50) or (action in DOWN and action != "EXIT" and hs >= 50)):
            reason = f"direction disagrees with the house score ({hs:.0f}); size formula gives 0"
        elif action != "EXIT" and pct < s["min_trade_pct"]:
            reason = f"size {pct:.2f}% is below the {s['min_trade_pct']}% minimum"
        elif action == "EXIT" and current <= 0:
            reason = "nothing to sell"
        note = ""
        if not reason:
            usd = round(pct / 100 * nav, 2)
            side = "buy" if action in UP else "sell"
            cost_rate = cost_pct(markets.get(t, "US"), side, rules) / 100
            cost = round(usd * cost_rate, 2)
            note = ""
            if conviction_led and side == "buy" and usd + cost > cash_left:
                # committee v2: shrink a buy to the cash it has (after the day's sales), if still >= minimum
                fit = round(max(0.0, cash_left) / (1 + cost_rate) - 0.01, 2)
                if nav and fit / nav * 100 >= s["min_trade_pct"]:
                    note = f"reduced to fit cash (asked {pct:.2f}%)"
                    usd, pct = fit, round(fit / nav * 100, 3)
                    cost = round(usd * cost_rate, 2)
            if side == "buy" and usd + cost > cash_left:
                reason = f"not enough cash (${cash_left:,.0f} left, needs ${usd + cost:,.0f})"
            else:
                cash_left += -(usd + cost) if side == "buy" else (usd - cost)
                row.update(trade_pct=round(pct if side == "buy" else -pct, 3),
                           trade_usd=usd if side == "buy" else -usd, est_cost_usd=cost, status="PENDING_FILL")
        row["reject_reason"] = reason or (note if row["status"] == "PENDING_FILL" else "")
        row["_n"] = n
        out.append(row)
    out.sort(key=lambda r: r.pop("_n"))   # report in the CIO's order
    return out
