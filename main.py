"""
main.py — Bargain Hunter v4.0
Orquestador principal

Uso:
  python main.py                              # usa config.py
  python main.py --universe russell2000
  python main.py --universe midcap400 --holding 42
  python main.py --universe sp100             # test rápido
  python main.py --validate-only              # solo factores, sin ranking
  python main.py --no-kill-filters            # más rápido
"""

import os, sys, argparse, warnings
from datetime import datetime
warnings.filterwarnings("ignore")

import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config      import CONFIG
from universe    import get_universe, get_ticker_map, tickers_only
from kill_filters import apply_kill_filters
from factors     import download_prices, build_momentum_factors, build_quality_factors, build_composite_factor
from validator   import validate_all_factors, validate_factor, compare_is_oos
from reporter    import generate_html, save_html


def parse_args():
    p = argparse.ArgumentParser(description="Bargain Hunter v4.0")
    p.add_argument("--universe","-u", choices=[
        "russell2000","midcap400","smallcap600","russell1000",
        "sector_momentum","nasdaq100","growth","value","sp100","sp500","custom"
    ])
    p.add_argument("--holding","-H", type=int)
    p.add_argument("--top","-t", type=int)
    p.add_argument("--no-kill-filters", action="store_true")
    p.add_argument("--validate-only",   action="store_true")
    p.add_argument("--tickers", nargs="+", help="Tickers manuales (ej: AAPL MSFT NVDA)")
    return p.parse_args()


def print_validation_report(results, universe, holding):
    print(f"\n{'='*68}")
    print(f"  VALIDACIÓN DE FACTORES | {universe.upper()} | Holding: {holding}d")
    print(f"{'='*68}")
    header = f"{'Factor':<22} {'IC':>8} {'ICIR':>7} {'t-stat':>8} {'Hit%':>7} {'Q5-Q1':>9} {'Estado':>8}"
    print(f"\n{header}\n{'-'*68}")
    for r in sorted(results, key=lambda x: -(x.get("ic_mean") or -99)):
        ic  = r.get("ic_mean"); icir = r.get("icir"); t = r.get("t_stat")
        hr  = r.get("hit_rate"); spr = r.get("q5_q1_spread")
        ok  = r.get("is_valid")
        def sf(v, f):
            if v is None or (isinstance(v, float) and np.isnan(v)): return "  N/A"
            return format(float(v), f)
        print(f"{r['factor']:<22} {sf(ic,'>8.4f')} {sf(icir,'>7.3f')} {sf(t,'>8.3f')} {sf(hr,'>7.1%')} {sf(spr,'>9.1%')} {'✅ VALID' if ok else '❌':>8}")

    valid = [r for r in results if r.get("is_valid")]
    print(f"\n{'─'*68}")
    print(f"  Factores válidos: {len(valid)}/{len(results)}")
    if not valid:
        print(f"  ⚠ Prueba: python main.py --universe russell2000")


def print_top(scores_df, top_n):
    print(f"\n{'='*68}\n  TOP {top_n} CANDIDATOS HOY\n{'='*68}")
    top = scores_df.nlargest(top_n, "FINAL_SCORE")
    print(f"\n{'#':>3} {'Ticker':<8} {'Empresa':<28} {'Score':>7} {'Mom':>7} {'Qual':>7} {'Risk':>7}")
    print("-"*72)
    for i, (ticker, row) in enumerate(top.iterrows(), 1):
        name = (row.get("name") or "")[:26]
        fs   = row.get("FINAL_SCORE", float("nan"))
        ms   = row.get("MOMENTUM_SCORE", float("nan"))
        qs   = row.get("QUALITY_SCORE", float("nan"))
        rs   = row.get("RISK_SCORE", float("nan"))
        def sf(v):
            return f"{v:>7.3f}" if pd.notna(v) else "    N/A"
        print(f"{i:>3}. {ticker:<8} {name:<28} {sf(fs)} {sf(ms)} {sf(qs)} {sf(rs)}")


