"""What every engine looks like. Each engine is one small class with a score() method."""
from __future__ import annotations

from lab.schema import HORIZON_DAYS, make_row_id


class Engine:
    name = "base"
    version = "0.0.0"

    def score(self, asof_date: str, holdings: list[dict]) -> list[dict]:
        """Return one ENGINE_SCORES row per holding (without run_id and created_utc)."""
        raise NotImplementedError

    def row(self, asof_date: str, ticker: str, status: str, prob=None,
            reason: str = "", data_cutoff: str = "", raw=None) -> dict:
        if status == "OK" and raw is None:
            raw = prob
        return {
            "row_id": make_row_id(asof_date, self.name, ticker),
            "asof_date": asof_date,
            "ticker": ticker,
            "engine": self.name,
            "engine_version": self.version,
            "status": status,
            "raw_score": raw,
            "prob_beat_spy_20d": prob,
            "horizon_days": HORIZON_DAYS,
            "reason": reason,
            "data_cutoff": data_cutoff,
        }


class NotBuiltEngine(Engine):
    """Placeholder until the real engine exists. It writes NOT_BUILT rows with no score."""

    def score(self, asof_date: str, holdings: list[dict]) -> list[dict]:
        return [self.row(asof_date, h["ticker"], "NOT_BUILT", reason="engine not built yet")
                for h in holdings]
