"""
config.py — Bargain Hunter v4.0
"""

CONFIG = {
    # Universo por defecto. Opciones:
    # "russell2000" | "midcap400" | "smallcap600" | "russell1000"
    # "sector_momentum" | "nasdaq100" | "growth" | "value"
    # "sp100" | "sp500" | "custom"
    "universe": "russell2000",

    "custom_tickers": [],

    "backtest_start": "2018-01-01",
    "backtest_end":   "2023-12-31",
    "oos_start":      "2024-01-01",
    "oos_end":        "2025-04-30",

    # 21=1m | 63=3m | 126=6m
    "holding_period_days": 63,

    # Kill filters
    "min_market_cap":      2_000_000_000,
    "min_price":           5.0,
    "max_debt_to_equity":  300.0,
    "max_altman_z_danger": 1.81,
    "min_current_ratio":   0.5,

    # Pesos score final (deben sumar 1.0)
    "weight_momentum": 0.40,
    "weight_quality":  0.40,
    "weight_risk":     0.20,

    # Umbrales validación factores
    "min_ic":      0.04,
    "min_tstat":   1.65,
    "min_icir":    0.30,
    "n_quintiles": 5,

    # APIs opcionales
    "alpha_vantage_key": "YOUR_KEY_HERE",
    "finnhub_key":       "YOUR_KEY_HERE",
    "sec_identity":      "nombre email@gmail.com",
    "use_edgar":         False,
    "use_sentiment":     False,

    # Performance
    "sleep_between_tickers": 0.1,
    "top_n_candidates":      25,
}
