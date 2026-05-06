"""
server.py — Bargain Hunter v4 · Servidor local
================================================
Corre en http://localhost:8765
Hace de puente entre launcher.html y el scanner Python.

USO:
    python server.py

El HTML se conecta a este servidor para:
  - /ping          → verificar que está vivo
  - /scan          → iniciar scan + SSE streaming de progreso
  - /scan/start    → iniciar scan (polling fallback)
  - /scan/status   → estado actual del scan (polling fallback)
  - /company/<t>   → datos extra de una empresa
"""

import json
import os
import sys
import time
import threading
import traceback
from pathlib import Path
from datetime import datetime

# ── Flask ────────────────────────────────────────────────────────────
try:
    from flask import Flask, Response, jsonify, request
    from flask_cors import CORS
except ImportError:
    print("\n❌  Faltan dependencias. Instala con:\n")
    print("    pip install flask flask-cors\n")
    sys.exit(1)

# ── Importar el scanner (mismo directorio) ───────────────────────────
SCANNER_AVAILABLE = False
try:
    _here = str(Path(__file__).resolve().parent)
    if _here not in sys.path:
        sys.path.insert(0, _here)
    from config      import CONFIG
    from universe    import get_universe, get_ticker_map, tickers_only
    from kill_filters import apply_kill_filters
    from factors     import download_prices, build_momentum_factors, build_quality_factors, build_composite_factor
    from validator   import validate_all_factors, validate_factor, compare_is_oos
    import main as scanner_module
    SCANNER_AVAILABLE = True
    print("✅  Scanner importado correctamente")
except ImportError as e:
    print(f"⚠️   No se pudo importar el scanner: {e}")
    print("     El servidor correrá en modo DEMO (carga JSONs existentes)")

app = Flask(__name__)
CORS(app, origins="*")   # Permite que el HTML local se conecte

# ── Estado del scan (para polling fallback) ──────────────────────────
_scan_state = {
    "running": False,
    "done": False,
    "pct": 0,
    "label": "Esperando...",
    "log": "",
    "data": [],
    "error": None,
}
_scan_lock = threading.Lock()


# ══════════════════════════════════════════════════════════════════════
# ENDPOINTS
# ══════════════════════════════════════════════════════════════════════

@app.route("/")
def index():
    """Sirve el launcher.html directamente."""
    from flask import send_from_directory
    return send_from_directory(Path(__file__).parent, "launcher.html")


@app.route("/ping")
def ping():
    """Health check — el launcher verifica que el servidor está vivo."""
    return jsonify({
        "status": "ok",
        "scanner": SCANNER_AVAILABLE,
        "ts": datetime.now().isoformat(),
    })


