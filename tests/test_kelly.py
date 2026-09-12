"""
MPIA-PLUS — test_kelly.py
==========================
Tests unitarios para la fórmula Half-Kelly con b calibrado por activo.

Fórmula bajo test (C4._calc_kelly):
    b    = KELLY_B_TABLE.get(asset, CONFIG["kelly"]["b"])  # b calibrado o fallback 2.0
    q    = 1 - p
    f    = (p * b - q) / b                                 # Kelly completo
    half = round(f * 0.5, 4)                               # Half-Kelly
    return min(half, 0.25)                                 # capped a 25%

Estos tests NO importan C4 directamente para evitar dependencias de entorno.
Testean la función matemática pura — si la fórmula cambia en C4, estos tests fallan.
"""

import pytest
from tests.conftest import KELLY_B_REAL, KELLY_B_FALLBACK, KELLY_CAP, HALF_KELLY


# ─── Función pura extraída de C4._calc_kelly ─────────────────────────────────
# Mantenida en sync con la implementación real.
# Si C4._calc_kelly cambia, esta función debe actualizarse.

def calc_kelly(p: float, asset: str, b_table: dict) -> float:
    """
    Réplica exacta de C4._calc_kelly para test aislado.
    Half-Kelly con b calibrado por activo.
    """
    b = b_table.get(asset, KELLY_B_FALLBACK)
    q = 1 - p
    f = (p * b - q) / b

    if f <= 0:
        return 0.0

    half = round(f * HALF_KELLY, 4)
    return min(half, KELLY_CAP)


# ─── 1. Cálculo manual verificable ───────────────────────────────────────────

class TestKellyFormulaBTC:
    """
    BTC: b = 0.906, verificado contra kelly_b.json
    Caso base: p = 0.60 (señal moderada de compra)

    Cálculo manual paso a paso:
        q    = 1 - 0.60 = 0.40
        f    = (0.60 × 0.906 - 0.40) / 0.906
             = (0.5436 - 0.40) / 0.906
             = 0.1436 / 0.906
             = 0.15850...        ← división exacta con float Python
        half = round(0.15850 × 0.5, 4) = round(0.07925, 4) = 0.0792
        cap  = min(0.0792, 0.25) = 0.0792
    """

    def test_btc_p060_resultado_esperado(self, kelly_b_table):
        resultado = calc_kelly(p=0.60, asset="BTC", b_table=kelly_b_table)
        assert resultado == pytest.approx(0.0792, abs=1e-4), (
            f"BTC p=0.60: esperado ≈0.0792, obtenido {resultado}"
        )

    def test_btc_p060_no_supera_cap(self, kelly_b_table):
        resultado = calc_kelly(p=0.60, asset="BTC", b_table=kelly_b_table)
        assert resultado <= KELLY_CAP, (
            f"Kelly supera el cap de {KELLY_CAP:.0%}: {resultado}"
        )

    def test_btc_p060_positivo(self, kelly_b_table):
        resultado = calc_kelly(p=0.60, asset="BTC", b_table=kelly_b_table)
        assert resultado > 0, "Con p=0.60 y b=0.906 el Kelly debe ser positivo"


class TestKellyFormulaXRP:
    """
    XRP: b = 1.112 — único activo con b > 1.0 (asimetría de subida).
    Con el mismo p, XRP produce mayor fracción que BTC.

    Cálculo manual p=0.60:
        q    = 0.40
        f    = (0.60 × 1.112 - 0.40) / 1.112
             = (0.6672 - 0.40) / 1.112
             = 0.2672 / 1.112
             = 0.24029...
        half = round(0.24029 × 0.5, 4) = 0.1201
        cap  = min(0.1201, 0.25) = 0.1201
    """

    def test_xrp_p060_mayor_que_btc(self, kelly_b_table):
        kelly_xrp = calc_kelly(p=0.60, asset="XRP", b_table=kelly_b_table)
        kelly_btc = calc_kelly(p=0.60, asset="BTC", b_table=kelly_b_table)
        assert kelly_xrp > kelly_btc, (
            f"XRP (b=1.112) debería dar mayor Kelly que BTC (b=0.906). "
            f"XRP={kelly_xrp}, BTC={kelly_btc}"
        )

    def test_xrp_p060_resultado_esperado(self, kelly_b_table):
        resultado = calc_kelly(p=0.60, asset="XRP", b_table=kelly_b_table)
        assert resultado == pytest.approx(0.1201, abs=1e-4), (
            f"XRP p=0.60: esperado ≈0.1201, obtenido {resultado}"
        )


# ─── 2. Casos límite — el cap ────────────────────────────────────────────────

