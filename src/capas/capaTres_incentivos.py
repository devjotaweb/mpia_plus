"""
MPIA-PLUS: Capa 3 — Medición de Incentivos (v3 - merged)
==========================================================
Fusión de ambas versiones: arquitectura limpia + bugs corregidos.

PREGUNTA CENTRAL: ¿QUIÉN GANA SI YO FALLO?

Mejoras aplicadas:
  ✓ CONFIG centralizado (umbrales y pesos en un solo lugar)
  ✓ Recommendation(Enum) — sin strings sueltos
  ✓ ActorConflict frozen=True — inmutabilidad en el flujo
  ✓ datetime timezone-aware
  ✓ gana_si_fallo corregido — relativo a trader_prediction
  ✓ gana_si_acierto corregido — ya no hardcodeado a False
  ✓ trader_prediction como parámetro — prepara interfaz para Capa 4
  ✓ _process_actors() encapsulado limpiamente
  ✓ print_report() conservado para CLI

Fórmula:
  ICD_signed = I × C × D × direction_sign
  direction_sign: +1=UP, -1=DOWN, 0=NEUTRAL

RLM Memory Tags: [INCENTIVO] [ICD] [GANADOR] [CONFLICTO] [SESGO]

Uso:
  python src/capas/capa3_incentivos.py
"""

import os
import sys
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Dict, List, Any
from enum import Enum

log = logging.getLogger("capa3_incentivos")

# ─── Configuración centralizada ───────────────────────────────────────────────
# Cambiar umbrales aquí — se propagan a todo el motor automáticamente.

CONFIG = {
    "thresholds": {
        "evitar":       0.55,   # conflict_score > 55% → EVITAR
        "cautela":      0.30,   # conflict_score > 30% → CAUTELA
        "bias_neutral": 0.15,   # |net_pressure| < 15% → NEUTRAL
        "net_operar":   0.10,   # |net_pressure| < 10% → tamaño reducido
    },
    "weights": {
        "net_pressure_impact":    0.15,  # impacto de presión neta en ajuste P_base
        "high_conflict_penalty":  0.05,  # penalización extra si conflict > evitar
        "med_conflict_penalty":   0.02,  # penalización extra si conflict > cautela
        "max_ajuste":             0.20,  # cap máximo de ajuste sobre P_base
    }
}


# ─── Enums ────────────────────────────────────────────────────────────────────

class Recommendation(Enum):
    EVITAR          = "EVITAR — conflicto de incentivos alto"
    CAUTELA         = "CAUTELA — revisar Capa 4 antes de decidir"
    OPERAR_REDUCIDO = "OPERAR CON TAMAÑO REDUCIDO — señales neutrales"
    OPERAR          = "OPERAR — incentivos relativamente alineados"


class TraderPrediction(Enum):
    """
    Predicción del trader — parámetro de entrada para Capa 3.
    Capa 4 lo usará para calcular P_final con contexto de posición.
    """
    UP   = "UP"
    DOWN = "DOWN"


# ─── Estructuras de datos ─────────────────────────────────────────────────────

@dataclass(frozen=True)
class ActorConflict:
    """
    Inmutable por diseño (frozen=True).
    Una vez calculado el conflicto, no debe modificarse en el pipeline.
    """
    actor_type:       str
    icd:              float
    icd_signed:       float    # ICD × direction_sign
    direction:        str      # UP / DOWN / NEUTRAL
    gana_si_fallo:    bool     # True si actor opera CONTRA trader_prediction
    gana_si_acierto:  bool     # True si actor opera A FAVOR de trader_prediction
    impacto_estimado: float    # % movimiento estimado
    descripcion:      str


