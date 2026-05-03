"""
factors.py — Bargain Hunter v4.0
Momentum factors (time-series) + Quality factors (fundamentales actuales)
FIX: accruals_ratio corregido, download con repair=True
"""

import yfinance as yf
import pandas as pd
import numpy as np
from scipy import stats
import time
import warnings
warnings.filterwarnings("ignore")

from config import CONFIG


def download_prices(tickers: list, start: str, end: str,
                    include_volume: bool = True) -> dict:
    """Descarga precios con repair=True para evitar falsos delisting."""
    print(f"\n📥 Descargando precios: {len(tickers)} tickers | {start} → {end}")

    raw = yf.download(
        tickers,
        start=start,
        end=end,
        auto_adjust=True,
        repair=True,          # FIX: evita falsos "possibly delisted"
        progress=False,
        threads=True
    )

    if raw.empty:
        return {"close": pd.DataFrame(), "volume": pd.DataFrame()}

    if isinstance(raw.columns, pd.MultiIndex):
        close  = raw["Close"]
        volume = raw["Volume"] if include_volume else pd.DataFrame()
    else:
        close  = raw[["Close"]]
        volume = raw[["Volume"]] if include_volume else pd.DataFrame()
        if len(tickers) == 1:
            close.columns  = [tickers[0]]
            if not volume.empty:
                volume.columns = [tickers[0]]

    threshold = int(len(close) * 0.8)
    close  = close.dropna(thresh=threshold, axis=1)
    if not volume.empty:
        volume = volume.reindex(columns=close.columns).dropna(thresh=threshold, axis=1)

    print(f"  ✓ {close.shape[1]}/{len(tickers)} tickers | {close.shape[0]} días")
    return {"close": close, "volume": volume}


def build_momentum_factors(price_data: dict) -> dict:
    close  = price_data["close"]
    volume = price_data.get("volume", pd.DataFrame())
    factors = {}

    print("\n⚙️  Construyendo factores de momentum...")

    ret_12m = close.pct_change(252)
    ret_6m  = close.pct_change(126)
    ret_3m  = close.pct_change(63)
    ret_1m  = close.pct_change(21)

    factors["momentum_12_1m"] = ret_12m.subtract(ret_1m)
    factors["momentum_6_1m"]  = ret_6m.subtract(ret_1m)
    factors["momentum_3m"]    = ret_3m
    print("   ✓ momentum_12_1m | momentum_6_1m | momentum_3m")

    # RSI 14
    def rsi(s, w=14):
        d   = s.diff()
        g   = d.clip(lower=0).ewm(span=w, adjust=False).mean()
        l   = (-d).clip(lower=0).ewm(span=w, adjust=False).mean()
        rs  = g / l.replace(0, np.nan)
        return 100 - (100 / (1 + rs))

    factors["rsi_14"] = close.apply(rsi)
    print("   ✓ rsi_14")

    # Trend strength (pendiente R²)
    def trend_slope(series, window=63):
        result = pd.Series(np.nan, index=series.index)
        arr    = series.values
        for i in range(window, len(arr)):
            y = arr[i-window:i]
            ok = ~np.isnan(y)
            if ok.sum() < window * 0.8: continue
            y2, x2 = y[ok], np.where(ok)[0].astype(float)
            try:
                sl, _, r, _, _ = stats.linregress(x2, y2)
                p = arr[i]
                if p and p > 0:
                    result.iloc[i] = (sl / p) * r**2
            except Exception:
                pass
        return result

    trend_df = pd.DataFrame(index=close.index, columns=close.columns, dtype=float)
    for col in close.columns:
        trend_df[col] = trend_slope(close[col])
    factors["trend_strength"] = trend_df
    print("   ✓ trend_strength")

    # Volume expansion
    if not volume.empty:
        vol20 = volume.rolling(20).mean()
        vol60 = volume.rolling(60).mean()
        factors["vol_expansion"] = vol20 / vol60.replace(0, np.nan)
        print("   ✓ vol_expansion")

    print(f"   → {len(factors)} factores de momentum construidos")
    return factors