@app.route("/scan")
def scan_sse():
    """
    Scan con Server-Sent Events (SSE) — el launcher recibe progreso en tiempo real.
    Params: universe, top_n, holding, profile
    """
    universe       = request.args.get("universe", "sp400")
    top_n          = int(request.args.get("top_n", 25))
    holding        = request.args.get("holding", "63d")
    profile        = request.args.get("profile", "balanced")
    custom_tickers = request.args.get("custom_tickers", "")

    def generate():
        def send(type_, **kwargs):
            data = json.dumps(_clean_nans({"type": type_, **kwargs}), default=str)
            return f"data: {data}\n\n"

        yield send("progress", pct=2, label="Iniciando scan...", log=f"Universo: {universe} · Top {top_n}")

        if not SCANNER_AVAILABLE:
            # ── MODO DEMO: busca JSONs guardados ──────────────────────
            yield send("progress", pct=10, label="Modo demo — buscando resultados guardados...", log="Scanner no disponible")
            time.sleep(0.5)

            results = _load_latest_json(universe)
            if results:
                yield send("progress", pct=100, label=f"✅ Cargados {len(results)} candidatos desde archivo", log="")
                time.sleep(0.3)
                yield send("done", data=results)
            else:
                yield send("progress", pct=100, label="Generando datos demo...", log="")
                time.sleep(0.3)
                demo = _generate_demo_data(top_n)
                yield send("done", data=demo)
            return

        # ── SCAN REAL ─────────────────────────────────────────────────
        try:
            # El scanner puede tardar varios minutos. Lo corremos en hilo.
            results_holder = [None]
            error_holder   = [None]

            def _progress_cb(pct, label, log=""):
                pass  # lo usaremos abajo

            def run():
                try:
                    import argparse
                    args = argparse.Namespace(
                        universe=universe,
                        holding=int(holding.replace("d", "")),
                        top=top_n,
                        validate_only=False,
                        no_kill_filters=False,
                        custom_tickers=[t.strip() for t in custom_tickers.split(",") if t.strip()] if custom_tickers else [],
                    )
                    result = scanner_module.run(args)
                    if result and result.get("scores") is not None:
                        scores_df = result["scores"]
                        top_df = scores_df.nlargest(top_n, "FINAL_SCORE").reset_index()
                        results_holder[0] = top_df.to_dict(orient="records")
                    else:
                        results_holder[0] = _load_latest_json(universe)
                except Exception as e:
                    error_holder[0] = str(e)

            t = threading.Thread(target=run, daemon=True)
            t.start()

            # Simula progreso mientras el scanner trabaja
            steps = [
                (5,  "Descargando tickers del universo..."),
                (12, "Calculando kill filters (Altman Z, Beneish M)..."),
                (25, "D1: Calculando métricas de valuación..."),
                (40, "D2: Calidad — ROC, Piotroski, FCF..."),
                (52, "D3: Seguridad — Deuda, Z-score..."),
                (65, "D4: Momentum — 12-1M, RSI, MACD..."),
                (77, "D5: Catalizadores — Insider, institucional..."),
                (88, "D6: Volatilidad — Beta, drawdown..."),
                (95, "Rankeando candidatos finales..."),
            ]
            step_idx = 0
            while t.is_alive():
                if step_idx < len(steps):
                    pct, label = steps[step_idx]
                    yield send("progress", pct=pct, label=label, log=label)
                    step_idx += 1
                time.sleep(3)

            t.join()

            if error_holder[0]:
                yield send("error", message=error_holder[0])
                return

            results = results_holder[0] or []

            # Normaliza los resultados al formato que el HTML entiende
            results = _normalize_results(results)

            yield send("progress", pct=100, label=f"✅ Scan completo — {len(results)} candidatos", log="")
            time.sleep(0.4)
            yield send("done", data=results)

        except Exception as e:
            tb = traceback.format_exc()
            print(f"Error en scan SSE:\n{tb}")
            yield send("error", message=str(e))

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/scan/start", methods=["POST"])
def scan_start():
    """Fallback polling — inicia el scan en background."""
    global _scan_state
    params = request.get_json() or {}

    with _scan_lock:
        if _scan_state["running"]:
            return jsonify({"status": "already_running"})
        _scan_state = {"running":True, "done":False, "pct":0,
                       "label":"Iniciando...", "log":"", "data":[], "error":None}

    def _run():
        global _scan_state
        try:
            if SCANNER_AVAILABLE:
                import argparse
                ct = params.get("custom_tickers", "")
                args = argparse.Namespace(
                    universe=params.get("universe", "sp400"),
                    holding=int(str(params.get("holding", "63d")).replace("d", "")),
                    top=params.get("top_n", 25),
                    validate_only=False,
                    no_kill_filters=False,
                    custom_tickers=[t.strip() for t in ct.split(",") if t.strip()] if ct else [],
                )
                result = scanner_module.run(args)
                if result and result.get("scores") is not None:
                    top_df = result["scores"].nlargest(args.top, "FINAL_SCORE").reset_index()
                    data = top_df.to_dict(orient="records")
                else:
                    data = _load_latest_json(params.get("universe", ""))
            else:
                time.sleep(4)
                data = _generate_demo_data(params.get("top_n", 25))

            data = _normalize_results(data or [])
            with _scan_lock:
                _scan_state.update({"running":False, "done":True, "pct":100,
                                    "label":"Completo", "data":data})
        except Exception as e:
            with _scan_lock:
                _scan_state.update({"running":False, "done":True,
                                    "error":str(e), "pct":100})

    threading.Thread(target=_run, daemon=True).start()
    return jsonify({"status": "started"})