def run(args=None):
    t0 = datetime.now()

    if args and args.universe: CONFIG["universe"] = args.universe
    if args and args.holding:  CONFIG["holding_period_days"] = args.holding

    # Tickers manuales: pueden venir como --tickers (CLI) o custom_tickers (server)
    manual_tickers = None
    if args:
        manual_tickers = getattr(args, "tickers", None)
        if not manual_tickers:
            manual_tickers = getattr(args, "custom_tickers", None)
    if manual_tickers:
        CONFIG["universe"] = "custom"
        CONFIG["custom_tickers"] = [t.strip().upper() for t in manual_tickers if t.strip()]
        print(f"  [Manual] Tickers recibidos: {CONFIG['custom_tickers']}")

    universe = CONFIG["universe"]
    holding  = CONFIG["holding_period_days"]
    top_n    = (args.top if args and args.top else None) or CONFIG["top_n_candidates"]
    ts       = datetime.now().strftime("%Y%m%d_%H%M")
    ts_label = datetime.now().strftime("%Y-%m-%d %H:%M")

    print(f"\n{'█'*68}")
    print(f"  BARGAIN HUNTER v4.0 — {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"  Universo: {universe} | Holding: {holding}d")
    print(f"{'█'*68}")

    # 1. Universo
    stocks      = get_universe(universe)
    ticker_meta = get_ticker_map(stocks)

    is_custom = (universe == "custom")

    # 2. Kill filters — en modo custom se saltan para no eliminar tickers elegidos manualmente
    if (args and args.no_kill_filters) or is_custom:
        if is_custom:
            print("\n[Kill Filters] SALTADOS (modo manual — tickers elegidos por el usuario)")
        else:
            print("\n[Kill Filters] SALTADOS")
        passed_tickers = tickers_only(stocks)
        kill_result    = {"passed": passed_tickers, "killed": [], "kill_reasons": {}, "summary": pd.DataFrame()}
    else:
        print(f"\n[Kill Filters]")
        kill_result    = apply_kill_filters(stocks)
        passed_tickers = kill_result["passed"]

    min_tickers = 2 if is_custom else 15
    if len(passed_tickers) < min_tickers:
        print(f"  ✗ Solo {len(passed_tickers)} tickers — mínimo {min_tickers} requerido")
        return

    # 3. Precios IS
    price_is = download_prices(passed_tickers, CONFIG["backtest_start"], CONFIG["backtest_end"])
    if price_is["close"].empty:
        print("  ✗ Sin datos de precios IS"); return

    # 4. Precios OOS
    avail    = list(price_is["close"].columns)
    price_oos = download_prices(avail, CONFIG["oos_start"], CONFIG["oos_end"], include_volume=False)

    # 5. Factores IS
    mom_factors = build_momentum_factors(price_is)

    # 6. Validación IS — se salta en modo custom (pocos tickers no tienen poder estadístico)
    is_results     = []
    oos_comparisons = []
    if not is_custom:
        is_results = validate_all_factors(mom_factors, price_is["close"])
        print_validation_report(is_results, universe, holding)

        # 7. OOS comparison
        if not price_oos["close"].empty:
            valid_factors = [r for r in is_results if r.get("is_valid")]
            if valid_factors:
                mom_oos = build_momentum_factors(download_prices(avail, CONFIG["oos_start"], CONFIG["oos_end"]))
                for r in valid_factors:
                    fn = r["factor"]
                    if fn in mom_oos:
                        oos_r = validate_factor(mom_oos[fn], price_oos["close"], fn)
                        oos_comparisons.append(compare_is_oos(r, oos_r))
    else:
        print(f"\n[Validación] SALTADA (modo manual — {len(passed_tickers)} tickers)")

    # 8. Ranking actual (fundamentales)
    scores_df = None
    if not (args and args.validate_only):
        quality_df = build_quality_factors(passed_tickers, ticker_meta)
        scores_df  = build_composite_factor(mom_factors, quality_df, passed_tickers)
        print_top(scores_df, min(top_n, len(passed_tickers)))

    # 9. Guardar CSV
    os.makedirs("outputs", exist_ok=True)
    prefix = f"outputs/{universe}_{holding}d_{ts}"

    if is_results:
        pd.DataFrame([{k:v for k,v in r.items() if k not in ("ic_series","q_returns")}
                      for r in is_results]).to_csv(f"{prefix}_factors.csv", index=False)

    if scores_df is not None:
        scores_df.nlargest(top_n, "FINAL_SCORE").to_csv(f"{prefix}_top_candidates.csv")

    if kill_result["summary"] is not None and not kill_result["summary"].empty:
        kill_result["summary"].to_csv(f"{prefix}_kill_filters.csv", index=False)

    # 10. Reporte HTML
    html_path = None
    try:
        html = generate_html(
            validation_results = is_results,
            scores_df          = scores_df if scores_df is not None else pd.DataFrame(),
            kill_summary       = kill_result.get("summary", pd.DataFrame()),
            oos_comparisons    = oos_comparisons,
            universe           = universe,
            holding            = holding,
            run_timestamp      = ts_label,
        )
        html_path = save_html(html, universe, holding, ts)
        print(f"\n  📊 Reporte HTML: {html_path}")
    except Exception as e:
        import traceback
        print(f"\n  x Error generando HTML: {e}")
        traceback.print_exc()

    elapsed = (datetime.now() - t0).seconds
    print(f"\n{'─'*68}")
    print(f"  ✅ Completado en {elapsed//60}m {elapsed%60}s")
    if html_path:
        print(f"  📊 Reporte HTML: {html_path}")
        print(f"  Ábrelo en tu browser para el visualizador interactivo")
    print(f"{'─'*68}\n")

    return {"is_results": is_results, "oos": oos_comparisons, "scores": scores_df, "kill": kill_result}


if __name__ == "__main__":
    run(parse_args())