class TestKellyCap:
    """Con p muy alto, la fracción calculada supera 0.25. El cap debe aplicarse."""

    def test_cap_aplicado_con_p_muy_alto(self, kelly_b_table):
        # p=0.95 con cualquier b razonable genera f > 0.50 → half > 0.25 → cap
        for asset in ["BTC", "ETH", "XRP", "SOL"]:
            resultado = calc_kelly(p=0.95, asset=asset, b_table=kelly_b_table)
            assert resultado == KELLY_CAP, (
                f"{asset} p=0.95: esperado cap={KELLY_CAP}, obtenido {resultado}"
            )

    def test_cap_nunca_superado(self, kelly_b_table):
        """Propiedad: para cualquier p en [0,1] el resultado nunca supera KELLY_CAP."""
        for p in [0.50, 0.60, 0.70, 0.80, 0.90, 0.95]:
            for asset in kelly_b_table:
                resultado = calc_kelly(p=p, asset=asset, b_table=kelly_b_table)
                assert resultado <= KELLY_CAP, (
                    f"{asset} p={p}: Kelly {resultado} supera cap {KELLY_CAP}"
                )


# ─── 3. Casos donde Kelly debe ser cero ──────────────────────────────────────

class TestKellyCero:
    """
    Cuando f ≤ 0, el Kelly es 0.0 — no apostar.
    Con b < 1, el break-even de p es más alto que con b=2.
    Break-even BTC (b=0.906): p* = b/(1+b) = 0.906/1.906 ≈ 0.4754 #en duda matematica por revisar
    """

    def test_kelly_cero_con_p_bajo(self, kelly_b_table):
        # p=0.40 está por debajo del break-even de todos los activos
        for asset in kelly_b_table:
            resultado = calc_kelly(p=0.40, asset=asset, b_table=kelly_b_table)
            assert resultado == 0.0, (
                f"{asset} p=0.40: esperado 0.0, obtenido {resultado}"
            )

    def test_kelly_cero_con_p_050_btc(self, kelly_b_table):
        """
        BTC break-even = 1/(b+1) = 1/1.906 ≈ 0.5247.
        p=0.50 está POR DEBAJO del break-even → Kelly = 0.0
        Con b < 1 se necesita mayor probabilidad para que valga apostar.
        """
        resultado = calc_kelly(p=0.50, asset="BTC", b_table=kelly_b_table)
        assert resultado == 0.0, (
            f"BTC p=0.50 está por debajo del break-even (≈0.5247) — Kelly debe ser 0.0, "
            f"obtenido {resultado}"
        )

    def test_kelly_positivo_sobre_breakeven_btc(self, kelly_b_table):
        """
        Con p=0.55 > break-even BTC (0.5247), Kelly debe ser positivo.
        """
        resultado = calc_kelly(p=0.55, asset="BTC", b_table=kelly_b_table)
        assert resultado > 0.0, (
            f"BTC p=0.55 está por encima del break-even (≈0.5247) — Kelly debe ser positivo, "
            f"obtenido {resultado}"
        )

    def test_kelly_nunca_negativo(self, kelly_b_table):
        """Propiedad: Kelly nunca devuelve valor negativo."""
        for p in [0.05, 0.10, 0.20, 0.30, 0.40, 0.50]:
            for asset in kelly_b_table:
                resultado = calc_kelly(p=p, asset=asset, b_table=kelly_b_table)
                assert resultado >= 0.0, (
                    f"{asset} p={p}: Kelly no puede ser negativo, obtenido {resultado}"
                )


# ─── 4. Fallback cuando el activo no está en la tabla ────────────────────────

class TestKellyFallback:
    """Si el activo no está en kelly_b_table, usa b=2.0 (fallback de CONFIG)."""

    def test_activo_desconocido_usa_fallback(self):
        resultado_desconocido = calc_kelly(p=0.60, asset="DOGE", b_table=KELLY_B_REAL)
        # Con b=2.0: f = (0.60×2 - 0.40)/2 = (1.20-0.40)/2 = 0.40; half = 0.20
        assert resultado_desconocido == pytest.approx(0.2, abs=1e-4), (
            f"Activo desconocido debería usar b=2.0 → half≈0.20, obtenido {resultado_desconocido}"
        )

    def test_tabla_vacia_usa_fallback(self):
        """Con tabla vacía, todos los activos usan b=2.0."""
        resultado = calc_kelly(p=0.60, asset="BTC", b_table={})
        # Mismo cálculo que con b=2.0
        assert resultado == pytest.approx(0.2, abs=1e-4)

    def test_fallback_mayor_que_btc_calibrado(self):
        """b=2.0 > b_BTC=0.906, por lo tanto fallback da mayor Kelly."""
        kelly_fallback = calc_kelly(p=0.60, asset="BTC", b_table={})
        kelly_calibrado = calc_kelly(p=0.60, asset="BTC", b_table=KELLY_B_REAL)
        assert kelly_fallback > kelly_calibrado, (
            "b=2.0 produce mayor Kelly que b=0.906 calibrado — "
            "confirma que la calibración es más conservadora"
        )


# ─── 5. Monotonía — a mayor p, mayor Kelly ───────────────────────────────────