@app.route("/scan/status")
def scan_status():
    """Estado actual del scan para polling."""
    with _scan_lock:
        return jsonify(dict(_scan_state))


@app.route("/company/<ticker>")
def company_info(ticker):
    """Datos extra de una empresa — descripción, logo, etc."""
    try:
        import yfinance as yf
        info = yf.Ticker(ticker).info
        return jsonify({
            "ticker":      ticker,
            "description": info.get("longBusinessSummary", ""),
            "website":     info.get("website", ""),
            "employees":   info.get("fullTimeEmployees"),
            "country":     info.get("country", ""),
            "industry":    info.get("industry", ""),
            "logo_url":    info.get("logo_url", ""),
        })
    except Exception as e:
        return jsonify({"ticker": ticker, "error": str(e)}), 200


@app.route("/export/excel", methods=["POST"])
def export_excel():
    """Genera un Excel con fecha de entrada, precio actual, precio de salida y fecha de salida."""
    try:
        import openpyxl
        from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        return jsonify({"error": "Instala openpyxl: pip install openpyxl"}), 500

    payload = request.get_json() or {}
    data = payload.get("data", [])
    if not data:
        return jsonify({"error": "Sin datos"}), 400

    today = datetime.now().strftime("%Y-%m-%d")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bargain Hunter"

    # Estilos
    hdr_fill  = PatternFill("solid", fgColor="0F1318")
    hdr_font  = Font(bold=True, color="22D3EE", name="Calibri", size=11)
    buy_fill  = PatternFill("solid", fgColor="0D2B22")
    watch_fill = PatternFill("solid", fgColor="2B2200")
    thin = Border(
        left=Side(style="thin", color="222B38"),
        right=Side(style="thin", color="222B38"),
        top=Side(style="thin", color="222B38"),
        bottom=Side(style="thin", color="222B38"),
    )
    center = Alignment(horizontal="center", vertical="center")

    headers = [
        "Ticker", "Empresa", "Sector", "Señal",
        "Fecha Entrada", "Precio Actual", "Precio Entrada", "Precio Salida",
        "Stop-Loss", "Upside %", "Score", "Piotroski", "RSI",
    ]
    ws.append(headers)
    for col_idx, _ in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = center
        cell.border = thin

    # Calcular entry/exit si no vienen
    from reporter import calc_entry_price, calc_exit_price

    for r in data:
        ep = r.get("entry_price") or calc_entry_price(r)
        xp = r.get("exit_price")  or calc_exit_price(r)
        sl = round(float(ep) * 0.93, 2) if ep else None
        cp = r.get("current_price") or r.get("price") or 0
        upside = round((float(xp) - float(cp)) / float(cp) * 100, 1) if xp and cp else None
        signal = (r.get("signal") or "WATCH").upper()

        row = [
            r.get("ticker", ""),
            r.get("company") or r.get("name") or "",
            r.get("sector", ""),
            signal,
            today,                                          # fecha de entrada
            float(cp) if cp else None,
            float(ep) if ep else None,
            float(xp) if xp else None,
            float(sl) if sl else None,
            upside,
            float(r.get("score") or r.get("total_score") or 0),
            r.get("piotroski"),
            float(r.get("rsi")) if r.get("rsi") is not None else None,
        ]
        ws.append(row)
        row_idx = ws.max_row
        fill = buy_fill if signal == "BUY" else watch_fill if signal == "WATCH" else None
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.border = thin
            cell.alignment = Alignment(vertical="center")
            if fill:
                cell.fill = fill
            # Formato de precio
            if col_idx in (6, 7, 8, 9):
                cell.number_format = '"$"#,##0.00'
            elif col_idx == 10:
                cell.number_format = '0.0"%"'

    # Ancho de columnas automático
    col_widths = [10, 28, 18, 8, 14, 14, 14, 14, 12, 10, 8, 10, 8]
    for i, w in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # Freeze header
    ws.freeze_panes = "A2"

    # Guardar en memoria y devolver
    import io
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    return Response(
        buf.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=bargain_hunter.xlsx"},
    )


