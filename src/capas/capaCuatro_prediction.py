"""
MPIA-PLUS: Capa 4 — Predicción Ajustada (v2 - merged)
=======================================================
Recibe IncentivosReport de Capa 3 y audita la predicción base.

PREGUNTA CENTRAL:
¿Qué tan robusta es la predicción del modelo frente a presiones externas?

Separación explícita:
  Factor INTERNO  → P_base (modelo, Capa 2)
  Factor EXTERNO  → Δ_ext  (incentivos del mercado, Capa 3)
  Factor PROPIO   → Δ_reflex (peso de tu orden en el mercado)

Fórmula:
  P_final   = clamp(P_base + Δ_ext + Δ_reflex, 0.05, 0.95)
  robustez  = 1 - conflict_score
  uncertainty = conflict_score × 0.20
  kelly     = clamp(((p × b - q) / b) × 0.5, 0, kelly_cap)  # Half-Kelly, b=2

Mejoras integradas
  ✓ robustez = 1 - conflict_score (4.1) — métrica limpia y auditable
  ✓ uncertainty = conflict × 0.20 (4.1) — band dinámico por conflicto
  ✓ reflexividad = size_usd / (vol_24h × 0.01) (4.2) — matemáticamente real
  ✓ OrderIntent — trader declara intención concreta antes de calcular
  ✓ Kelly con b=2 explícito (Risk/Reward 1:2) (4.2)
  ✓ CONFIG centralizado + Enums — coherente con Capas 2 y 3
  ✓ frozen=True en PredictionResult
  ✓ Veto C3: EVITAR → fuerza HOLD

"""

import os
import sys
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from enum import Enum
import json
from pathlib import Path

log = logging.getLogger("capa4_prediccion")

# ─── Carga de b calibrado por activo (Prioridad 4) ────────────────────────────

KELLY_B_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "kelly_b.json"