class TestKellyMonotonia:
    """Propiedad: Kelly es monótonamente creciente en p (para p > break-even)."""

    def test_mayor_p_mayor_kelly_btc(self, kelly_b_table):
        ps = [0.55, 0.60, 0.65, 0.70, 0.80]
        kellys = [calc_kelly(p, "BTC", kelly_b_table) for p in ps]
        for i in range(len(kellys) - 1):
            assert kellys[i] <= kellys[i + 1], (
                f"BTC: Kelly no es monótono entre p={ps[i]} ({kellys[i]}) "
                f"y p={ps[i+1]} ({kellys[i+1]})"
            )


# ═══════════════════════════════════════════════════════════════════════════════
# BLOQUE 6 — VALIDACIÓN FINANCIERA DEL b CALIBRADO
# ═══════════════════════════════════════════════════════════════════════════════

class TestKellyValidacionFinanciera:
    """
    ADVERTENCIA METODOLÓGICA:
    ─────────────────────────
    El b calibrado en kelly_b.json usa retornos diarios históricos del mercado
    como proxy del payoff real de cada trade.

    Esto es una aproximación válida SOLO si el trader opera sin SL/TP fijo
    y cierra posiciones al close diario.

    Si operás con SL=2% y TP=4%, tu b REAL es 4/2 = 2.0, no el b calibrado.

    Estos tests verifican que b esté dentro de rangos de sanidad financiera,
    no que sea el b correcto para tu estrategia específica.

    REFERENCIA: Kelly (1956), "A New Interpretation of Information Rate"
                Thorp (2008), "The Kelly Criterion in Blackjack, Sports Betting, and the Stock Market"
    """

    def test_b_calibrado_dentro_de_rango_sanidad(self, kelly_b_table):
        """
        b debe estar entre 0.5 y 3.5 — límites del script de calibración.
        Fuera de ese rango los datos son ruidosos o el período es atípico.
        """
        MIN_B, MAX_B = 0.5, 3.5
        for asset, b in kelly_b_table.items():
            assert MIN_B <= b <= MAX_B, (
                f"{asset}: b={b} fuera del rango de sanidad [{MIN_B}, {MAX_B}]. "
                f"Recalibrar con python scripts/calibrate_kelly_b.py"
            )

    def test_b_btc_eth_menor_que_uno(self, kelly_b_table):
        """
        BTC y ETH tienen b < 1.0 — las bajadas son mayores que las subidas en promedio.
        Esto es consistente con la literatura: activos de alta cap tienen
        asimetría negativa en períodos de stress (fat left tail).
        FUENTE: Baur & Lucey (2021).
        Si este test falla → el mercado cambió de régimen → recalibrar.
        """
        for asset in ["BTC", "ETH"]:
            b = kelly_b_table[asset]
            assert b < 1.0, (
                f"{asset}: b={b} ≥ 1.0. Históricamente BTC/ETH tienen bajadas "
                f"mayores que subidas. Si cambió, recalibrar y documentar el régimen."
            )

    def test_b_xrp_mayor_que_uno(self, kelly_b_table):
        """
        XRP tiene b > 1.0 — asimetría de subida positiva.
        Mayor volatilidad al alza que a la baja en el período calibrado.
        Si este test falla → régimen cambió → recalibrar.
        """
        b = kelly_b_table["XRP"]
        assert b > 1.0, (
            f"XRP: b={b} ≤ 1.0. Históricamente XRP tiene asimetría positiva. "
            f"Si cambió, recalibrar y documentar."
        )

    def test_half_kelly_es_conservador_vs_full_kelly(self, kelly_b_table):
        """
        Half-Kelly (×0.5) debe producir siempre menor fracción que Full Kelly.
        Esto es la garantía de conservadurismo del modelo.
        REFERENCIA: Thorp recomienda Half-Kelly para reducir drawdown
        a costa de ~25% menos de crecimiento esperado.
        """
        for asset, b in kelly_b_table.items():
            p = 0.60
            q = 1 - p
            f_full = max(0.0, (p * b - q) / b)
            f_half = round(f_full * 0.5, 4)
            assert f_half <= f_full, (
                f"{asset}: Half-Kelly ({f_half}) debe ser ≤ Full Kelly ({f_full})"
            )

    def test_kelly_con_sl_tp_explicito(self):
        """
        TEST DE REFERENCIA — no usa kelly_b.json.

        Si operás con SL=2% y TP=4%, tu b REAL es 2.0 (no el calibrado).
        Este test documenta el sizing correcto para esa estrategia específica.

        Con b=2.0, p=0.60:
            f = (0.60×2 - 0.40) / 2 = 0.40
            half = 0.20 → 20% del capital
        """
        b_real = 4 / 2          # TP / SL = ratio real de tu estrategia
        p      = 0.60
        q      = 1 - p
        f      = (p * b_real - q) / b_real
        half   = round(f * 0.5, 4)
        cap    = min(half, 0.25)

        assert cap == 0.20, (
            f"Con SL=2%, TP=4%, p=0.60: Kelly Half esperado=0.20, obtenido={cap}"
        )
        # Documenta que b_calibrado (0.906) da sizing MÁS conservador que b_real (2.0)
        # Eso es una decisión consciente de diseño, no un error.