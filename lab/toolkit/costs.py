"""What a trade really costs on eToro (UK account), so the CIO only trades when it's worth it.

Fees from eToro's UK fees page, checked 5 Dec 2026 (re-check: fees change):
- Real (unleveraged) stocks and ETFs: $0 commission for UK clients.
- UK-listed shares: 0.5% stamp duty (SDRT) on every BUY. ETFs are exempt.
- Crypto: 1% on buying and 1% on selling.
- Spread: eToro adds no spread of its own to real stocks, but you still pay the market's spread.

ASSUMPTIONS (not from eToro, set to be on the cautious side; compare with the trade ticket):
- Full market spread: 0.10% for US stocks, 0.20% for UK stocks. Each trade pays half of it.
- Pound/dollar conversion is left out: eToro charges it on deposits and withdrawals, not per trade.
The spread maths uses Joel Lewis's TransactionCostEstimator (lab/toolkit/joellewis/rebalancing.py).
"""
from __future__ import annotations

import numpy as np

from lab.toolkit.joellewis.rebalancing import TransactionCostEstimator

ETORO_UK = {
    "checked": "2026-12-05",
    "commission_usd": 0.0,
    "stamp_duty_uk_buy": 0.005,
    "crypto_fee_each_way": 0.01,
    "full_spread": {"US": 0.0010, "LSE": 0.0020, "CRYPTO": 0.0, "OTHER": 0.0020},  # assumptions
}


def _is_etf(holding: dict) -> bool:
    return "etf" in str(holding.get("note", "")).lower()


def trade_cost(holding: dict, side: str, value: float, fees: dict = ETORO_UK) -> dict:
    """Cost of one buy or sell of `value` (in the account currency). Returns money and % of value."""
    if side not in ("buy", "sell"):
        raise ValueError("side must be 'buy' or 'sell'")
    market = holding.get("market", "OTHER")
    half_spread_bps = fees["full_spread"].get(market, fees["full_spread"]["OTHER"]) / 2 * 10_000
    base = TransactionCostEstimator.total_cost(np.array([value]), fees["commission_usd"], half_spread_bps)
    stamp = value * fees["stamp_duty_uk_buy"] if (side == "buy" and market == "LSE" and not _is_etf(holding)) else 0.0
    crypto = value * fees["crypto_fee_each_way"] if market == "CRYPTO" else 0.0
    total = base["total_cost"] + stamp + crypto
    return {"spread": base["total_spread_cost"], "commission": base["total_commission"],
            "stamp_duty": stamp, "crypto_fee": crypto, "total": total,
            "pct": total / value if value else 0.0}


def round_trip_pct(holding: dict, fees: dict = ETORO_UK) -> float:
    """Cost of buying now and selling later, as a fraction of the trade (0.007 = 0.7%)."""
    return trade_cost(holding, "buy", 10_000.0, fees)["pct"] + trade_cost(holding, "sell", 10_000.0, fees)["pct"]


def worth_trading(holding: dict, expected_gain: float, safety_margin: float = 2.0,
                  fees: dict = ETORO_UK) -> tuple[bool, str]:
    """Trade only if the expected gain beats the round-trip cost by `safety_margin` times.
    expected_gain is a fraction (0.02 = +2% over the holding period)."""
    cost = round_trip_pct(holding, fees)
    need = cost * safety_margin
    ok = expected_gain > need
    verdict = "worth it" if ok else "not worth it"
    return ok, (f"{verdict}: expected {expected_gain:.2%} vs cost {cost:.2%} "
                f"(needs more than {need:.2%}, {safety_margin:g}x cost)")
