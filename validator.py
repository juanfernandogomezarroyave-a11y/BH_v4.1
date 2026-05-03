"""
validator.py — Bargain Hunter v4.0
"""

import pandas as pd
import numpy as np
from scipy import stats
import warnings
warnings.filterwarnings("ignore")

from config import CONFIG


def validate_factor(factor_ts, prices, factor_name, holding_days=None):
    hd = holding_days or CONFIG["holding_period_days"]
    common = factor_ts.columns.intersection(prices.columns)
    ft = factor_ts[common]; pr = prices[common]
    if len(common) < 20:
        return _empty(factor_name, "insufficient_tickers")

    fwd = pr.shift(-hd) / pr - 1
    rebal = ft.index[::21]
    ic_vals, ic_dates = [], []
    n_q = CONFIG.get("n_quintiles", 5)
    q_rets = {q: [] for q in range(1, n_q+1)}

    for date in rebal:
        if date not in ft.index or date not in fwd.index: continue
        fv = ft.loc[date].dropna(); rv = fwd.loc[date].dropna()
        com = fv.index.intersection(rv.index)
        if len(com) < max(20, n_q*3): continue
        f, r = fv[com], rv[com]
        try:
            ic, _ = stats.spearmanr(f, r)
            if not np.isnan(ic):
                ic_vals.append(ic); ic_dates.append(date)
        except Exception: continue
        try:
            labels = pd.qcut(f, q=n_q, labels=range(1, n_q+1), duplicates="drop")
            for q in range(1, n_q+1):
                m = labels == q
                if m.sum() >= 3: q_rets[q].append(r[m].mean())
        except Exception: continue

    if len(ic_vals) < 5:
        return _empty(factor_name, "insufficient_periods")

    ic_s    = pd.Series(ic_vals, index=ic_dates)
    ic_mean = ic_s.mean(); ic_std = ic_s.std()
    icir    = ic_mean / ic_std if ic_std > 0 else 0
    t_stat  = ic_mean / (ic_std / np.sqrt(len(ic_s))) if ic_std > 0 else 0
    hit_rate = (ic_s > 0).mean()
    ppy     = 252 / hd
    qm      = {q: np.mean(v) if v else np.nan for q, v in q_rets.items()}
    q5, q1  = qm.get(n_q, np.nan), qm.get(1, np.nan)
    spread  = (q5 - q1) * ppy if not (np.isnan(q5) or np.isnan(q1)) else np.nan

    return {
        "factor": factor_name, "ic_mean": round(ic_mean,5), "ic_std": round(ic_std,5),
        "icir": round(icir,4), "t_stat": round(t_stat,4), "hit_rate": round(hit_rate,4),
        "n_periods": len(ic_s), "holding_days": hd,
        "q1_ann": round(q1*ppy,4) if not np.isnan(q1) else np.nan,
        "q5_ann": round(q5*ppy,4) if not np.isnan(q5) else np.nan,
        "q5_q1_spread": round(spread,4) if not np.isnan(spread) else np.nan,
        "q_returns": {q: round(v*ppy,4) if not np.isnan(v) else np.nan for q,v in qm.items()},
        "ic_series": ic_s,
        "is_valid": (ic_mean >= CONFIG["min_ic"] and abs(t_stat) >= CONFIG["min_tstat"]
                     and icir >= CONFIG.get("min_icir",0)),
        "status": "valid" if (ic_mean >= CONFIG["min_ic"] and abs(t_stat) >= CONFIG["min_tstat"]) else "invalid",
    }


def _empty(name, reason):
    return {"factor": name, "ic_mean": np.nan, "ic_std": np.nan, "icir": np.nan,
            "t_stat": np.nan, "hit_rate": np.nan, "n_periods": 0,
            "q5_q1_spread": np.nan, "q_returns": {}, "ic_series": pd.Series(dtype=float),
            "is_valid": False, "status": reason}


def validate_all_factors(momentum_factors, prices, verbose=True):
    if verbose:
        print(f"\n🔬 Validando {len(momentum_factors)} factores...")
        print(f"   Período: {prices.index[0].date()} → {prices.index[-1].date()}")
        print(f"   Holding: {CONFIG['holding_period_days']}d | Umbrales: IC≥{CONFIG['min_ic']} |t|≥{CONFIG['min_tstat']}")

    results = []
    for fname, fts in momentum_factors.items():
        if not isinstance(fts, pd.DataFrame) or fts.empty: continue
        if verbose: print(f"   Validando {fname}...", end=" ", flush=True)
        r = validate_factor(fts, prices, fname)
        if verbose:
            if r["status"] in ("insufficient_tickers","insufficient_periods"):
                print(f"⚠ {r['status']}")
            else:
                icon = "✅" if r["is_valid"] else "❌"
                print(f"{icon} IC={r['ic_mean']:.4f} ICIR={r['icir']:.3f} t={r['t_stat']:.2f}")
        results.append(r)

    results.sort(key=lambda x: abs(x.get("ic_mean",0) or 0), reverse=True)
    valid = sum(1 for r in results if r.get("is_valid"))
    if verbose: print(f"\n   ✓ {valid}/{len(results)} factores válidos")
    return results


def compare_is_oos(is_r, oos_r):
    ic_is, ic_oos = is_r.get("ic_mean",np.nan), oos_r.get("ic_mean",np.nan)
    if pd.isna(ic_is) or pd.isna(ic_oos):
        deg, robust = np.nan, False
    else:
        deg = (ic_is - ic_oos) / abs(ic_is) if ic_is != 0 else np.nan
        robust = np.sign(ic_is) == np.sign(ic_oos) and abs(ic_oos) >= abs(ic_is) * 0.5
    return {
        "factor": is_r["factor"], "ic_in_sample": ic_is, "ic_out_sample": ic_oos,
        "ic_degradation": deg, "is_robust": robust,
        "recommendation": "USE" if robust else ("CAUTION" if not pd.isna(ic_oos) else "NO_DATA"),
    }
