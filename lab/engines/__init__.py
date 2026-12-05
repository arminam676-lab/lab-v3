"""The four engines. Each writes one ENGINE_SCORES row per holding per day."""
from lab.engines.fundamental import FundamentalEngine  # company accounts; earnings surprise paused
from lab.engines.macro import MacroEngine              # FRED mood (Markov regimes) + per-stock behaviour
from lab.engines.news import NewsEngine                # ChatGPT fills NEWS_FORMS -> fixed formula
from lab.engines.quant import QuantEngine              # Qlib Alpha158 + LightGBM

ALL_ENGINES = [QuantEngine, FundamentalEngine, MacroEngine, NewsEngine]
