"""
MPIA-PLUS: Capa 5 — Auditoría de Decisiones
=============================================

PREGUNTAS CENTRALES:
  1. ¿Cuál fue P_base?
  2. ¿Qué actores la bajaron/subieron?
  3. ¿Quién ganó con mi error?
  4. ¿Mi predicción cambió el mercado? (reflexividad)
  5. ¿Debería haber operado? ¿Por qué sí/no?

Estructura de datos:
  TradeRecord   — registro completo de un trade (sandbox: entry/sl/tp manuales)
  AuditLog      — cruce p_final vs resultado real + Brier Score
  PredictionHistory — persistencia JSON, sin base de datos

Métricas implementadas:
  Brier Score   — calidad de predicciones probabilísticas (v2)
  ConflictAnalysis — accuracy por nivel de conflicto (v1, clave MPIA)
  BiasDetector  — ¿el modelo es sistemáticamente optimista o pesimista?

Limitaciones v1 (pendiente):
  ⏳ reconcile_trade()  — cruce con exchange real (requiere API key)
  ⏳ Sharpe Ratio       — necesita historial suficiente (>30 trades)
  ⏳ Calibration Curve  — requiere matplotlib (agregar en notebooks/)

"""

import os
import sys
import json
import uuid
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Optional, Dict, List, Any
from enum import Enum
from pathlib import Path

log = logging.getLogger("capa5_auditoria")

# ─── Paths — coherente con Capa 1 ────────────────────────────────────────────

ROOT_DIR    = Path(__file__).resolve().parent.parent.parent
TRADES_DIR  = ROOT_DIR / "data" / "trades"
SESSION_FILE = ROOT_DIR / "data" / "session_state.json"
TRADES_DIR.mkdir(parents=True, exist_ok=True)


# ─── Enums ────────────────────────────────────────────────────────────────────

class TradeOutcome(Enum):
    WIN  = "WIN"
    LOSS = "LOSS"
    OPEN = "OPEN"   # trade aún no cerrado


class AuditVerdict(Enum):
    DEBIA_OPERAR     = "SÍ DEBÍA OPERAR — señales alineadas con resultado"
    NO_DEBIA_OPERAR  = "NO DEBÍA OPERAR — conflicto o robustez insuficiente"
    AMBIGUO          = "AMBIGUO — señales mixtas, decisión defensible"


# ─── Estructuras de datos ─────────────────────────────────────────────────────

@dataclass
class TradeRecord:
    """
    Registro completo de un trade.
    Campos del sistema: vienen de Capas 2-4 automáticamente.
    Campos del trader: entry, stop_loss, take_profit (sandbox manual).
    """
    # Identidad
    trade_id:         str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    asset:            str = ""
    timestamp:        str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    # Del sistema (Capas 2-4)
    p_base:           float = 0.0
    p_final:          float = 0.0
    ajuste_externo:   float = 0.0
    robustez:         float = 0.0
    conflict_score:   float = 0.0
    decision:         str   = ""
    kelly_sugerido:   float = 0.0
    recomendacion_c3: str   = ""
    actor_dominante:  str   = ""
    actores_detectados: List[str] = field(default_factory=list)
    reflexivity_score: float = 0.0

    # Del trader — sandbox: ingresar manualmente
    side:             str   = ""       # BUY / SELL
    entry_price:      float = 0.0
    stop_loss:        float = 0.0      # precio de corte de pérdida
    take_profit:      float = 0.0      # precio objetivo
    risk_reward:      float = 0.0      # calculado: (tp-entry)/(entry-sl)

    # Post-trade — se completa al cerrar
    outcome:          str   = TradeOutcome.OPEN.value
    exit_price:       float = 0.0
    pnl_pct:          float = 0.0      # % ganado o perdido
    resultado_real:   float = -1.0     # 1.0=subió / 0.0=bajó (para Brier)
    notas:            str   = ""

    def calcular_risk_reward(self) -> float:
        """R/R real basado en entry, sl, tp ingresados."""
        if self.side == "BUY":
            riesgo   = self.entry_price - self.stop_loss
            ganancia = self.take_profit - self.entry_price
        else:
            riesgo   = self.stop_loss - self.entry_price
            ganancia = self.entry_price - self.take_profit

        if riesgo <= 0:
            return 0.0
        return round(ganancia / riesgo, 2)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict) -> "TradeRecord":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass(frozen=True)
