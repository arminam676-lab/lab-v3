"""The four engines. Each starts as a placeholder and is replaced one at a time."""
from lab.engines.base import NotBuiltEngine


from lab.engines.quant import QuantEngine  # Qlib Alpha158 + LightGBM


from lab.engines.fundamental import FundamentalEngine  # SEC EDGAR accounts + Alpha Vantage surprises


class MacroEngine(NotBuiltEngine):
    """FRED macro data -> market mood + each stock's past sensitivity (step 1e)."""
    name = "macro"
    version = "0.0.0-skeleton"


class NewsEngine(NotBuiltEngine):
    """AI fills a fixed form per story -> formula turns it into a score (step 1e)."""
    name = "news"
    version = "0.0.0-skeleton"


ALL_ENGINES = [QuantEngine, FundamentalEngine, MacroEngine, NewsEngine]
