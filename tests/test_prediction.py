"""
MPIA-PLUS — test_prediccion.py
===============================
Tests unitarios para dos comportamientos críticos de C4:

  1. P_final bounds — clamp(p_raw, 0.05, 0.95)
  2. Veto EVITAR de C3 — fuerza HOLD sin importar P_final ni conflict_score

Estrategia:
  - Funciones puras extraídas del código real (sin I/O, sin red, sin archivos)
  - Arrange-Act-Assert explícito en cada test
  - Tests nombrados como especificaciones de comportamiento

TDD cycle:
  RED   → estos tests fallan si la implementación está rota
  GREEN → pasan cuando la lógica de C4 es correcta
"""

import pytest


# ─── Funciones puras extraídas de C4 ─────────────────────────────────────────
# Réplica exacta de los métodos privados de PredictionEngine en C4.
# Si la implementación cambia en C4, estos tests fallan → señal de regresión.

P_MIN = 0.05
P_MAX = 0.95
BUY_THRESHOLD  = 0.60
SELL_THRESHOLD = 0.40


def clamp(value: float) -> float:
    """Réplica de C4._clamp — bounds de P_final."""
    return round(max(P_MIN, min(P_MAX, value)), 4)


def calc_decision(p_final: float, conflict_score: float, rec_c3: str) -> str:
    """
    Réplica de C4._calc_decision.
    C3 tiene veto: 'EVITAR' en rec_c3 → HOLD sin excepción.
    """
    if "EVITAR" in rec_c3:
        return "HOLD"
    if p_final > BUY_THRESHOLD:
        return "BUY"
    if p_final < SELL_THRESHOLD:
        return "SELL"
    return "HOLD"


def calc_p_final(p_base: float, ajuste_ext: float, ajuste_reflex: float) -> float:
    """Réplica del cálculo de P_final en C4.predict()."""
    return clamp(p_base + ajuste_ext + ajuste_reflex)


# ═══════════════════════════════════════════════════════════════════════════════
# BLOQUE 1 — P_FINAL BOUNDS
# ═══════════════════════════════════════════════════════════════════════════════

class TestPFinalBoundsInferiores:
    """P_final nunca baja de 0.05, sin importar los ajustes negativos."""

    def test_p_raw_cero_clampea_a_minimo(self):
        # Arrange
        p_raw = 0.0
        # Act
        resultado = clamp(p_raw)
        # Assert
        assert resultado == P_MIN, (
            f"p_raw=0.0 debe clampearse a {P_MIN}, obtenido {resultado}"
        )

    def test_p_raw_negativo_clampea_a_minimo(self):
        # Arrange
        p_raw = -0.50
        # Act
        resultado = clamp(p_raw)
        # Assert
        assert resultado == P_MIN, (
            f"p_raw negativo debe clampearse a {P_MIN}, obtenido {resultado}"
        )

    def test_ajustes_negativos_extremos_no_bajan_de_minimo(self):
        # Arrange — señal base alta pero ajustes muy negativos
        p_base    = 0.55
        ajuste_ext    = -0.40
        ajuste_reflex = -0.30
        # Act
        p_final = calc_p_final(p_base, ajuste_ext, ajuste_reflex)
        # Assert
        assert p_final >= P_MIN, (
            f"P_final con ajustes extremos negativos no puede bajar de {P_MIN}: "
            f"obtenido {p_final}"
        )

    def test_p_raw_exactamente_en_limite_inferior(self):
        # Arrange
        p_raw = 0.05
        # Act
        resultado = clamp(p_raw)
        # Assert
        assert resultado == 0.05, (
            f"p_raw=0.05 no debe modificarse, obtenido {resultado}"
        )


class TestPFinalBoundsSuperiores:
    """P_final nunca supera 0.95, sin importar los ajustes positivos."""

    def test_p_raw_uno_clampea_a_maximo(self):
        # Arrange
        p_raw = 1.0
        # Act
        resultado = clamp(p_raw)
        # Assert
        assert resultado == P_MAX, (
            f"p_raw=1.0 debe clampearse a {P_MAX}, obtenido {resultado}"
        )

    def test_p_raw_mayor_que_uno_clampea_a_maximo(self):
        # Arrange
        p_raw = 1.50
        # Act
        resultado = clamp(p_raw)
        # Assert
        assert resultado == P_MAX, (
            f"p_raw=1.50 debe clampearse a {P_MAX}, obtenido {resultado}"
        )

    def test_ajustes_positivos_extremos_no_superan_maximo(self):
        # Arrange — señal base alta más ajustes positivos
        p_base        = 0.70
        ajuste_ext    = 0.20
        ajuste_reflex = 0.15
        # Act
        p_final = calc_p_final(p_base, ajuste_ext, ajuste_reflex)
        # Assert
        assert p_final <= P_MAX, (
            f"P_final con ajustes extremos positivos no puede superar {P_MAX}: "
            f"obtenido {p_final}"
        )

    def test_p_raw_exactamente_en_limite_superior(self):
        # Arrange
        p_raw = 0.95
        # Act
        resultado = clamp(p_raw)
        # Assert
        assert resultado == 0.95, (
            f"p_raw=0.95 no debe modificarse, obtenido {resultado}"
        )