class AuditLog:
    """
    Cruce entre predicción y resultado real.
    Inmutable — coherente con ActorConflict y PredictionResult.
    """
    prediction_id:   str
    asset:           str
    p_final:         float
    resultado_real:  float    # 1.0 subió / 0.0 bajó
    error_abs:       float    # |p_final - resultado_real|
    brier_score:     float    # (p_final - resultado_real)²
    bias_detected:   float    # p_final - resultado_real (+ = optimista, - = pesimista)
    conflict_score:  float
    robustez:        float
    verdict:         str      # AuditVerdict.value


# ─── Persistencia JSON ────────────────────────────────────────────────────────

class PredictionHistory:
    """
    Historial de trades persistido en JSON — sin base de datos.
    Un archivo por trade en data/trades/.
    session_state.json mantiene el índice de trades abiertos.
    """

    def __init__(self):
        self.records: List[TradeRecord] = []
        self._load_all()

    def _load_all(self):
        """Carga todos los trades guardados al iniciar."""
        for f in sorted(TRADES_DIR.glob("*.json")):
            try:
                with open(f, encoding="utf-8") as fp:
                    self.records.append(TradeRecord.from_dict(json.load(fp)))
            except Exception as e:
                log.warning(f"No se pudo cargar {f.name}: {e}")
        log.info(f"[Historia] {len(self.records)} trades cargados.")

    def add(self, record: TradeRecord) -> str:
        """Guarda un trade nuevo en disco y en memoria."""
        self.records.append(record)
        path = TRADES_DIR / f"{record.asset}_{record.trade_id}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(record.to_dict(), f, indent=2, ensure_ascii=False)
        log.info(f"[Historia] Trade guardado: {path.name}")
        return str(path)

    def update(self, trade_id: str, **kwargs) -> bool:
        """Actualiza campos de un trade existente (ej: cerrar con exit_price)."""
        for i, r in enumerate(self.records):
            if r.trade_id == trade_id:
                updated = {**r.to_dict(), **kwargs}
                self.records[i] = TradeRecord.from_dict(updated)
                # Re-guardar en disco
                path = TRADES_DIR / f"{r.asset}_{trade_id}.json"
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(updated, f, indent=2, ensure_ascii=False)
                return True
        return False

    @property
    def closed(self) -> List[TradeRecord]:
        return [r for r in self.records if r.outcome != TradeOutcome.OPEN.value]

    @property
    def open_trades(self) -> List[TradeRecord]:
        return [r for r in self.records if r.outcome == TradeOutcome.OPEN.value]


# ─── Analizadores ─────────────────────────────────────────────────────────────