def _load_kelly_b_table() -> Dict[str, float]:
    """Carga b por activo desde calibración offline. Fallback a 2.0 si falta."""
    if not KELLY_B_FILE.exists():
        log.warning("data/kelly_b.json no existe — usando b=2.0 fijo. "
                     "Correr: python scripts/calibrate_kelly_b.py")
        return {}
    try:
        with open(KELLY_B_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return {asset: v["b"] for asset, v in data.get("assets", {}).items()}
    except Exception as e:
        log.warning(f"Error leyendo kelly_b.json: {e} — usando b=2.0 fijo")
        return {}

KELLY_B_TABLE = _load_kelly_b_table()

# ─── Configuración ───────────────────────────────────────────────

CONFIG = {
    "bounds": {
        "p_min":      0.05,
        "p_max":      0.95,
        "kelly_cap":  0.25,   # máximo 25% del capital
    },
    "decision": {
        "buy_threshold":  0.60,
        "sell_threshold": 0.40,
    },
    "kelly": {
        "b":          2.0,    # Risk/Reward implícito 1:2
        "half_kelly": 0.5,    # fracción de Kelly a aplicar
    },
    "reflexividad": {
        # Tu orden te delata si representa >1% del volumen 24h
        "vol_fraction":    0.01,
        # Penalización máxima sobre P_final por reflexividad
        "max_penalty":     0.08,
    },
    "confidence_band": {
        # uncertainty = conflict_score × este factor
        "conflict_factor": 0.20,
    },
}


# ─── Enums ────────────────────────────────────────────────────────────────────

class Decision(Enum):
    BUY  = "BUY  — P_final y robustez soportan entrada larga"
    SELL = "SELL — P_final y robustez soportan entrada corta"
    HOLD = "HOLD — señal débil o conflicto externo alto"


class Side(Enum):
    BUY  = "BUY"
    SELL = "SELL"


# ─── Estructuras de datos ─────────────────────────────────────────────────────

@dataclass
class OrderIntent:
    """
    Intención concreta del trader antes de calcular P_final.
    size_usd determina el score de reflexividad:
    cuanto mayor tu orden relativa al volumen, más te delata.
    """
    side:     Side
    size_usd: float          # Tamaño en USD de la orden planificada
    leverage: float = 1.0    # Apalancamiento (1.0 = sin apalancamiento)


@dataclass(frozen=True)
class PredictionResult:
    """
    Inmutable por diseño — coherente con ActorConflict (Capa 3).
    Input directo para Capa 5 (Auditoría).
    """
    asset:             str
    timestamp:         datetime

    # Cadena trazable de probabilidades
    p_base:            float   # Factor interno — Capa 2
    ajuste_externo:    float   # Factor externo — Capa 3 (incentivos)
    ajuste_reflexivo:  float   # Factor propio — peso de tu orden
    p_final:           float   # Resultado final

    # Robustez e incertidumbre
    robustez:          float   # 1 - conflict_score
    p_low:             float
    p_high:            float

    # Sizing
    kelly_fraction:    float   # Half-Kelly
    side:              str     # BUY / SELL — de OrderIntent

    # Decisión
    decision:          Decision
    recomendacion_c3:  str     # Heredado de Capa 3

    # Reflexividad
    reflexivity_score: float   # 0-1: cuánto te delata tu orden
    order_size_usd:    float

    narrative:         str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "asset":     self.asset,
            "timestamp": self.timestamp.isoformat(),
            "cadena_probabilidades": {
                "p_base":           self.p_base,
                "ajuste_externo":   self.ajuste_externo,
                "ajuste_reflexivo": self.ajuste_reflexivo,
                "p_final":          self.p_final,
            },
            "robustez":  self.robustez,
            "confidence_band": {
                "p_low":  self.p_low,
                "p_high": self.p_high,
            },
            "sizing": {
                "kelly_fraction": self.kelly_fraction,
                "side":           self.side,
                "order_size_usd": self.order_size_usd,
            },
            "reflexividad": {
                "score":       self.reflexivity_score,
                "descripcion": (
                    "Alta — tu orden es visible en el mercado."
                    if self.reflexivity_score > 0.5 else
                    "Moderada — considera partir la orden." 
                    if self.reflexivity_score > 0.2 else
                    "Baja — orden no compromete tu posición."
                ),
            },
            "decision":        self.decision.value,
            "recomendacion_c3": self.recomendacion_c3,
            "narrative":       self.narrative,
        }

    def print_report(self):
        d = self.to_dict()
        cp = d["cadena_probabilidades"]
        cb = d["confidence_band"]
        sz = d["sizing"]
        rf = d["reflexividad"]

        print(f"\n{'='*65}")
        print(f"  MPIA-PLUS | CAPA 4 — {d['asset']} | "
              f"{self.timestamp.strftime('%Y-%m-%dT%H:%M:%S')}")
        print(f"{'='*65}")

        print(f"\n  Cadena de probabilidades:")
        print(f"    P_base  (interno, C2):   {cp['p_base']:.1%}")
        print(f"    Δ_ext   (mercado, C3):   {cp['ajuste_externo']:+.4f}")
        print(f"    Δ_reflex (tu orden):     {cp['ajuste_reflexivo']:+.4f}")
        print(f"    ── P_FINAL:              {cp['p_final']:.1%}  ←")

        print(f"\n  Robustez de la predicción: {d['robustez']:.1%}")
        print(f"  Intervalo de confianza:    "
              f"[{cb['p_low']:.1%}  ──  {cb['p_high']:.1%}]")

        print(f"\n  Sizing (Half-Kelly, b=2):")
        print(f"    Fracción sugerida: {sz['kelly_fraction']:.1%} del capital")
        print(f"    Lado:              {sz['side']}")
        print(f"    Orden planificada: ${sz['order_size_usd']:,.0f} USD")

        print(f"\n  Reflexividad de tu orden:")
        print(f"    Score:   {rf['score']:.1%}")
        print(f"    → {rf['descripcion']}")

        print(f"\n  Decisión:   {d['decision']}")
        print(f"  C3 dice:    {d['recomendacion_c3']}")

        print(f"\n  Narrativa:")
        for line in d["narrative"].split("\n"):
            print(f"  {line}")
        print(f"{'='*65}\n")


# ─── Motor ────────────────────────────────────────────────────────────────────