@dataclass
class IncentivosReport:
    asset:            str
    timestamp:        datetime
    p_base:           float
    trader_prediction: str          # UP o DOWN — contexto de la posición
    prediction_source : str
    prediction_bias:  str           # Hacia dónde empujan los actores
    conflict_score:   float         # ICD acumulado de actores adversos
    alignment_score:  float         # ICD acumulado de actores aliados
    net_pressure:     float         # conflict - alignment con signo
    conflict_map:     List[ActorConflict]
    quien_gana_up:    List[str]     # Actores que ganan si precio sube
    quien_gana_down:  List[str]     # Actores que ganan si precio baja
    actor_dominante:  str
    recomendacion:    Recommendation
    ajuste_p_base:    float         # Delta para Capa 4 → P_final = P_base + ajuste
    narrative:        str

    def to_dict(self) -> Dict[str, Any]:
        """Serialización limpia — compatible con Capa 4 y logging JSON."""
        data = self.__dict__.copy()
        data["recomendacion"]    = self.recomendacion.value
        data["timestamp"]        = self.timestamp.isoformat()
        data["conflict_map"]     = [c.__dict__ for c in self.conflict_map]
        return data

    def print_report(self):
        """Output CLI — mismo formato que Capas 1 y 2."""
        d = self.to_dict()
        print(f"\n{'='*65}")
        print(f"  MPIA-PLUS | CAPA 3 — {d['asset']} | {self.timestamp.strftime('%Y-%m-%dT%H:%M:%S')}")
        print(f"{'='*65}")
        print(f"  P_base heredado:    {d['p_base']:.1%}")
        print(f"  Tu predicción:      {d['trader_prediction']}")
        print(f"  Bias de mercado:    {d['prediction_bias']}")
        print(f"  Ajuste a P_base:    {d['ajuste_p_base']:+.4f}  "
              f"→ P_base ajustada: {d['p_base'] + d['ajuste_p_base']:.1%}")
        print(f"  Recomendación:      {d['recomendacion']}")

        print(f"\n  Presión de incentivos:")
        net_label = "bearish" if d["net_pressure"] < 0 else \
                    "bullish" if d["net_pressure"] > 0 else "neutral"
        print(f"    Conflict score:   {d['conflict_score']:.1%}  ← actores CONTRA ti")
        print(f"    Alignment score:  {d['alignment_score']:.1%}  ← actores A FAVOR")
        print(f"    Presión neta:     {d['net_pressure']:+.3f}  ({net_label})")

        print(f"\n  ¿Quién gana si predigo UP?")
        items = d["quien_gana_up"] or ["— ninguno con datos actuales"]
        for item in items:
            print(f"    • {item}")

        print(f"\n  ¿Quién gana si predigo DOWN?")
        items = d["quien_gana_down"] or ["— ninguno con datos actuales"]
        for item in items:
            print(f"    • {item}")

        print(f"\n  Mapa de conflictos:")
        for c in d["conflict_map"]:
            signo   = "⚔️ " if c["gana_si_fallo"] else "✓  "
            acierto = "→ aliado" if c["gana_si_acierto"] else ""
            print(f"    {signo}{c['actor_type']:12} "
                  f"ICD={c['icd']:.3f}  "
                  f"signed={c['icd_signed']:+.3f}  "
                  f"dir={c['direction']}  {acierto}")
            print(f"         {c['descripcion']}")

        print(f"\n  Narrativa:")
        for line in d["narrative"].split("\n"):
            print(f"  {line}")
        print(f"{'='*65}\n")


# ─── Motor de Incentivos ──────────────────────────────────────────────────────