class BrierAnalyzer:
    """
    Brier Score: BS = (1/n) × Σ(p_final - resultado_real)²
    Rango: 0 (perfecto) → 1 (pésimo). < 0.20 es considerado bueno.
    Solo aplica sobre trades cerrados con resultado_real definido.
    """

    def compute(self, records: List[TradeRecord]) -> Dict[str, Any]:
        valid = [r for r in records if r.resultado_real in (0.0, 1.0)]
        if not valid:
            return {"brier_score": None, "n": 0, "interpretacion": "sin datos"}

        bs = sum((r.p_final - r.resultado_real) ** 2 for r in valid) / len(valid)
        bs = round(bs, 4)

        if bs < 0.10:
            interp = "Excelente — modelo muy bien calibrado"
        elif bs < 0.20:
            interp = "Bueno — calibración aceptable"
        elif bs < 0.30:
            interp = "Moderado — revisar ajustes de P_base"
        else:
            interp = "Malo — modelo descalibrado, revisar Capas 2-3"

        return {"brier_score": bs, "n": len(valid), "interpretacion": interp}

    def build_logs(self, records: List[TradeRecord]) -> List[AuditLog]:
        logs = []
        for r in records:
            if r.resultado_real not in (0.0, 1.0):
                continue
            error  = abs(r.p_final - r.resultado_real)
            brier  = (r.p_final - r.resultado_real) ** 2
            bias   = round(r.p_final - r.resultado_real, 4)
            verdict = self._verdict(r)
            logs.append(AuditLog(
                prediction_id=r.trade_id,
                asset=r.asset,
                p_final=r.p_final,
                resultado_real=r.resultado_real,
                error_abs=round(error, 4),
                brier_score=round(brier, 4),
                bias_detected=bias,
                conflict_score=r.conflict_score,
                robustez=r.robustez,
                verdict=verdict,
            ))
        return logs

    def _verdict(self, r: TradeRecord) -> str:
        acerto = (r.resultado_real == 1.0 and r.p_final > 0.55) or \
                 (r.resultado_real == 0.0 and r.p_final < 0.45)
        alta_robustez = r.robustez > 0.50
        bajo_conflicto = r.conflict_score < 0.40

        if acerto and alta_robustez and bajo_conflicto:
            return AuditVerdict.DEBIA_OPERAR.value
        elif not acerto and (not alta_robustez or not bajo_conflicto):
            return AuditVerdict.NO_DEBIA_OPERAR.value
        else:
            return AuditVerdict.AMBIGUO.value


class ConflictAnalysis:
    """
    Compara accuracy según nivel de conflicto.
    Pregunta clave MPIA: ¿el sistema es mejor cuando hay menos actores adversos?
    Si accuracy_bajo_conflicto >> accuracy_alto_conflicto → el modelo funciona.
    """

    BAJO_THRESHOLD  = 0.30
    ALTO_THRESHOLD  = 0.60

    def analyze(self, records: List[TradeRecord]) -> Dict[str, Any]:
        bajo  = [r for r in records if r.conflict_score < self.BAJO_THRESHOLD]
        medio = [r for r in records
                 if self.BAJO_THRESHOLD <= r.conflict_score <= self.ALTO_THRESHOLD]
        alto  = [r for r in records if r.conflict_score > self.ALTO_THRESHOLD]

        def accuracy(data):
            valid = [r for r in data if r.resultado_real in (0.0, 1.0)]
            if not valid:
                return None
            return round(sum(r.resultado_real for r in valid) / len(valid), 3)

        acc_bajo  = accuracy(bajo)
        acc_medio = accuracy(medio)
        acc_alto  = accuracy(alto)

        # ¿El conflicto degrada el modelo?
        if acc_bajo and acc_alto:
            degradacion = round(acc_bajo - acc_alto, 3)
            interpretacion = (
                f"Conflicto degrada accuracy en {degradacion:.1%} — "
                + ("los incentivos importan." if degradacion > 0.10
                   else "impacto moderado." if degradacion > 0
                   else "modelo robusto al conflicto.")
            )
        else:
            interpretacion = "Insuficientes datos en alguna categoría."

        return {
            "bajo_conflicto":  {"n": len(bajo),  "accuracy": acc_bajo},
            "medio_conflicto": {"n": len(medio), "accuracy": acc_medio},
            "alto_conflicto":  {"n": len(alto),  "accuracy": acc_alto},
            "interpretacion":  interpretacion,
        }


class BiasDetector:
    """
    ¿El modelo es sistemáticamente optimista (p_final > real) 
    o pesimista (p_final < real)?
    """

    def analyze(self, logs: List[AuditLog]) -> Dict[str, Any]:
        if not logs:
            return {"bias_promedio": None, "tipo": "sin datos"}

        avg_bias = sum(l.bias_detected for l in logs) / len(logs)
        avg_bias = round(avg_bias, 4)

        if avg_bias > 0.10:
            tipo = "OPTIMISTA — el modelo sobreestima probabilidades alcistas"
        elif avg_bias < -0.10:
            tipo = "PESIMISTA — el modelo subestima, pierde oportunidades"
        else:
            tipo = "CALIBRADO — sin sesgo sistemático detectado"

        return {"bias_promedio": avg_bias, "tipo": tipo, "n": len(logs)}


