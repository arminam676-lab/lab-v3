"""The four engines. Each starts as a placeholder and is replaced one at a time."""
from lab.engines.base import NotBuiltEngine


class QuantEngine(NotBuiltEngine):
    """Price and volume patterns -> Qlib signals + LightGBM tree model (step 1d)."""
    name = "quant"
    version = "0.0.0-skeleton"


class FundamentalEngine(NotBuiltEngine):
    """Published company signals (quality, value, estimate changes) -> points formula (step 1e)."""
    name = "fundamental"
    version = "0.0.0-skeleton"


class MacroEngine(NotBuiltEngine):
    """FRED macro data -> market mood + each stock's past sensitivity (step 1e)."""
    name = "macro"
    version = "0.0.0-skeleton"


class NewsEngine(NotBuiltEngine):
    """AI fills a fixed form per story -> formula turns it into a score (step 1e)."""
    name = "news"
    version = "0.0.0-skeleton"


ALL_ENGINES = [QuantEngine, FundamentalEngine, MacroEngine, NewsEngine]
