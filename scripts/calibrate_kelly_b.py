"""
MPIA-PLUS: Calibración de Kelly b por activo
==============================================
b = Risk/Reward REAL observado históricamente, no supuesto fijo.

b_asset = promedio(%subas positivas) / promedio(%bajadas absolutas)

Ejemplo: si BTC sube en promedio +2.1% los días que sube,
y baja en promedio -1.8% los días que baja → b_BTC = 2.1/1.8 = 1.17
(mucho más conservador que el 2.0 fijo actual)

Uso:
  python scripts/calibrate_kelly_b.py
  → escribe data/kelly_b.json

-RECOMENDACIÓN: RECALIBRAR TRIMESTRALMENTE POR LO MINIMO
"""

import sys
import os
import json
import requests
from pathlib import Path
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.capas.capaUno_ingesta_datos import ASSETS

OUTPUT_FILE = Path(ROOT) / "data" / "kelly_b.json"
MIN_B, MAX_B = 0.5, 3.5  # límites de sanidad — evita b extremos por datos ruidosos


def fetch_daily_changes(symbol: str, days: int = 365) -> list[float]:
    url = "https://api.binance.com/api/v3/klines"
    params = {"symbol": symbol, "interval": "1d", "limit": days}
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    raw = resp.json()

    changes = []
    for i in range(1, len(raw)):
        prev_close = float(raw[i - 1][4])
        close = float(raw[i][4])
        changes.append((close - prev_close) / prev_close * 100)
    return changes


def calibrate_b(changes: list[float]) -> dict:
    ups = [c for c in changes if c > 0]
    downs = [abs(c) for c in changes if c < 0]

    if not ups or not downs:
        return {"b": 2.0, "n_ups": len(ups), "n_downs": len(downs), "warning": "datos insuficientes, fallback a 2.0"}

    avg_up = sum(ups) / len(ups)
    avg_down = sum(downs) / len(downs)
    b_raw = avg_up / avg_down

    b_clamped = round(max(MIN_B, min(MAX_B, b_raw)), 3)

    return {
        "b": b_clamped,
        "b_raw": round(b_raw, 3),
        "avg_up_pct": round(avg_up, 3),
        "avg_down_pct": round(avg_down, 3),
        "n_ups": len(ups),
        "n_downs": len(downs),
    }


def main():
    result = {"calibrated_at": datetime.now(timezone.utc).isoformat(), "assets": {}}

    for asset, info in ASSETS.items():
        symbol = info["binance_symbol"]
        print(f"[Calibración] {asset} ({symbol})...")
        changes = fetch_daily_changes(symbol, days=365)
        calib = calibrate_b(changes)
        result["assets"][asset] = calib
        print(f"  → b={calib['b']}  (raw={calib.get('b_raw')}, "
              f"n_ups={calib['n_ups']}, n_downs={calib['n_downs']})")

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    print(f"\n✓ Guardado en {OUTPUT_FILE}")


if __name__ == "__main__":
    main()