# ─── Las 5 Preguntas MPIA ────────────────────────────────────────────────────

class MpiaQuestioner:
    """
    Responde las 5 preguntas esenciales del sistema MPIA para un trade.
    Es el core conceptual de toda la arquitectura.
    """

    def responder(self, record: TradeRecord) -> Dict[str, str]:
        r = record
        rr = r.calcular_risk_reward()

        # P1: ¿Cuál fue P_base?
        p1 = (
            f"P_base fue {r.p_base:.1%} (técnico/orderbook/macro). "
            f"Ajuste C3: {r.ajuste_externo:+.4f} → P_final: {r.p_final:.1%}."
        )

        # P2: ¿Qué actores la bajaron/subieron?
        actores_txt = ", ".join(r.actores_detectados) if r.actores_detectados \
                      else "ninguno significativo"
        p2 = (
            f"Actor dominante: {r.actor_dominante}. "
            f"Detectados: {actores_txt}. "
            f"Conflict score: {r.conflict_score:.1%}."
        )

        # P3: ¿Quién ganó con mi error?
        if r.outcome == TradeOutcome.LOSS.value:
            p3 = (
                f"Perdiste {abs(r.pnl_pct):.1%}. "
                f"Con conflict_score={r.conflict_score:.1%}, "
                f"los actores adversos ({r.actor_dominante} y aliados) "
                f"probablemente se beneficiaron del movimiento contrario."
            )
        elif r.outcome == TradeOutcome.WIN.value:
            p3 = (
                f"Ganaste {r.pnl_pct:.1%}. "
                f"Los actores con dirección opuesta absorbieron pérdidas."
            )
        else:
            p3 = "Trade aún abierto — respuesta disponible al cierre."

        # P4: ¿Tu predicción cambió el mercado?
        if r.reflexivity_score > 0.50:
            p4 = (
                f"Reflexividad ALTA ({r.reflexivity_score:.0%}). "
                f"Tu orden fue visible. Posible front-running por actores con C alto."
            )
        elif r.reflexivity_score > 0.20:
            p4 = (
                f"Reflexividad MODERADA ({r.reflexivity_score:.0%}). "
                f"Impacto limitado pero considerar TWAP en trades futuros."
            )
        else:
            p4 = (
                f"Reflexividad BAJA ({r.reflexivity_score:.0%}). "
                f"Tu predicción no movió el mercado significativamente."
            )

        # P5: ¿Debería haber operado?
        debia = self._debia_operar(r, rr)
        p5 = debia

        return {
            "P1_p_base":          p1,
            "P2_actores":         p2,
            "P3_quien_gano":      p3,
            "P4_reflexividad":    p4,
            "P5_debia_operar":    p5,
        }

    def _debia_operar(self, r: TradeRecord, rr: float) -> str:
        razones_si  = []
        razones_no  = []

        if r.p_final > 0.58:
            razones_si.append(f"P_final favorable ({r.p_final:.1%})")
        else:
            razones_no.append(f"P_final débil ({r.p_final:.1%})")

        if r.robustez > 0.55:
            razones_si.append(f"Robustez suficiente ({r.robustez:.1%})")
        else:
            razones_no.append(f"Robustez baja ({r.robustez:.1%})")

        if r.conflict_score < 0.35:
            razones_si.append(f"Conflicto bajo ({r.conflict_score:.1%})")
        else:
            razones_no.append(f"Conflicto alto ({r.conflict_score:.1%})")

        if rr >= 1.5:
            razones_si.append(f"R/R adecuado ({rr:.1f}x)")
        elif rr > 0:
            razones_no.append(f"R/R insuficiente ({rr:.1f}x)")

        if "EVITAR" in r.recomendacion_c3:
            razones_no.append("C3 recomendó EVITAR")

        if len(razones_si) > len(razones_no):
            conclusion = "✓ SÍ DEBÍA OPERAR"
        elif len(razones_no) > len(razones_si):
            conclusion = "✗ NO DEBÍA OPERAR"
        else:
            conclusion = "⚡ DECISIÓN DEFENSIBLE — señales mixtas"

        si_txt  = "; ".join(razones_si)  or "ninguna"
        no_txt  = "; ".join(razones_no) or "ninguna"
        return (
            f"{conclusion}. "
            f"A favor: [{si_txt}]. "
            f"En contra: [{no_txt}]."
        )