class PrediccionEngine:
    """
    Integra Capas 2 y 3 para producir P_final auditable.

    Factores:
      INTERNO  → P_base de Capa 2 (técnico + orderbook + macro)
      EXTERNO  → ajuste_p_base de Capa 3 (incentivos + conflicto)
      PROPIO   → reflexividad de tu propia orden vs volumen del mercado

    Interfaz con Capa 5:
      p_base, ajuste_externo, ajuste_reflexivo → trazabilidad completa
      robustez                                 → calidad de la señal
      decision + kelly_fraction                → auditoría de sizing
    """

    def analyze(
        self,
        incentivos_report: Dict[str, Any],
        intent:            OrderIntent,
        volume_24h:        float,              # volumen real de Binance
    ) -> PredictionResult:
        """
        incentivos_report → IncentivosReport.to_dict() de Capa 3
        intent            → OrderIntent con side, size_usd, leverage
        volume_24h        → quote_volume_24h de Binance (en USD)
        """
        try:
            asset          = incentivos_report["asset"]
            p_base         = incentivos_report["p_base"]
            ajuste_ext     = incentivos_report["ajuste_p_base"]
            conflict_score = incentivos_report["conflict_score"]
            rec_c3         = incentivos_report["recomendacion"]
        except KeyError as e:
            log.error(f"IncentivosReport mal formado — falta: {e}")
            raise

        # 1. Reflexividad — ¿cuánto te delata tu orden?
        reflex_score, ajuste_reflex = self._calc_reflexividad(
            intent.size_usd, volume_24h, conflict_score
        )

        # 2. P_final
        p_raw   = p_base + ajuste_ext + ajuste_reflex
        p_final = self._clamp(p_raw)

        # 3. Robustez e intervalo de confianza
        robustez    = round(1 - conflict_score, 3)
        uncertainty = conflict_score * CONFIG["confidence_band"]["conflict_factor"]
        p_low  = self._clamp(p_final - uncertainty)
        p_high = self._clamp(p_final + uncertainty)

        # 4. Kelly (Half-Kelly, b=2)
        #kelly = self._calc_kelly(p_final)
        kelly = self._calc_kelly(p_final, asset)

        # 5. Decisión — C3 tiene veto
        decision = self._calc_decision(p_final, conflict_score, rec_c3)

        narrative = self._build_narrative(
            asset, p_base, ajuste_ext, ajuste_reflex,
            p_final, robustez, decision, kelly, reflex_score
        )

        return PredictionResult(
            asset=asset,
            timestamp=datetime.now(timezone.utc),
            p_base=p_base,
            ajuste_externo=ajuste_ext,
            ajuste_reflexivo=ajuste_reflex,
            p_final=p_final,
            robustez=robustez,
            p_low=p_low,
            p_high=p_high,
            kelly_fraction=kelly,
            side=intent.side.value,
            decision=decision,
            recomendacion_c3=rec_c3,
            reflexivity_score=reflex_score,
            order_size_usd=intent.size_usd,
            narrative=narrative,
        )

    # ─── Métodos privados ─────────────────────────────────────────────────────

    def _calc_reflexividad(
        self,
        size_usd:      float,
        volume_24h:    float,
        conflict_score: float,
    ):
        """
        Reflexividad basada en el peso real de tu orden en el mercado.
        Si tu orden > 1% del volumen 24h, el mercado puede leerte.

        Penalización mayor cuando hay conflicto alto:
        los adversarios (ICD alto) están atentos.
        """
        cfg = CONFIG["reflexividad"]
        vol_ref = max(volume_24h * cfg["vol_fraction"], 1.0)

        # Score: 0 si orden pequeña, 1 si orden = 100% del vol_ref
        score = min(size_usd / vol_ref, 1.0)
        score = round(score, 4)

        # Penalización sobre P_final — amplificada por conflicto
        penalty = -(score * cfg["max_penalty"] * (1 + conflict_score))
        penalty = round(max(-cfg["max_penalty"], penalty), 4)

        return score, penalty

    #def _calc_kelly(self, p: float) -> float:
        """
        Half-Kelly con Risk/Reward b=2 explícito.
        f* = (p*b - q) / b  →  Half = f* × 0.5
        """
    #    cfg = CONFIG["kelly"]
    #    b   = cfg["b"]
    #    q   = 1 - p
    #    f   = (p * b - q) / b

    #    if f <= 0:
    #        return 0.0

    #    half = round(f * cfg["half_kelly"], 4)
    #    return min(half, CONFIG["bounds"]["kelly_cap"])
    def _calc_kelly(self, p: float, asset: str) -> float:
        """
        Half-Kelly con b calibrado por activo (Prioridad 4).
        b = ratio real subida/bajada histórico (12 meses).
        Fallback a CONFIG["kelly"]["b"]=2.0 si no hay calibración para el activo.
        """
        b = KELLY_B_TABLE.get(asset, CONFIG["kelly"]["b"])
        q = 1 - p
        f = (p * b - q) / b

        if f <= 0:
            return 0.0

        half = round(f * CONFIG["kelly"]["half_kelly"], 4)
        return min(half, CONFIG["bounds"]["kelly_cap"])

    def _calc_decision(
        self,
        p_final:       float,
        conflict_score: float,
        rec_c3:        str,
    ) -> Decision:
        """
        C3 tiene veto: EVITAR → HOLD sin importar P_final.
        Coherente con la jerarquía del pipeline.
        """
        if "EVITAR" in rec_c3:
            return Decision.HOLD

        cfg = CONFIG["decision"]
        if p_final > cfg["buy_threshold"]:
            return Decision.BUY
        if p_final < cfg["sell_threshold"]:
            return Decision.SELL
        return Decision.HOLD

    def _clamp(self, value: float) -> float:
        b = CONFIG["bounds"]
        return round(max(b["p_min"], min(b["p_max"], value)), 4)

    def _build_narrative(
        self, asset, p_base, ajuste_ext, ajuste_reflex,
        p_final, robustez, decision, kelly, reflex_score
    ) -> str:
        lines = [f"[{asset}] Auditoría de predicción:"]
        lines.append(
            f"  P_base {p_base:.1%} "
            f"→ Δ_ext {ajuste_ext:+.4f} "
            f"→ Δ_reflex {ajuste_reflex:+.4f} "
            f"= P_final {p_final:.1%}"
        )
        lines.append(f"  Robustez: {robustez:.1%} — "
            + ("señal sólida." if robustez > 0.65
               else "señal moderada, actuar con cautela."
               if robustez > 0.40 else "señal débil — alta presión externa."))
        lines.append(f"  Decisión: {decision.value}")
        if kelly > 0:
            lines.append(f"  Sizing: {kelly:.1%} del capital (Half-Kelly b=2)")
        if reflex_score > 0.40:
            lines.append(
                f"  ⚠️  Reflexividad {reflex_score:.0%} — "
                f"considerar partir la orden o usar TWAP."
            )
        return "\n".join(lines)


