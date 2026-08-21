"""
MPIA-PLUS: Backtest de P_base (Capa 2)
========================================
Valida la fórmula estimate_p_base() contra resultados reales históricos.

Metodología (walk-forward, sin lookahead bias):
  Para cada día t:
    1. Calcula p_base usando SOLO datos disponibles hasta t (close, change, F&G de t)
    2. Compara contra resultado_real = ¿subió el precio en t+1?
    3. Acumula Brier Score y accuracy

Fuentes históricas usadas (gratis, sin key):
  - Binance klines diarias (price_change_24h_pct derivado de close-to-close)
  - Alternative.me F&G histórico (limit=0 → todo el histórico disponible)

Nota: bid_ask_ratio NO tiene histórico gratuito → se fija en 1.0 (neutral)
para todo el backtest. Esto es una limitación conocida y documentada:
el backtest valida el 80% de la fórmula (momentum + F&G), no el 100%.

Uso:
  python src/backtest_p_base.py BTC 180
"""

import sys
import os
import requests
from pathlib import Path
from datetime import datetime, timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.capas.capaDos_detection import estimate_p_base
from src.capas.capaUno_ingesta_datos import ASSETS


def fetch_binance_daily_closes(symbol: str, days: int) -> list[dict]:
    """Klines diarias: [{date, close, change_pct}, ...] ordenado cronológico."""
    url = "https://api.binance.com/api/v3/klines"
    params = {"symbol": symbol, "interval": "1d", "limit": days + 1}
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    raw = resp.json()

    out = []
    for i, k in enumerate(raw):
        date = datetime.utcfromtimestamp(k[0] / 1000).date()
        close = float(k[4])
        if i == 0:
            change_pct = 0.0
        else:
            prev_close = float(raw[i - 1][4])
            change_pct = round((close - prev_close) / prev_close * 100, 4)
        out.append({"date": date, "close": close, "change_pct": change_pct})
    return out


def fetch_fear_greed_history() -> dict:
    """Retorna {date: fear_greed_value} — limit=0 trae todo el histórico."""
    url = "https://api.alternative.me/fng/"
    resp = requests.get(url, params={"limit": 0, "format": "json"}, timeout=15)
    resp.raise_for_status()
    data = resp.json().get("data", [])

    out = {}
    for d in data:
        date = datetime.utcfromtimestamp(int(d["timestamp"])).date()
        out[date] = int(d["value"])
    return out


def run_backtest(asset: str, days: int = 180) -> dict:
    symbol = ASSETS[asset]["binance_symbol"]
    print(f"[Backtest] Descargando {days} días de {symbol}...")

    closes = fetch_binance_daily_closes(symbol, days)
    fg_history = fetch_fear_greed_history()

    results = []
    for i in range(len(closes) - 1):  # -1: necesitamos el día SIGUIENTE como resultado
        today = closes[i]
        tomorrow = closes[i + 1]

        fg = fg_history.get(today["date"], 50)  # 50 = neutral si falta ese día

        p_base = estimate_p_base(
            price_change_24h_pct=today["change_pct"],
            bid_ask_ratio=1.0,  # sin histórico disponible — neutral fijo
            fear_greed=fg,
        )

        resultado_real = 1.0 if tomorrow["close"] > today["close"] else 0.0

        results.append({
            "date": today["date"],
            "p_base": p_base,
            "fear_greed": fg,
            "resultado_real": resultado_real,
        })

    return _compute_metrics(asset, results)


def _compute_metrics(asset: str, results: list[dict]) -> dict:
    n = len(results)
    if n == 0:
        return {"error": "sin datos"}

    brier = sum((r["p_base"] - r["resultado_real"]) ** 2 for r in results) / n

    # Accuracy: p_base>0.5 predice UP, <0.5 predice DOWN
    aciertos = sum(
        1 for r in results
        if (r["p_base"] > 0.5 and r["resultado_real"] == 1.0)
        or (r["p_base"] < 0.5 and r["resultado_real"] == 0.0)
    )
    accuracy = aciertos / n

    # Calibración por bins (¿cuando digo 60-70%, acierto realmente ~60-70% de las veces?)
    bins = {"0.45-0.55": [], "0.55-0.65": [], "0.65-0.75": [], "otros": []}
    for r in results:
        p = r["p_base"]
        if 0.45 <= p < 0.55: bins["0.45-0.55"].append(r["resultado_real"])
        elif 0.55 <= p < 0.65: bins["0.55-0.65"].append(r["resultado_real"])
        elif 0.65 <= p < 0.75: bins["0.65-0.75"].append(r["resultado_real"])
        else: bins["otros"].append(r["resultado_real"])

    calibracion = {
        k: round(sum(v) / len(v), 3) if v else None
        for k, v in bins.items()
    }

    return {
        "asset": asset,
        "n_dias": n,
        "brier_score": round(brier, 4),
        "accuracy": round(accuracy, 3),
        "calibracion_por_bin": calibracion,
        "n_por_bin": {k: len(v) for k, v in bins.items()},
    }


def print_report(m: dict):
    print(f"\n{'='*60}")
    print(f"  BACKTEST P_BASE — {m['asset']} | {m['n_dias']} días")
    print(f"{'='*60}")
    print(f"  Brier Score: {m['brier_score']}  "
          f"({'bueno' if m['brier_score'] < 0.20 else 'revisar formula' if m['brier_score']<0.30 else 'malo'})")
    print(f"  Accuracy:    {m['accuracy']:.1%}  (0.50 = igual que moneda)")
    print(f"\n  Calibración (¿cuando p_base dice X%, acierta X% de las veces?):")
    for bin_name, real_rate in m["calibracion_por_bin"].items():
        n = m["n_por_bin"][bin_name]
        if real_rate is not None:
            print(f"    {bin_name}: predije, resultado real subió {real_rate:.1%} de las veces (n={n})")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    asset = sys.argv[1] if len(sys.argv) > 1 else "BTC"
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 180

    metrics = run_backtest(asset, days)
    print_report(metrics)