@app.route("/outputs")
def list_outputs():
    """Lista JSONs guardados en la carpeta outputs/."""
    out_dir = Path("outputs")
    if not out_dir.exists():
        return jsonify([])
    files = sorted(out_dir.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
    return jsonify([str(f) for f in files[:20]])


# ══════════════════════════════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════════════════════════════

def _clean_nans(obj):
    """Recursively replace NaN/Inf floats with None so json.dumps never emits invalid JSON."""
    import math
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else obj
    if isinstance(obj, dict):
        return {k: _clean_nans(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_clean_nans(v) for v in obj]
    return obj


def _load_latest_json(universe: str = "") -> list:
    """Carga el JSON más reciente de la carpeta outputs/."""
    out_dir = Path("outputs")
    if not out_dir.exists():
        return []
    pattern = f"*{universe}*" if universe else "*.json"
    files = sorted(out_dir.glob(pattern), key=lambda f: f.stat().st_mtime, reverse=True)
    if not files:
        # Intenta cualquier JSON
        files = sorted(out_dir.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
    if not files:
        return []
    with open(files[0], "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("results", data.get("candidates", []))


def _normalize_results(results) -> list:
    """Normaliza el output de bh4/factors.py al formato que el HTML espera."""
    if not results:
        return []

    try:
        import pandas as pd
        if isinstance(results, pd.DataFrame):
            results = results.reset_index().to_dict(orient="records")
    except ImportError:
        pass

    if not isinstance(results, list):
        return []

    # Detectar si los scores están en rango pequeño (zscore/minmax) y rescalar a 0-100
    raw_scores = []
    for r in results:
        s = r.get("FINAL_SCORE") or r.get("score") or r.get("total_score") or 0
        try: raw_scores.append(float(s))
        except: raw_scores.append(0.0)
    needs_rescale = raw_scores and (max(raw_scores) - min(raw_scores)) < 10

    if needs_rescale and len(raw_scores) > 1:
        lo, hi = min(raw_scores), max(raw_scores)
        rng = hi - lo if hi != lo else 1
        rescaled = [40 + ((s - lo) / rng) * 55 for s in raw_scores]  # rango 40-95
    elif needs_rescale:
        rescaled = [65.0]  # un solo ticker → score neutro
    else:
        rescaled = raw_scores

    normalized = []
    for i, r in enumerate(results):
        n = dict(r)

        # Ticker: puede venir como índice o columna
        ticker = n.get("ticker") or n.get("Ticker") or n.get("index") or f"TICK{i}"
        n["ticker"] = str(ticker)

        # Score principal (ya rescalado si era necesario)
        n["score"] = round(rescaled[i], 2)

        # Señal basada en score
        if "signal" not in n:
            n["signal"] = "BUY" if n["score"] >= 68 else "WATCH" if n["score"] >= 45 else "SKIP"

        # Precio actual
        n["current_price"] = float(n.get("price") or n.get("current_price") or 0)

        # Empresa y sector
        n["company"] = n.get("name") or n.get("company") or n.get("Company") or ""
        n["sector"]  = n.get("sector") or n.get("Sector") or ""

        # Dimensiones: mapear scores compuestos a d1-d6 (escalar de zscore a rango visual)
        def _dim(val, max_pts):
            try: v = float(val or 0)
            except: v = 0.0
            # Si está en rango zscore (-2..2), mapear a 0..max_pts
            if -3 < v < 3: return round((v + 2) / 4 * max_pts, 1)
            return round(min(v, max_pts), 1)
        n["d1_score"] = _dim(n.get("d1_score") or n.get("QUALITY_SCORE"),  25)
        n["d2_score"] = _dim(n.get("d2_score") or n.get("QUALITY_SCORE"),  20)
        n["d3_score"] = _dim(n.get("d3_score") or n.get("RISK_SCORE"),     15)
        n["d4_score"] = _dim(n.get("d4_score") or n.get("MOMENTUM_SCORE"), 20)
        n["d5_score"] = float(n.get("d5_score") or 0)
        n["d6_score"] = float(n.get("d6_score") or 0)

        # Fundamentales
        n.setdefault("piotroski", n.get("piotroski_f"))
        n.setdefault("pe_ratio",  n.get("pe_ratio"))
        n.setdefault("roe",       n.get("roe"))
        n.setdefault("market_cap", n.get("market_cap"))

        normalized.append(n)

    return [_sanitize_record(r) for r in normalized]


def _sanitize_record(record: dict) -> dict:
    """Replace NaN/Inf float values with None so JSON serialization never breaks."""
    import math
    out = {}
    for k, v in record.items():
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            out[k] = None
        else:
            out[k] = v
    return out


def _generate_demo_data(n: int = 25) -> list:
    """Datos demo para cuando el scanner no está disponible."""
    import random
    tickers = ["AAPL","MSFT","GOOGL","AMZN","META","NVDA","BRK.B","JPM","V","UNH",
               "JNJ","XOM","PG","HD","CVX","MA","PFE","ABBV","KO","LLY",
               "AVGO","CSCO","PEP","TMO","ACN","DHR","TXN","NEE","WMT","CRM"][:n]
    sectors = ["Technology","Healthcare","Finance","Consumer","Energy","Industrials"]
    companies = {
        "AAPL":"Apple Inc","MSFT":"Microsoft Corp","GOOGL":"Alphabet Inc","AMZN":"Amazon.com",
        "META":"Meta Platforms","NVDA":"NVIDIA Corp","BRK.B":"Berkshire Hathaway","JPM":"JPMorgan Chase",
        "V":"Visa Inc","UNH":"UnitedHealth Group","JNJ":"Johnson & Johnson","XOM":"Exxon Mobil",
        "PG":"Procter & Gamble","HD":"Home Depot","CVX":"Chevron","MA":"Mastercard",
        "PFE":"Pfizer Inc","ABBV":"AbbVie Inc","KO":"Coca-Cola","LLY":"Eli Lilly",
        "AVGO":"Broadcom Inc","CSCO":"Cisco Systems","PEP":"PepsiCo","TMO":"Thermo Fisher",
        "ACN":"Accenture","DHR":"Danaher Corp","TXN":"Texas Instruments","NEE":"NextEra Energy",
        "WMT":"Walmart Inc","CRM":"Salesforce",
    }
    data = []
    random.seed(42)
    for t in tickers:
        score = random.uniform(45, 88)
        cp = random.uniform(50, 500)
        sig = "BUY" if score >= 68 else "WATCH" if score >= 52 else "SKIP"
        data.append({
            "ticker": t,
            "company": companies.get(t, t),
            "sector": random.choice(sectors),
            "score": round(score, 2),
            "signal": sig,
            "current_price": round(cp, 2),
            "d1_score": round(random.uniform(8, 23), 1),
            "d2_score": round(random.uniform(6, 19), 1),
            "d3_score": round(random.uniform(5, 14), 1),
            "d4_score": round(random.uniform(5, 19), 1),
            "d5_score": round(random.uniform(2, 9), 1),
            "d6_score": round(random.uniform(2, 9), 1),
            "pe_ratio":  round(random.uniform(10, 35), 1),
            "pb_ratio":  round(random.uniform(1, 8), 2),
            "roe":       round(random.uniform(0.05, 0.35), 3),
            "rsi":       round(random.uniform(28, 72), 1),
            "piotroski": random.randint(3, 9),
            "altman_z":  round(random.uniform(1.5, 5), 2),
            "market_cap": random.randint(10, 3000) * 1_000_000_000,
            "mom_12_1":  round(random.uniform(-0.2, 0.5), 3),
        })
    data.sort(key=lambda x: x["score"], reverse=True)
    return data


# ══════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    PORT = 8765
    print("\n" + "═"*55)
    print("  🎯  Bargain Hunter v4 — Servidor local")
    print("═"*55)
    print(f"  URL:     http://localhost:{PORT}")
    print(f"  Scanner: {'✅ disponible' if SCANNER_AVAILABLE else '⚠️  modo demo'}")
    print(f"  Outputs: {Path('outputs').resolve()}")
    print("═"*55)
    print("  Abre launcher.html en tu browser y listo.")
    print("  Ctrl+C para detener.\n")

    app.run(host="0.0.0.0", port=PORT, debug=False, threaded=True)