# ─── Entry point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)

    from src.capas.capaUno_ingesta_datos import IngestaPipeline
    from src.capas.capaDos_detection import DetectorEngine
    from src.capas.capaTres_incentivos import IncentivosEngine, TraderPrediction
    import time

    pipeline   = IngestaPipeline()
    detector   = DetectorEngine()
    incentivos = IncentivosEngine()
    prediccion = PrediccionEngine()

    # Intención del trader — ajustar según escenario a evaluar
    intent = OrderIntent(
        side=Side.BUY,
        size_usd=10_000.0,   # USD a operar
        leverage=1.0,
    )

    for asset in ["BTC", "ETH", "XRP", "SOL"]:
        summary   = pipeline.fetch_all(asset)
        detection = detector.analyze(summary)
        report_c3 = incentivos.analyze(
            detection.to_dict(),
            trader_prediction=TraderPrediction.UP,
        )
        # volume_24h viene directo de Binance — ya está en el summary
        volume_24h = summary.get("raw", {}).get("binance", {}).get(
            "quote_volume_24h", 1_000_000.0
        )
        report_c4 = prediccion.analyze(
            incentivos_report=report_c3.to_dict(),
            intent=intent,
            volume_24h=volume_24h,
        )
        report_c4.print_report()
        time.sleep(0.5)