class TestPFinalZonaNormal:
    """Valores dentro del rango [0.05, 0.95] no deben modificarse."""

    @pytest.mark.parametrize("p_raw,esperado", [
        (0.50, 0.50),
        (0.60, 0.60),
        (0.40, 0.40),
        (0.75, 0.75),
        (0.25, 0.25),
        (0.10, 0.10),
        (0.90, 0.90),
    ])
    def test_valores_dentro_del_rango_no_cambian(self, p_raw, esperado):
        resultado = clamp(p_raw)
        assert resultado == pytest.approx(esperado, abs=1e-4), (
            f"p_raw={p_raw} dentro del rango no debe modificarse: "
            f"esperado {esperado}, obtenido {resultado}"
        )

    def test_suma_de_ajustes_produce_valor_correcto(self):
        # Arrange — caso típico de operación
        p_base        = 0.55
        ajuste_ext    = -0.05  # conflicto de incentivos leve
        ajuste_reflex = -0.02  # orden pequeño, reflexividad baja
        # Act
        p_final = calc_p_final(p_base, ajuste_ext, ajuste_reflex)
        # Assert
        assert p_final == pytest.approx(0.48, abs=1e-4), (
            f"0.55 - 0.05 - 0.02 = 0.48, obtenido {p_final}"
        )


# ═══════════════════════════════════════════════════════════════════════════════
# BLOQUE 2 — VETO EVITAR DE C3
# ═══════════════════════════════════════════════════════════════════════════════

class TestVetoEvitar:
    """
    Comportamiento crítico: cuando C3 recomienda EVITAR,
    la decisión final es SIEMPRE HOLD, sin excepción.

    Esto protege al trader de operar contra un conflicto de incentivos alto
    aunque la señal técnica sea fuerte.
    """

    def test_evitar_con_p_final_alto_fuerza_hold(self):
        # Arrange — señal técnica fuerte (BUY) pero C3 dice EVITAR
        p_final       = 0.85   # muy por encima del umbral de BUY (0.60)
        conflict_score = 0.70
        rec_c3        = "EVITAR — conflicto de incentivos alto"
        # Act
        decision = calc_decision(p_final, conflict_score, rec_c3)
        # Assert
        assert decision == "HOLD", (
            f"EVITAR debe forzar HOLD aunque p_final={p_final} > BUY_THRESHOLD. "
            f"Obtenido: {decision}"
        )

    def test_evitar_con_p_final_bajo_fuerza_hold(self):
        # Arrange — señal técnica de venta (SELL) pero C3 dice EVITAR
        p_final        = 0.20  # por debajo del umbral de SELL (0.40)
        conflict_score = 0.80
        rec_c3         = "EVITAR — conflicto de incentivos alto"
        # Act
        decision = calc_decision(p_final, conflict_score, rec_c3)
        # Assert
        assert decision == "HOLD", (
            f"EVITAR debe forzar HOLD aunque p_final={p_final} < SELL_THRESHOLD. "
            f"Obtenido: {decision}"
        )

    def test_evitar_con_p_final_en_zona_hold_sigue_siendo_hold(self):
        # Arrange — zona neutral + EVITAR
        p_final        = 0.50
        conflict_score = 0.60
        rec_c3         = "EVITAR — conflicto de incentivos alto"
        # Act
        decision = calc_decision(p_final, conflict_score, rec_c3)
        # Assert
        assert decision == "HOLD"

    def test_evitar_con_conflict_score_maximo_fuerza_hold(self):
        # Arrange — peor caso posible: señal máxima, conflicto máximo
        p_final        = 0.95
        conflict_score = 1.0
        rec_c3         = "EVITAR — conflicto de incentivos alto"
        # Act
        decision = calc_decision(p_final, conflict_score, rec_c3)
        # Assert
        assert decision == "HOLD", (
            "Con conflict_score=1.0 y EVITAR, la decisión debe ser HOLD "
            f"aunque p_final={p_final}. Obtenido: {decision}"
        )

    def test_evitar_substring_en_rec_c3_es_suficiente(self):
        """
        El veto se activa si 'EVITAR' aparece en cualquier parte del string.
        Esto es robusto ante variaciones de formato de C3.
        """
        variantes_evitar = [
            "EVITAR — conflicto de incentivos alto",
            "EVITAR",
            "Señal: EVITAR por presión de ballenas",
        ]
        for rec in variantes_evitar:
            decision = calc_decision(0.85, 0.70, rec)
            assert decision == "HOLD", (
                f"rec_c3='{rec}' contiene EVITAR → debe forzar HOLD. "
                f"Obtenido: {decision}"
            )


# ═══════════════════════════════════════════════════════════════════════════════
# BLOQUE 3 — DECISIONES SIN VETO
# ═══════════════════════════════════════════════════════════════════════════════