def build_quality_factors(tickers: list, ticker_meta: dict = None) -> pd.DataFrame:
    """
    FIX principal: accruals_ratio ahora tiene múltiples fallbacks para net_income y OCF.
    ticker_meta: {ticker: {"name":..., "sector":...}}
    """
    print(f"\n⚙️  Descargando fundamentales ({len(tickers)} tickers)...")
    records = []

    for i, ticker in enumerate(tickers):
        row = {"ticker": ticker}
        if ticker_meta:
            row["name"]   = ticker_meta.get(ticker, {}).get("name", "")
            row["sector"] = ticker_meta.get(ticker, {}).get("sector", "")
        try:
            tk   = yf.Ticker(ticker)
            info = tk.info

            row["roe"]              = info.get("returnOnEquity")
            row["roa"]              = info.get("returnOnAssets")
            row["gross_margin"]     = info.get("grossMargins")
            row["operating_margin"] = info.get("operatingMargins")
            row["net_margin"]       = info.get("profitMargins")
            row["debt_to_equity"]   = info.get("debtToEquity")
            row["current_ratio"]    = info.get("currentRatio")
            row["revenue_growth"]   = info.get("revenueGrowth")
            row["earnings_growth"]  = info.get("earningsGrowth")
            row["pe_ratio"]         = info.get("trailingPE")
            row["pb_ratio"]         = info.get("priceToBook")
            row["ps_ratio"]         = info.get("priceToSalesTrailing12Months")
            row["ev_ebitda"]        = info.get("enterpriseToEbitda")
            row["price"]            = info.get("currentPrice") or info.get("regularMarketPrice")
            row["market_cap"]       = info.get("marketCap")

            fcf     = info.get("freeCashflow")
            mkt_cap = info.get("marketCap")
            row["fcf_yield"] = (fcf / mkt_cap) if (fcf and mkt_cap and mkt_cap > 0) else np.nan

            # ── FIX: accruals_ratio con múltiples fuentes ────────
            # Método 1: campos directos
            net_income = (info.get("netIncomeToCommon") or
                          info.get("netIncome") or
                          info.get("regularMarketNetIncome"))

            # Si no hay campo directo, intentar calcular desde EPS × shares
            if net_income is None:
                eps    = info.get("trailingEps")
                shares = info.get("sharesOutstanding") or info.get("impliedSharesOutstanding")
                if eps and shares:
                    net_income = eps * shares

            ocf = (info.get("operatingCashflow") or
                   info.get("totalCashFromOperatingActivities") or
                   info.get("freeCashflow"))  # último recurso

            total_assets = info.get("totalAssets")

            if all(v is not None for v in [net_income, ocf, total_assets]) and total_assets > 0:
                row["accruals_ratio"] = (net_income - ocf) / total_assets
            else:
                row["accruals_ratio"] = np.nan
            # ────────────────────────────────────────────────────

            # Piotroski F-Score simplificado (7 criterios)
            f = 0
            if row.get("roa")            and row["roa"] > 0:            f += 1
            if ocf                        and ocf > 0:                   f += 1
            if row.get("accruals_ratio") is not None and row["accruals_ratio"] < 0: f += 1
            if row.get("current_ratio")  and row["current_ratio"] > 1:  f += 1
            de = row.get("debt_to_equity")
            if de is not None             and de < 100:                  f += 1
            if row.get("gross_margin")   and row["gross_margin"] > 0.2: f += 1
            if row.get("revenue_growth") and row["revenue_growth"] > 0: f += 1
            row["piotroski_f"] = f

            if (i+1) % 30 == 0:
                print(f"   → {i+1}/{len(tickers)} procesados")

            time.sleep(CONFIG["sleep_between_tickers"])

        except Exception:
            pass

        records.append(row)

    df = pd.DataFrame(records).set_index("ticker")

    # Reporte de cobertura
    accruals_cov = df["accruals_ratio"].notna().mean() * 100 if "accruals_ratio" in df.columns else 0
    print(f"\n   Cobertura accruals_ratio: {accruals_cov:.0f}% ({'✓ fix OK' if accruals_cov > 30 else '⚠ todavía bajo'})")

    key_fields = ["roe", "fcf_yield", "gross_margin", "accruals_ratio", "piotroski_f"]
    for f in key_fields:
        if f in df.columns:
            cov = df[f].notna().mean() * 100
            print(f"     {f}: {cov:.0f}%")

    return df


