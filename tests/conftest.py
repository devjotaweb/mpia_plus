"""
MPIA-PLUS — conftest.py
========================
Fixtures compartidos para todos los tests.

Principio: cero I/O externo.
  - Sin llamadas a Binance ni Alternative.me
  - Sin lectura de data/kelly_b.json (se mockea)
  - Sin .env requerido

Todos los tests corren en cualquier máquina limpia.
"""

import pytest


# ─── Kelly b por activo (valores reales calibrados) ──────────────────────────
# Espejo de data/kelly_b.json — mantenido manualmente en sync con el archivo.
# Si cambiás los valores de calibración, actualizá también aquí.

KELLY_B_REAL = {
    "BTC": 0.906,
    "ETH": 0.891,
    "XRP": 1.112,
    "SOL": 0.962,
}

KELLY_B_FALLBACK = 2.0   # valor de fallback cuando no hay calibración
KELLY_CAP        = 0.25  # máximo 25% del capital (CONFIG["bounds"]["kelly_cap"])
HALF_KELLY       = 0.5   # fracción de Kelly a aplicar


@pytest.fixture
def kelly_b_table():
    """Tabla de b calibrados por activo — sin leer disco."""
    return KELLY_B_REAL.copy()


@pytest.fixture
def kelly_constants():
    """Constantes de Kelly usadas en C4."""
    return {
        "cap":        KELLY_CAP,
        "half_kelly": HALF_KELLY,
        "b_fallback": KELLY_B_FALLBACK,
    }


@pytest.fixture
def p_bounds():
    """Bounds de P_final definidos en CONFIG de C4."""
    return {"p_min": 0.05, "p_max": 0.95}


@pytest.fixture
def decision_thresholds():
    """Umbrales de decisión de C4."""
    return {"buy": 0.60, "sell": 0.40}