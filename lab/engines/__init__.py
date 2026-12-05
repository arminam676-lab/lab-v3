"""The four engines. Each writes one ENGINE_SCORES row per holding per day."""
from lab.engines.fundamental import FundamentalEngine  # SEC EDGAR accounts + Alpha Vantage surprises
from lab.engines.macro import MacroEngine              # FRED mood (Markov regimes) + per-stock behaviour
from lab.engines.news import NewsEngine                # ChatGPT fills NEWS_FORMS -> fixed formula
from lab.engines.quant import QuantEngine              # Qlib Alpha158 + LightGBM

ALL_ENGINES = [QuantEngine, FundamentalEngine, MacroEngine, NewsEngine]