# ─── Auditoría del Sistema ────────────────────────────────────────────────────

class SystemAudit:
    """
    Orquesta todos los analizadores.
    Produce el reporte final de auditoría del sistema.
    """

    def __init__(self):
        self.brier    = BrierAnalyzer()
        self.conflict = ConflictAnalysis()
        self.bias     = BiasDetector()
        self.mpia     = MpiaQuestioner()

    def run(self, history: PredictionHistory) -> Dict[str, Any]:
        closed = history.closed
        logs   = self.brier.build_logs(closed)

        report = {
            "timestamp":      datetime.now(timezone.utc).isoformat(),
            "total_trades":   len(history.records),
            "trades_cerrados": len(closed),
            "trades_abiertos": len(history.open_trades),
            "performance": {
                "brier":    self.brier.compute(closed),
                "conflict": self.conflict.analyze(closed),
                "bias":     self.bias.analyze(logs),
            },
            "audit_logs": [l.__dict__ for l in logs],
        }
        return report

    def audit_trade(self, record: TradeRecord) -> Dict[str, Any]:
        """Auditoría individual de un trade — responde las 5 preguntas."""
        return {
            "trade_id": record.trade_id,
            "asset":    record.asset,
            "5_preguntas": self.mpia.responder(record),
        }

    def print_audit(self, record: TradeRecord):
        """Print CLI de las 5 preguntas para un trade."""
        result = self.audit_trade(record)
        q = result["5_preguntas"]
        print(f"\n{'='*65}")
        print(f"  MPIA-PLUS | CAPA 5 — Auditoría: {record.asset} [{record.trade_id}]")
        print(f"{'='*65}")
        for key, answer in q.items():
            label = key.replace("_", " ").upper()
            print(f"\n  {label}:")
            print(f"    {answer}")
        print(f"{'='*65}\n")

    def print_system_report(self, history: PredictionHistory):
        """Print CLI del reporte del sistema completo."""
        report = self.run(history)
        perf   = report["performance"]
        brier  = perf["brier"]
        conf   = perf["conflict"]
        bias   = perf["bias"]

        print(f"\n{'='*65}")
        print(f"  MPIA-PLUS | CAPA 5 — Reporte del Sistema")
        print(f"  {report['timestamp'][:19]}")
        print(f"{'='*65}")
        print(f"  Trades: {report['total_trades']} total | "
              f"{report['trades_cerrados']} cerrados | "
              f"{report['trades_abiertos']} abiertos")

        print(f"\n  Brier Score:")
        if brier["brier_score"] is not None:
            print(f"    {brier['brier_score']:.4f} — {brier['interpretacion']}")
            print(f"    (n={brier['n']})")
        else:
            print(f"    Sin datos suficientes aún.")

        print(f"\n  Accuracy por nivel de conflicto:")
        for nivel in ["bajo_conflicto", "medio_conflicto", "alto_conflicto"]:
            d = conf[nivel]
            acc = f"{d['accuracy']:.1%}" if d["accuracy"] is not None else "sin datos"
            print(f"    {nivel:20}: {acc}  (n={d['n']})")
        print(f"    → {conf['interpretacion']}")

        print(f"\n  Sesgo del modelo:")
        if bias["bias_promedio"] is not None:
            print(f"    {bias['tipo']}")
            print(f"    Bias promedio: {bias['bias_promedio']:+.4f}  (n={bias['n']})")
        else:
            print(f"    Sin datos suficientes aún.")
        print(f"{'='*65}\n")