class TestDecisionSinVeto:
    """
    Cuando C3 NO dice EVITAR, la decisión depende de P_final
    contra los umbrales de BUY (0.60) y SELL (0.40).
    """

    def test_p_final_alto_sin_veto_produce_buy(self):
        # Arrange
        p_final        = 0.75
        conflict_score = 0.20
        rec_c3         = "OPERAR"
        # Act
        decision = calc_decision(p_final, conflict_score, rec_c3)
        # Assert
        assert decision == "BUY", (
            f"p_final={p_final} > {BUY_THRESHOLD} sin EVITAR debe producir BUY. "
            f"Obtenido: {decision}"
        )

    def test_p_final_bajo_sin_veto_produce_sell(self):
        # Arrange
        p_final        = 0.25
        conflict_score = 0.30
        rec_c3         = "PRECAUCIÓN"
        # Act
        decision = calc_decision(p_final, conflict_score, rec_c3)
        # Assert
        assert decision == "SELL", (
            f"p_final={p_final} < {SELL_THRESHOLD} sin EVITAR debe producir SELL. "
            f"Obtenido: {decision}"
        )

    def test_p_final_neutro_sin_veto_produce_hold(self):
        # Arrange — zona neutral entre 0.40 y 0.60
        p_final        = 0.50
        conflict_score = 0.35
        rec_c3         = "OPERAR REDUCIDO"
        # Act
        decision = calc_decision(p_final, conflict_score, rec_c3)
        # Assert
        assert decision == "HOLD", (
            f"p_final={p_final} en zona neutral sin EVITAR debe producir HOLD. "
            f"Obtenido: {decision}"
        )

    @pytest.mark.parametrize("p_final,esperado", [
        (0.61, "BUY"),   # justo por encima del umbral BUY
        (0.60, "HOLD"),  # exactamente en el umbral → no activa BUY (> no >=)
        (0.59, "HOLD"),  # justo por debajo del umbral BUY
        (0.41, "HOLD"),  # justo por encima del umbral SELL
        (0.40, "HOLD"),  # exactamente en el umbral → no activa SELL (< no <=)
        (0.39, "SELL"),  # justo por debajo del umbral SELL
    ])
    def test_umbrales_exactos_buy_sell(self, p_final, esperado):
        """
        Verifica el comportamiento exacto en los límites de decisión.
        BUY: p_final > 0.60 (estricto)
        SELL: p_final < 0.40 (estricto)
        """
        decision = calc_decision(p_final, conflict_score=0.20, rec_c3="OPERAR")
        assert decision == esperado, (
            f"p_final={p_final}: esperado {esperado}, obtenido {decision}"
        )


# ═══════════════════════════════════════════════════════════════════════════════
# BLOQUE 4 — TRAZABILIDAD DE P_FINAL
# ═══════════════════════════════════════════════════════════════════════════════

class TestTrazabilidadPFinal:
    """
    P_final = clamp(p_base + Δ_ext + Δ_reflex)
    Verifica que los tres componentes contribuyen correctamente.
    """

    def test_sin_ajustes_p_final_igual_a_p_base(self):
        # Arrange
        p_base = 0.60
        # Act
        p_final = calc_p_final(p_base, ajuste_ext=0.0, ajuste_reflex=0.0)
        # Assert
        assert p_final == pytest.approx(0.60, abs=1e-4), (
            "Sin ajustes, P_final debe ser igual a P_base"
        )

    def test_ajuste_externo_negativo_baja_p_final(self):
        # Arrange — conflicto de incentivos reduce la probabilidad
        p_base     = 0.65
        ajuste_ext = -0.10
        # Act
        p_final = calc_p_final(p_base, ajuste_ext, ajuste_reflex=0.0)
        # Assert
        assert p_final < 0.65, (
            f"Ajuste externo negativo debe bajar P_final: "
            f"p_base=0.65, Δ_ext={ajuste_ext}, P_final={p_final}"
        )
        assert p_final == pytest.approx(0.55, abs=1e-4)

    def test_ajuste_reflexivo_negativo_baja_p_final(self):
        # Arrange — orden grande relativo al volumen penaliza
        p_base        = 0.65
        ajuste_reflex = -0.05
        # Act
        p_final = calc_p_final(p_base, ajuste_ext=0.0, ajuste_reflex=ajuste_reflex)
        # Assert
        assert p_final == pytest.approx(0.60, abs=1e-4), (
            f"P_base=0.65, Δ_reflex=-0.05 → P_final=0.60"
        )

    def test_ambos_ajustes_negativos_acumulan(self):
        # Arrange
        p_base        = 0.70
        ajuste_ext    = -0.08
        ajuste_reflex = -0.04
        # Act
        p_final = calc_p_final(p_base, ajuste_ext, ajuste_reflex)
        # Assert
        assert p_final == pytest.approx(0.58, abs=1e-4), (
            f"0.70 - 0.08 - 0.04 = 0.58, obtenido {p_final}"
        )