def build_composite_factor(momentum_factors: dict,
                             quality_df: pd.DataFrame,
                             tickers: list) -> pd.DataFrame:
    def zscore(series):
        s = series.reindex(tickers).dropna()
        if len(s) == 0: return series.reindex(tickers) * 0
        if s.std() == 0: return series.reindex(tickers) * 0
        # Con pocos tickers (<5) usa min-max para preservar el ranking relativo
        if len(s) < 5:
            mn, mx = s.min(), s.max()
            if mx == mn: return series.reindex(tickers) * 0
            return ((s - mn) / (mx - mn) - 0.5).reindex(tickers)
        lo, hi = s.quantile(0.025), s.quantile(0.975)
        s2 = s.clip(lo, hi)
        return (s2 - s2.mean()) / s2.std()

    scores = pd.DataFrame(index=tickers)

    # Momentum: último valor de cada time-series
    mom_map = {
        "momentum_12_1m": 0.20, "momentum_6_1m": 0.12,
        "momentum_3m":    0.08, "rsi_14":        0.05,
        "trend_strength": 0.05, "vol_expansion": 0.05,
    }
    for fname, _ in mom_map.items():
        if fname in momentum_factors:
            ts = momentum_factors[fname]
            if isinstance(ts, pd.DataFrame) and not ts.empty:
                scores[f"z_{fname}"] = zscore(ts.iloc[-1])

    # Quality
    qua_map = {
        "roe":            ( 1, 0.15), "fcf_yield":       ( 1, 0.12),
        "gross_margin":   ( 1, 0.08), "piotroski_f":     ( 1, 0.05),
        "revenue_growth": ( 1, 0.05), "accruals_ratio":  (-1, 0.05),
    }
    for fname, (direction, _) in qua_map.items():
        if fname in quality_df.columns:
            scores[f"z_{fname}"] = zscore(quality_df[fname]) * direction

    # Scores dimensionales
    mcols = [c for c in scores.columns if any(m in c for m in ["momentum","rsi","trend","vol"])]
    qcols = [c for c in scores.columns if any(q in c for q in ["roe","fcf","margin","piotroski","growth","accruals"])]

    scores["MOMENTUM_SCORE"] = scores[mcols].mean(axis=1) if mcols else 0.0
    scores["QUALITY_SCORE"]  = scores[qcols].mean(axis=1) if qcols else 0.0

    if "debt_to_equity" in quality_df.columns:
        scores["RISK_SCORE"] = zscore(-quality_df["debt_to_equity"])
    else:
        scores["RISK_SCORE"] = 0.0

    scores["FINAL_SCORE"] = (
        scores["MOMENTUM_SCORE"] * CONFIG["weight_momentum"] +
        scores["QUALITY_SCORE"]  * CONFIG["weight_quality"]  +
        scores["RISK_SCORE"]     * CONFIG["weight_risk"]
    ).fillna(0)

    # Añadir metadata
    if "name" in quality_df.columns:
        scores["name"]   = quality_df["name"]
    if "sector" in quality_df.columns:
        scores["sector"] = quality_df["sector"]

    # Añadir campos clave para el visualizador
    for field in ["roe","fcf_yield","gross_margin","pe_ratio","revenue_growth",
                  "accruals_ratio","piotroski_f","debt_to_equity","price","market_cap"]:
        if field in quality_df.columns:
            scores[field] = quality_df[field]

    print(f"\n   ✓ Score compuesto: {scores['FINAL_SCORE'].notna().sum()} tickers")
    print(f"   Pesos: Momentum={CONFIG['weight_momentum']:.0%} | Quality={CONFIG['weight_quality']:.0%} | Risk={CONFIG['weight_risk']:.0%}")
    return scores
