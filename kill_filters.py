"""
kill_filters.py — Bargain Hunter v4.0
Altman Z-Score + Beneish M-Score + filtros básicos
"""

import yfinance as yf
import pandas as pd
import numpy as np
import time
import warnings
warnings.filterwarnings("ignore")

from config import CONFIG


def compute_altman_z(info: dict, tk) -> float:
    try:
        bs  = tk.balance_sheet
        inc = tk.income_stmt
        mkt = info.get("marketCap", np.nan)
        if bs is None or bs.empty or inc is None or inc.empty:
            return np.nan
        bc, ic = bs.columns[0], inc.columns[0]

        def g(df, col, keys):
            for k in keys:
                for idx in df.index:
                    if k.lower() in str(idx).lower():
                        v = df.loc[idx, col]
                        if pd.notna(v): return float(v)
            return np.nan

        ta  = g(bs, bc, ["Total Assets"])
        ca  = g(bs, bc, ["Current Assets", "Total Current Assets"])
        cl  = g(bs, bc, ["Current Liabilities", "Total Current Liabilities"])
        re  = g(bs, bc, ["Retained Earnings"])
        tl  = g(bs, bc, ["Total Liabilities"])
        rev = g(inc, ic, ["Total Revenue", "Revenue"])
        ebt = g(inc, ic, ["EBIT", "Operating Income"])

        if any(pd.isna(v) for v in [ta, ca, cl, re, tl, rev, ebt]) or ta == 0:
            return np.nan

        wc  = ca - cl
        X1  = wc  / ta
        X2  = re  / ta
        X3  = ebt / ta
        X4  = mkt / tl if tl > 0 else np.nan
        X5  = rev / ta
        if pd.isna(X4): return np.nan
        return round(1.2*X1 + 1.4*X2 + 3.3*X3 + 0.6*X4 + 1.0*X5, 3)
    except Exception:
        return np.nan


def compute_beneish_m(info: dict, tk) -> float:
    try:
        bs  = tk.balance_sheet
        inc = tk.income_stmt
        cf  = tk.cashflow
        if any(x is None or (hasattr(x,"empty") and x.empty) for x in [bs, inc, cf]):
            return np.nan
        if bs.shape[1] < 2 or inc.shape[1] < 2:
            return np.nan

        def g(df, ci, keys):
            col = df.columns[ci]
            for k in keys:
                for idx in df.index:
                    if k.lower() in str(idx).lower():
                        v = df.loc[idx, col]
                        if pd.notna(v): return float(v)
            return np.nan

        rev_t  = g(inc, 0, ["Total Revenue", "Revenue"])
        rev_t1 = g(inc, 1, ["Total Revenue", "Revenue"])
        ar_t   = g(bs,  0, ["Accounts Receivable", "Net Receivables"])
        ar_t1  = g(bs,  1, ["Accounts Receivable", "Net Receivables"])
        at_t   = g(bs,  0, ["Total Assets"])
        at_t1  = g(bs,  1, ["Total Assets"])
        ni_t   = g(inc, 0, ["Net Income"])
        cfo_t  = g(cf,  0, ["Operating Cash Flow", "Total Cash From Operating"])

        if any(pd.isna(v) for v in [rev_t, rev_t1, ar_t, ar_t1, at_t, at_t1, ni_t, cfo_t]):
            return np.nan
        if at_t == 0 or at_t1 == 0 or rev_t1 == 0: return np.nan

        DSRI  = (ar_t/rev_t) / (ar_t1/rev_t1)
        SGI   = rev_t / rev_t1
        TATA  = (ni_t - cfo_t) / at_t

        ca_t  = g(bs, 0, ["Current Assets","Total Current Assets"])
        ca_t1 = g(bs, 1, ["Current Assets","Total Current Assets"])
        pp_t  = g(bs, 0, ["Net PPE","Property Plant Equipment"])
        pp_t1 = g(bs, 1, ["Net PPE","Property Plant Equipment"])
        if all(pd.notna(v) for v in [ca_t, ca_t1, pp_t, pp_t1]):
            AQI = (1-(ca_t+pp_t)/at_t) / (1-(ca_t1+pp_t1)/at_t1 or 1e-9)
        else:
            return np.nan

        return round(-4.84 + 0.92*DSRI + 0.528*SGI + 0.404*AQI + 4.679*TATA, 3)
    except Exception:
        return np.nan