class IncentivosEngine:
    """
    Aplica Teoría de Juegos para mapear quién gana/pierde
    según la predicción del trader.

    Interfaz con Capa 4:
      - ajuste_p_base: delta numérico directo
      - recomendacion: enum con semántica clara
      - conflict_map: lista inmutable de conflictos por actor
      - trader_prediction: contexto de posición para P_final
    """

    DIR_SIGN = {"UP": +1, "DOWN": -1, "NEUTRAL": 0}

    def analyze(
        self,
        detection_report: Dict[str, Any],
        trader_prediction: Optional[TraderPrediction] = None
    ) -> IncentivosReport:
        """
        Entrada: DetectionReport.to_dict() de Capa 2.
        trader_prediction:
          - None (default) → el sistema deriva la dirección de p_base (auto)
          - TraderPrediction.UP/DOWN → override manual del trader
        Salida: IncentivosReport — input directo para Capa 4.
        """
        try:
            asset   = detection_report["asset"]
            p_base  = detection_report["p_base"]
            actors  = detection_report.get("actors", [])
        except KeyError as e:
            log.error(f"DetectionReport mal formado — falta campo: {e}")
            raise

        # ── Dirección auto-generada por el sistema (no impuesta) ──────
        auto_generated = trader_prediction is None
        if auto_generated:
            trader_prediction = (
                TraderPrediction.UP if p_base >= 0.5
                else TraderPrediction.DOWN
            )

        # Procesar actores
        processed = self._process_actors(actors, trader_prediction)

        net_pressure    = round(processed["icd_signed_total"], 4)
        conflict_score  = round(min(processed["conflict_score"], 1.0), 3)
        alignment_score = round(min(processed["alignment_score"], 1.0), 3)

        bias   = self._get_bias(net_pressure)
        ajuste = self._calc_ajuste(net_pressure, conflict_score)
        rec    = self._calc_recomendacion(conflict_score, net_pressure)
        dom    = self._get_dominant_actor(actors)

        narrative = self._build_narrative(
            asset, processed["map"], conflict_score,
            net_pressure, bias, rec.value, trader_prediction.value
        )

        return IncentivosReport(
            asset=asset,
            timestamp=datetime.now(timezone.utc),
            p_base=p_base,
            trader_prediction=trader_prediction.value,
            prediction_source="AUTO" if auto_generated else "OVERRIDE",
            prediction_bias=bias,
            conflict_score=conflict_score,
            alignment_score=alignment_score,
            net_pressure=net_pressure,
            conflict_map=processed["map"],
            quien_gana_up=processed["gana_up"],
            quien_gana_down=processed["gana_down"],
            actor_dominante=dom,
            recomendacion=rec,
            ajuste_p_base=ajuste,
            narrative=narrative,
        )

    # ─── Métodos privados ─────────────────────────────────────────────────────

    def _process_actors(
        self,
        actors: List[Dict],
        trader_prediction: TraderPrediction
    ) -> Dict:
        """
        Procesa cada actor y calcula su posición relativa
        a la predicción del trader.

        BUG FIX: gana_si_fallo y gana_si_acierto son ahora
        relativos a trader_prediction, no absolutos.
        """
        res = {
            "map": [], "icd_signed_total": 0.0,
            "conflict_score": 0.0, "alignment_score": 0.0,
            "gana_up": [], "gana_down": []
        }

        tp = trader_prediction.value  # "UP" o "DOWN"

        for a in actors:
            direction = a["direction"]
            icd       = a["icd"]["ICD"]
            impact    = a["impact"]

            icd_signed = round(icd * self.DIR_SIGN.get(direction, 0), 4)
            res["icd_signed_total"] += icd_signed

            # ── BUG FIX: lógica relativa al trader ───────────────────────
            # gana_si_fallo: actor opera en dirección OPUESTA al trader
            # Ej: trader predice UP + actor va DOWN → actor gana si trader falla
            gana_si_fallo   = (direction != "NEUTRAL") and (direction != tp)
            # gana_si_acierto: actor opera en la MISMA dirección que el trader
            gana_si_acierto = (direction != "NEUTRAL") and (direction == tp)
            # ─────────────────────────────────────────────────────────────

            # Acumular scores
            if direction == "DOWN":
                res["conflict_score"]   += icd
                res["gana_up"].append(
                    f"{a['type']} (ICD={icd:.3f}) — "
                    f"gana {impact}% si precio baja"
                )
            elif direction == "UP":
                res["alignment_score"]  += icd
                res["gana_down"].append(
                    f"{a['type']} (ICD={icd:.3f}) — "
                    f"gana {impact}% si precio sube"
                )

            res["map"].append(ActorConflict(
                actor_type=a["type"],
                icd=icd,
                icd_signed=icd_signed,
                direction=direction,
                gana_si_fallo=gana_si_fallo,
                gana_si_acierto=gana_si_acierto,
                impacto_estimado=impact,
                descripcion=self._describe_conflict(
                    a["type"], direction, icd, impact, tp
                ),
            ))

        return res

    def _get_bias(self, net_pressure: float) -> str:
        t = CONFIG["thresholds"]["bias_neutral"]
        if net_pressure >  t: return "UP"
        if net_pressure < -t: return "DOWN"
        return "NEUTRAL"

    def _calc_ajuste(self, net_pressure: float, conflict_score: float) -> float:
        """
        Ajuste a P_base para Capa 4.
        Presión neta negativa → reduce P_base (actores empujan DOWN).
        Conflicto alto → penalización extra por incertidumbre.
        """
        w = CONFIG["weights"]
        t = CONFIG["thresholds"]

        ajuste = net_pressure * w["net_pressure_impact"]

        if conflict_score > t["evitar"]:
            ajuste -= w["high_conflict_penalty"]
        elif conflict_score > t["cautela"]:
            ajuste -= w["med_conflict_penalty"]

        cap = w["max_ajuste"]
        return round(max(-cap, min(cap, ajuste)), 4)

    def _calc_recomendacion(
        self, conflict_score: float, net_pressure: float
    ) -> Recommendation:
        t = CONFIG["thresholds"]
        if conflict_score > t["evitar"]:
            return Recommendation.EVITAR
        if conflict_score > t["cautela"]:
            return Recommendation.CAUTELA
        if abs(net_pressure) < t["net_operar"]:
            return Recommendation.OPERAR_REDUCIDO
        return Recommendation.OPERAR

    def _get_dominant_actor(self, actors: List[Dict]) -> str:
        if not actors:
            return "RETAIL"
        return max(actors, key=lambda a: a["icd"]["ICD"])["type"]

    def _describe_conflict(
        self,
        actor_type: str,
        direction:  str,
        icd:        float,
        impact:     float,
        trader_pred: str
    ) -> str:
        """
        Muchos ADVERSARIOS con ICD alto → reducís tamaño o no entrás
        Pocos ADVERSARIOS + ALIADOS fuertes → entrás con convicción
        Todo NEUTRAL → mercado sin dirección, spread arbitrage dominante
        """
        es_adversario = direction != "NEUTRAL" and direction != trader_pred
        prefijo = "⚔️  ADVERSARIO" if es_adversario else "✓  ALIADO"

        templates = {
            ("WHALE",     "DOWN"): f"{prefijo} — Ballena distribuyendo. Gana {impact}% si baja. Riesgo venta masiva.",
            ("WHALE",     "UP"):   f"{prefijo} — Ballena acumulando. Fuerza alcista institucional.",
            ("INSIDER",   "DOWN"): f"{prefijo} — Posible fuga de info negativa (ICD={icd:.3f}). Alta peligrosidad.",
            ("INSIDER",   "UP"):   f"{prefijo} — Insider acumulando. Posible noticia positiva próxima.",
            ("BOT",       "NEUTRAL"): f"⚪ NEUTRAL — Market-maker bot. Sin posición direccional.",
            ("MACRO",     "DOWN"): f"{prefijo} — Entorno macro hostil (Extreme Fear). C=0.95 — el actor más poderoso.",
            ("MACRO",     "UP"):   f"{prefijo} — Macro bullish. Viento sistémico a favor.",
            ("INFLUENCER","DOWN"): f"{prefijo} — Influencer bearish activo. Puede amplificar caída narrativa.",
            ("INFLUENCER","UP"):   f"{prefijo} — Influencer bullish. Riesgo de burbuja si coincide contigo.",
        }
        key = (actor_type, direction)
        return templates.get(
            key,
            f"{prefijo} — {actor_type} en {direction} "
            f"(ICD={icd:.3f}, impacto estimado ±{impact}%)"
        )

    def _build_narrative(
        self, asset, conflict_map, conflict_score,
        net_pressure, bias, rec, trader_pred
    ) -> str:
        lines = [f"--- Reporte de Incentivos: {asset} | Tu predicción: {trader_pred} ---"]

        adversarios = [c for c in conflict_map if c.gana_si_fallo]
        aliados     = [c for c in conflict_map if c.gana_si_acierto]

        if adversarios:
            lines.append(f"  ⚠️  {len(adversarios)} actor(es) ganan si fallás:")
            for adv in adversarios[:3]:
                lines.append(f"      • {adv.actor_type}: {adv.descripcion}")

        if aliados:
            lines.append(f"  ✓  {len(aliados)} actor(es) alineados con tu predicción:")
            for al in aliados[:2]:
                lines.append(f"      • {al.actor_type} (ICD={al.icd:.3f})")

        lines.append(f"  🔍 Conflict score:  {conflict_score:.1%}")
        lines.append(f"  ⚖️  Presión neta:    {net_pressure:+.3f}  (bias: {bias})")
        lines.append(f"  💡 Conclusión C3:   {rec}")

        return "\n".join(lines)


# ─── Entry point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)

    from src.capas.capaUno_ingesta_datos import IngestaPipeline
    from src.capas.capaDos_detection import DetectorEngine
    import time

    pipeline   = IngestaPipeline()
    detector   = DetectorEngine()
    incentivos = IncentivosEngine()

    for asset in ["BTC", "ETH", "XRP", "SOL"]:
        summary   = pipeline.fetch_all(asset)
        detection = detector.analyze(summary)
        
        # Modo auto (recomendado): el sistema deriva dirección de p_base
        report_c3 = incentivos.analyze(detection.to_dict())
        # Para probar override manual, descomentar:
        # report_c3 = incentivos.analyze(detection.to_dict(), trader_prediction=TraderPrediction.DOWN)

        report_c3.print_report()
        time.sleep(0.5)