# ─── CLI Interactivo ─────────────────────────────────────────────────────────

class TradeCLI:
    """
    Interfaz de consola para ingresar datos del trade.
    El sistema analiza el mercado primero, luego el trader
    ingresa su intención y el CLI construye el TradeRecord completo.
    """

    ASSETS    = ["BTC", "ETH", "XRP", "SOL"]
    MENU_OPTS = ["1", "2", "3", "4"]

    def _header(self, texto: str):
        print(f"\n{'─'*55}")
        print(f"  {texto}")
        print(f"{'─'*55}")

    def _leer_float(self, prompt: str, minimo: float = 0.0) -> float:
        while True:
            try:
                val = float(input(f"  {prompt}: ").strip())
                if val <= minimo:
                    print(f"  ⚠ Debe ser mayor a {minimo}. Intentá de nuevo.")
                    continue
                return val
            except ValueError:
                print("  ⚠ Ingresá un número válido (ej: 83500 o 1.5)")

    def _leer_opcion(self, prompt: str, opciones: list) -> str:
        while True:
            val = input(f"  {prompt}: ").strip().upper()
            if val in [o.upper() for o in opciones]:
                return val
            print(f"  ⚠ Opciones válidas: {', '.join(opciones)}")

    def menu_principal(self, n_abiertos: int = 0) -> str:
        self._header("MPIA-PLUS v1 — Menú Principal")
        abiertos_txt = f"({n_abiertos} abierto/s)" if n_abiertos else "(ninguno abierto)"
        print("  [1] Nuevo análisis + registrar trade")
        print(f"  [2] Cerrar trade abierto        {abiertos_txt}")
        print("  [3] Ver reporte del sistema")
        print("  [4] Salir")
        print()
        print("  i  [1] corre C1->C2->C3->C4 automaticamente, luego te pide tus datos")
        print("  i  [2] registras el resultado real despues de que el trade se cierre")
        return self._leer_opcion("Elegi una opcion", self.MENU_OPTS)

    def pedir_asset(self) -> str:
        self._header("Selección de Asset")
        for i, a in enumerate(self.ASSETS, 1):
            print(f"  [{i}] {a}")
        idx = int(self._leer_opcion(
            "Asset",
            [str(i) for i in range(1, len(self.ASSETS) + 1)]
        ))
        return self.ASSETS[idx - 1]

    def pedir_prediccion(self) -> str:
        self._header("Tu Predicción de Mercado")
        print("  ¿Creés que el precio va a subir o bajar?")
        return self._leer_opcion("Dirección (UP/DOWN)", ["UP", "DOWN"])

    def pedir_intent(self, last_price: float) -> dict:
        """
        Solicita al trader los datos de su orden:
        side, monto, apalancamiento, entry, stop loss, take profit.
        """
        self._header("Datos de tu Orden")
        print(f"  Precio actual de mercado: ${last_price:,.4f}\n")

        side       = self._leer_opcion("Lado (BUY/SELL)", ["BUY", "SELL"])
        monto_usd  = self._leer_float("Monto a operar (USD)", minimo=1.0)
        apalanca   = self._leer_float("Apalancamiento (1 = sin apalancamiento)", minimo=0.0)

        print(f"\n  Niveles de precio:")
        entry      = self._leer_float("Entry price (precio de entrada)", minimo=0.0)

        if side == "BUY":
            print(f"  Stop Loss debe ser MENOR al entry ({entry:,.4f})")
            sl = self._leer_float("Stop Loss", minimo=0.0)
            print(f"  Take Profit debe ser MAYOR al entry ({entry:,.4f})")
            tp = self._leer_float("Take Profit", minimo=entry)
        else:
            print(f"  Stop Loss debe ser MAYOR al entry ({entry:,.4f})")
            sl = self._leer_float("Stop Loss", minimo=entry)
            print(f"  Take Profit debe ser MENOR al entry ({entry:,.4f})")
            tp = self._leer_float("Take Profit", minimo=0.0)

        notas = input("  Notas (opcional, Enter para omitir): ").strip()

        # Calcular riesgo en USD
        if side == "BUY":
            riesgo_pct = (entry - sl) / entry * 100
            ganancia_pct = (tp - entry) / entry * 100
        else:
            riesgo_pct = (sl - entry) / entry * 100
            ganancia_pct = (entry - tp) / entry * 100

        rr = round(ganancia_pct / riesgo_pct, 2) if riesgo_pct > 0 else 0
        riesgo_usd = round(monto_usd * apalanca * riesgo_pct / 100, 2)

        self._header("Resumen de tu Orden")
        print(f"  Side:          {side}")
        print(f"  Monto:         ${monto_usd:,.2f} USD")
        print(f"  Apalancamiento: x{apalanca}")
        print(f"  Exposición:    ${monto_usd * apalanca:,.2f} USD")
        print(f"  Entry:         ${entry:,.4f}")
        print(f"  Stop Loss:     ${sl:,.4f}  (riesgo: {riesgo_pct:.2f}%)")
        print(f"  Take Profit:   ${tp:,.4f}  (ganancia: {ganancia_pct:.2f}%)")
        print(f"  Risk/Reward:   {rr:.2f}x")
        print(f"  Riesgo en USD: ${riesgo_usd:,.2f}")

        confirmar = self._leer_opcion("\n  ¿Confirmar? (SI/NO)", ["SI", "NO"])
        if confirmar == "NO":
            print("  Cancelado. Volvé al menú.")
            return None

        return {
            "side":        side,
            "size_usd":    monto_usd,
            "leverage":    apalanca,
            "entry_price": entry,
            "stop_loss":   sl,
            "take_profit": tp,
            "risk_reward": rr,
            "notas":       notas,
        }

    def pedir_cierre(self, history: PredictionHistory) -> Optional[str]:
        """Selecciona un trade abierto y solicita datos de cierre."""
        abiertos = history.open_trades
        if not abiertos:
            print("\n  No hay trades abiertos.")
            return None

        self._header("Cerrar Trade")
        for i, r in enumerate(abiertos, 1):
            print(f"  [{i}] {r.asset} | {r.side} | entry=${r.entry_price:,.4f} "
                  f"| {r.timestamp[:10]} | id={r.trade_id}")

        idx = int(self._leer_opcion(
            "Elegí el trade a cerrar",
            [str(i) for i in range(1, len(abiertos) + 1)]
        ))
        record = abiertos[idx - 1]

        print(f"\n  Trade: {record.asset} {record.side} @ ${record.entry_price:,.4f}")
        exit_price   = self._leer_float("Precio de salida (exit price)", minimo=0.0)
        outcome_str  = self._leer_opcion("Resultado (WIN/LOSS)", ["WIN", "LOSS"])

        if record.side == "BUY":
            pnl = (exit_price - record.entry_price) / record.entry_price * 100
        else:
            pnl = (record.entry_price - exit_price) / record.entry_price * 100

        resultado_real = 1.0 if exit_price > record.entry_price else 0.0
        notas = input("  Notas del cierre (opcional): ").strip()

        print(f"\n  PnL calculado: {pnl:+.2f}%")

        return {
            "trade_id":      record.trade_id,
            "exit_price":    exit_price,
            "outcome":       outcome_str,
            "pnl_pct":       round(pnl / 100, 4),
            "resultado_real": resultado_real,
            "notas":         notas,
        }