def apply_kill_filters(stocks: list, verbose: bool = True) -> dict:
    """
    stocks: lista de dicts {"ticker":..., "name":..., "sector":...}
    """
    tickers = [s["ticker"] for s in stocks]
    meta    = {s["ticker"]: s for s in stocks}

    if verbose:
        print(f"\n🚨 Kill Filters — {len(tickers)} tickers")

    passed = []; killed = []; kill_reasons = {}; scores_data = []

    for i, ticker in enumerate(tickers):
        try:
            tk   = yf.Ticker(ticker)
            info = tk.info
            reasons = []
            row = {"ticker": ticker,
                   "name":   meta[ticker].get("name",""),
                   "sector": meta[ticker].get("sector","")}

            mkt = info.get("marketCap") or 0
            row["market_cap"] = mkt
            if mkt < CONFIG["min_market_cap"]:
                reasons.append(f"market_cap_small (${mkt/1e9:.2f}B)")

            price = info.get("currentPrice") or info.get("regularMarketPrice") or 0
            row["price"] = price
            if price < CONFIG["min_price"]:
                reasons.append(f"price_low (${price:.2f})")

            de = info.get("debtToEquity") or 0
            row["debt_to_equity"] = de
            if de > CONFIG["max_debt_to_equity"]:
                reasons.append(f"extreme_leverage (D/E={de:.0f}%)")

            fcf = info.get("freeCashflow") or 0
            pe  = info.get("trailingPE")   or 0
            row["fcf"] = fcf; row["pe"] = pe
            if fcf < 0 and pe > 30:
                reasons.append(f"value_trap (FCF<0, PE={pe:.1f})")

            eps = info.get("trailingEps") or 0
            row["eps"] = eps
            if eps < 0 and de > 150:
                reasons.append(f"zombie (EPS={eps:.2f}, D/E={de:.0f}%)")

            cr = info.get("currentRatio") or 99
            row["current_ratio"] = cr
            if 0 < cr < CONFIG["min_current_ratio"]:
                reasons.append(f"low_liquidity (CR={cr:.2f})")

            # Altman Z (solo si pasó filtros básicos y use_edgar activo)
            if not reasons and CONFIG.get("use_edgar", False):
                z = compute_altman_z(info, tk)
                row["altman_z"] = z
                if pd.notna(z) and z < CONFIG["max_altman_z_danger"]:
                    reasons.append(f"altman_danger (Z={z:.2f})")

                m = compute_beneish_m(info, tk)
                row["beneish_m"] = m
                if pd.notna(m) and m > -1.78:
                    reasons.append(f"earnings_manipulation_risk (M={m:.2f})")

            row["kill_reasons"] = "; ".join(reasons) if reasons else "PASSED"
            scores_data.append(row)

            if reasons:
                killed.append(ticker); kill_reasons[ticker] = reasons
            else:
                passed.append(ticker)

            if verbose and (i+1) % 25 == 0:
                print(f"   → {i+1}/{len(tickers)} | passed: {len(passed)} | killed: {len(killed)}")

            time.sleep(CONFIG["sleep_between_tickers"])

        except Exception as e:
            killed.append(ticker)
            kill_reasons[ticker] = [f"error: {str(e)[:50]}"]
            scores_data.append({"ticker": ticker, "kill_reasons": f"error: {str(e)[:50]}"})

    if verbose:
        print(f"\n   🟢 Pasaron: {len(passed)}/{len(tickers)}")
        print(f"   🔴 Eliminados: {len(killed)}/{len(tickers)}")
        if kill_reasons:
            all_r = [r.split("(")[0].strip()
                     for rlist in kill_reasons.values() for r in rlist]
            for r, c in pd.Series(all_r).value_counts().head(6).items():
                print(f"     • {r}: {c} ({c/len(tickers)*100:.1f}%)")

    return {
        "passed":       passed,
        "killed":       killed,
        "kill_reasons": kill_reasons,
        "summary":      pd.DataFrame(scores_data),
    }