# ─── Entry point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)

    from src.capas.capaUno_ingesta_datos import IngestaPipeline
    from src.capas.capaDos_detection import DetectorEngine
    from src.capas.capaTres_incentivos import IncentivosEngine, TraderPrediction
    from src.capas.capaCuatro_prediction import PrediccionEngine, OrderIntent, Side
    import time

    pipeline   = IngestaPipeline()
    detector   = DetectorEngine()
    incentivos = IncentivosEngine()
    prediccion = PrediccionEngine()
    auditoria  = SystemAudit()
    history    = PredictionHistory()
    cli        = TradeCLI()

    print("\n" + "="*55)
    print("  MPIA-PLUS — Sistema de Auditoría de Decisiones Cripto")
    print("  Semanas 1-5 | Capas 1-5 activas")
    print("="*55)

    while True:
        opcion = cli.menu_principal(n_abiertos=len(history.open_trades))

        # ── [1] Nuevo análisis ────────────────────────────────────────────────
        if opcion == "1":
            asset      = cli.pedir_asset()
            prediccion_trader = cli.pedir_prediccion()

            print(f"\n  Analizando {asset}... (Capas 1→2→3→4)")

            summary   = pipeline.fetch_all(asset)
            detection = detector.analyze(summary)
            report_c3 = incentivos.analyze(
                detection.to_dict(),
                trader_prediction=TraderPrediction(prediccion_trader),
            )
            volume_24h = summary.get("raw", {}).get("binance", {}).get(
                "quote_volume_24h", 1_000_000.0
            )

            # Mostrar análisis del sistema antes de pedir datos del trader
            detection.print_report()
            report_c3.print_report()

            # Pedir datos del trader
            intent_data = cli.pedir_intent(summary["last_price"])
            if intent_data is None:
                continue

            report_c4 = prediccion.analyze(
                incentivos_report=report_c3.to_dict(),
                intent=OrderIntent(
                    side=Side(intent_data["side"]),
                    size_usd=intent_data["size_usd"],
                    leverage=intent_data["leverage"],
                ),
                volume_24h=volume_24h,
            )
            report_c4.print_report()

            # Construir y guardar TradeRecord
            d4 = report_c4.to_dict()
            d3 = report_c3.to_dict()
            d2 = detection.to_dict()

            record = TradeRecord(
                asset=asset,
                p_base=d4["cadena_probabilidades"]["p_base"],
                p_final=d4["cadena_probabilidades"]["p_final"],
                ajuste_externo=d4["cadena_probabilidades"]["ajuste_externo"],
                robustez=d4["robustez"],
                conflict_score=d3["conflict_score"],
                decision=d4["decision"].split("—")[0].strip(),
                kelly_sugerido=d4["sizing"]["kelly_fraction"],
                recomendacion_c3=d3["recomendacion"],
                actor_dominante=d2["dominant_actor"],
                actores_detectados=[a["type"] for a in d2["actors"]],
                reflexivity_score=d4["reflexividad"]["score"],
                side=intent_data["side"],
                entry_price=intent_data["entry_price"],
                stop_loss=intent_data["stop_loss"],
                take_profit=intent_data["take_profit"],
                risk_reward=intent_data["risk_reward"],
                outcome=TradeOutcome.OPEN.value,
                resultado_real=-1.0,
                notas=intent_data["notas"],
            )

            path = history.add(record)
            print(f"\n  ✓ Trade registrado: {record.trade_id}")
            print(f"  ✓ Guardado en: {path}")

            # 5 preguntas MPIA
            auditoria.print_audit(record)

        # ── [2] Cerrar trade ──────────────────────────────────────────────────
        elif opcion == "2":
            cierre = cli.pedir_cierre(history)
            if cierre:
                trade_id = cierre.pop("trade_id")
                history.update(trade_id, **cierre)
                print(f"\n  ✓ Trade {trade_id} cerrado correctamente.")
                # Auditar con resultado real
                for r in history.records:
                    if r.trade_id == trade_id:
                        auditoria.print_audit(r)
                        break

        # ── [3] Reporte del sistema ───────────────────────────────────────────
        elif opcion == "3":
            auditoria.print_system_report(history)

        # ── [4] Salir ─────────────────────────────────────────────────────────
        elif opcion == "4":
            print("\n  Hasta la próxima.\n")
            break