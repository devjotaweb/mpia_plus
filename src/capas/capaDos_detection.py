"""
MPIA-PLUS: Capa 2 — Detección de Actores (v2)
===============================================
Mejora: cada actor ahora calcula I×C×D para alimentar Capa 3.

  I = Incentivo  — ¿cuánto gana este actor si el mercado se mueve?
  C = Capacidad  — ¿cuánto poder tiene para moverlo?
  D = Detección  — confianza de nuestra señal (0-1)

Fuentes académicas integradas por actor:
  MACRO:      Baur & Lucey (2021) — C=0.95
  WHALE:      Levin (2023), CryptoQuant — I=0.85, C=0.80
  INSIDER:    Foley et al. (2023) SSRN:4128375 — I=0.95, C=0.70
  BOT:        Brogaard et al. (2021) — I=0.60, C=0.80
  INFLUENCER: Urquhart (2024) — I=0.70, C=0.50

APIs activas:
  ✓ Binance        — precio, velas OHLCV, orderbook
  ✓ Alternative.me — Fear & Greed Index
  ⏳ Glassnode     — whale wallets, netflow (GLASSNODE_KEY en .env)
  ⏳ LunarCrush    — sentimiento social (LUNARCRUSH_KEY en .env)

Uso:
  python src/capas/capa2_deteccion.py
"""

import sys
import os
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

log = logging.getLogger("capa2_deteccion")


# ─── Constantes I×C por actor (de literatura académica) ──────────────────────
# D se calcula dinámicamente = confidence del detector

ICD_CONSTANTS = {
    # actor      I      C      fuente
    "WHALE":     (0.85, 0.80), # Levin 2023 / CryptoQuant
    "INSIDER":   (0.95, 0.70), # Foley et al. 2023 SSRN:4128375
    "BOT":       (0.60, 0.80), # Brogaard et al. 2021
    "INFLUENCER":(0.70, 0.50), # Urquhart 2024
    "MACRO":     (0.50, 0.95), # Baur & Lucey 2021
}

ICD_SOURCES = {
    "WHALE":      "Levin (2023) + CryptoQuant — Exchange Netflow Impact",
    "INSIDER":    "Foley et al. (2023) — SSRN:4128375",
    "BOT":        "Brogaard et al. (2021) — JFinEco doi:10.1016/j.jfineco.2021.05.044",
    "INFLUENCER": "Urquhart (2024) — social_media_crypto_pump_dump_2024",
    "MACRO":      "Baur & Lucey (2021) — doi:10.1016/j.econlet.2021.109777",
}


# ─── Estructuras de salida ────────────────────────────────────────────────────

@dataclass
class ICDScore:
    """Componentes del score I×C×D para Capa 3."""
    incentivo:  float          # I — fijo por tipo de actor (literatura)
    capacidad:  float          # C — fijo por tipo de actor (literatura)
    deteccion:  float          # D — dinámico = confidence del detector
    icd:        float          # I × C × D — score final
    fuente:     str            # Referencia académica


@dataclass
class ActorDetection:
    actor_type: str
    confidence: float          # 0.0 a 1.0
    evidence: list[str]
    estimated_impact: float    # % impacto estimado en precio
    direction: str             # UP / DOWN / NEUTRAL
    icd_score: ICDScore        # ← NUEVO: alimenta Capa 3
    data_sources_used: list[str] = field(default_factory=list)
    alert_level: str = "LOW"
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())


@dataclass
class DetectionReport:
    asset: str
    timestamp: str
    actors_detected: list[ActorDetection]
    dominant_actor: Optional[str]
    market_manipulation_score: float
    p_base: float
    narrative: str
    data_quality: dict

    def to_dict(self) -> dict:
        return {
            "asset":              self.asset,
            "timestamp":          self.timestamp,
            "p_base":             self.p_base,
            "dominant_actor":     self.dominant_actor,
            "manipulation_score": self.market_manipulation_score,
            "data_quality":       self.data_quality,
            "narrative":          self.narrative,
            "actors": [
                {
                    "type":       a.actor_type,
                    "confidence": a.confidence,
                    "impact":     a.estimated_impact,
                    "direction":  a.direction,
                    "alert":      a.alert_level,
                    "evidence":   a.evidence,
                    "sources":    a.data_sources_used,
                    # ICD — para Capa 3
                    "icd": {
                        "I":       a.icd_score.incentivo,
                        "C":       a.icd_score.capacidad,
                        "D":       a.icd_score.deteccion,
                        "ICD":     a.icd_score.icd,
                        "fuente":  a.icd_score.fuente,
                    },
                }
                for a in self.actors_detected
            ],
        }

    def print_report(self):
        d = self.to_dict()
        print(f"\n{'='*65}")
        print(f"  MPIA-PLUS | CAPA 2 — {d['asset']} | {self.timestamp[:19]}")
        print(f"{'='*65}")
        print(f"  P_base:             {d['p_base']:.1%}")
        print(f"  Actor dominante:    {d['dominant_actor']}")
        print(f"  Score manipulación: {d['manipulation_score']:.1%}")

        print(f"\n  Calidad de datos:")
        for src, ok in d["data_quality"].items():
            estado = "✓" if ok else "⏳"
            print(f"    {estado}  {src}")

        if d["actors"]:
            print(f"\n  Actores detectados ({len(d['actors'])}):")
            for a in d["actors"]:
                icd = a["icd"]
                print(f"\n    [{a['alert']:8}] {a['type']:12} "
                      f"conf={a['confidence']:.0%}  "
                      f"impact=±{a['impact']}%  "
                      f"dir={a['direction']}")
                print(f"    {'':10} I={icd['I']}  C={icd['C']}  "
                      f"D={icd['D']:.2f}  → ICD={icd['ICD']:.3f}")
                print(f"    {'':10} fuente: {icd['fuente']}")
                for ev in a["evidence"]:
                    print(f"    {'':10} → {ev}")
        else:
            print("\n  Sin actores significativos — mercado retail normal.")

        print(f"\n  Narrativa:")
        for line in d["narrative"].split("\n"):
            print(f"  {line}")
        print(f"{'='*65}\n")


# ─── Helper ───────────────────────────────────────────────────────────────────

def _safe(value, default):
    """Retorna default si value es None."""
    return default if value is None else value


def _build_icd(actor_type: str, confidence: float) -> ICDScore:
    """
    Construye el ICDScore para un actor.
    I y C son constantes de literatura; D = confidence del detector.
    """
    I, C = ICD_CONSTANTS.get(actor_type, (0.5, 0.5))
    D = round(confidence, 4)
    return ICDScore(
        incentivo=I,
        capacidad=C,
        deteccion=D,
        icd=round(I * C * D, 4),
        fuente=ICD_SOURCES.get(actor_type, "pendiente")
    )
# ─── Fórmula P_base — extraída como función pura ──────────────────────────────
# Única fuente de verdad: usada tanto en vivo (DetectorEngine) como en backtest.
# Si la modificás acá, el backtest automáticamente valida la versión actual.
#12/08/2026
def estimate_p_base(
    price_change_24h_pct: float,
    bid_ask_ratio: float = 1.0,
    fear_greed: float = 50,
) -> float:
    """
    Modelo heurístico de P_base. Ver docstring de _estimate_p_base()
    en DetectorEngine para contexto de cada término.
    """
    p = 0.50
    p += price_change_24h_pct * 0.004
    if bid_ask_ratio > 1.3:
        p += 0.04
    elif bid_ask_ratio < 0.7:
        p -= 0.04
    if fear_greed < 25:
        p += 0.05
    elif fear_greed > 75:
        p -= 0.05
    return round(max(0.05, min(0.95, p)), 3)

# ─── Detectores ───────────────────────────────────────────────────────────────

class WhaleDetector:
    """
    I=0.85: Top 100 BTC holders controlan $200B+ — ganan vendiendo contra tu predicción.
    C=0.80: Pueden mover precio 2-5% en 1h via orderbook. No pueden contra macro.
    D=confidence: Bid/Ask ratio es observable directo desde Binance.

    Señales activas:  orderbook, volumen (Binance)
    Señales ⏳:       netflow exchanges, whale wallets (Glassnode)
    """

    def detect(self, s: dict) -> Optional[ActorDetection]:
        evidence = []
        score = 0.0

        bar = _safe(s.get("bid_ask_ratio"), 1.0)
        spread = _safe(s.get("spread"), 0)
        last_price = _safe(s.get("last_price"), 1)
        spread_pct = spread / last_price * 100 if last_price else 0

        # Presión en orderbook
        if bar > 2.0:
            score += 0.35
            evidence.append(f"Bid/Ask ratio muy alto: {bar:.3f} — acumulación ballena posible")
        elif bar > 1.5:
            score += 0.20
            evidence.append(f"Bid/Ask ratio elevado: {bar:.3f} — presión compradora")
        elif bar < 0.5:
            score += 0.35
            evidence.append(f"Bid/Ask ratio muy bajo: {bar:.3f} — distribución ballena posible")
        elif bar < 0.7:
            score += 0.20
            evidence.append(f"Bid/Ask ratio bajo: {bar:.3f} — presión vendedora")

        if spread_pct > 0.05:
            score += 0.15
            evidence.append(f"Spread amplio: {spread_pct:.4f}% — posible retiro de liquidez")

        vol_24h = _safe(s.get("volume_24h"), 0)
        avg_vol = _safe(s.get("avg_volume_1h"), 0)
        if avg_vol > 0 and vol_24h > avg_vol * 24 * 2:
            score += 0.20
            evidence.append(f"Volumen 24h ({vol_24h:,.0f}) duplica promedio horario × 24")

        # Pendientes — informar sin penalizar
        if s.get("exchange_netflow") is None:
            evidence.append("⏳ Netflow exchanges: pendiente Glassnode (C podría subir a 0.95)")
        if s.get("whale_wallets_active") is None:
            evidence.append("⏳ Whale wallets activas: pendiente Glassnode")

        if score < 0.20:
            return None

        direction = "UP" if bar > 1.5 else ("DOWN" if bar < 0.7 else "NEUTRAL")

        return ActorDetection(
            actor_type="WHALE",
            confidence=min(score, 0.70),
            evidence=evidence,
            estimated_impact=round(score * 6.0, 2),
            direction=direction,
            icd_score=_build_icd("WHALE", min(score, 0.70)),
            data_sources_used=["binance_orderbook"],
            alert_level="HIGH" if score > 0.55 else "MEDIUM"
        )


class InsiderDetector:
    """
    I=0.95: Insider sabe resultado 24-72h antes = ganancia casi segura.
    C=0.70: Puede mover $10-50M pero detectado rápido — poder limitado.
    D=confidence: Volumen spike + timing son señales indirectas (no perfectas).
                  Confianza natural baja: 35-45%.

    Señales activas:  velas OHLCV spike de volumen vs baseline (Binance)
    Señales ⏳:       coordinación social (LunarCrush)

    Mejora aplicada: baseline ahora usa 20 velas (vs 6 anterior).
    """

    def detect(self, s: dict) -> Optional[ActorDetection]:
        evidence = []
        score = 0.0

        candles = s.get("raw", {}).get("binance", {}).get("candles_1h", [])
        if len(candles) < 8:
            return None

        volumes = [c["volume"] for c in candles]
        closes  = [c["close"]  for c in candles]

        # Baseline: hasta 20 velas excluyendo las últimas 3
        baseline = volumes[:-3]
        if len(baseline) > 20:
            baseline = baseline[-20:]
        avg_vol = sum(baseline) / len(baseline) if baseline else 1

        recent_max = max(volumes[-3:])
        vol_spike = recent_max / (avg_vol + 1e-9)

        price_move = abs(closes[-1] - closes[-2]) / closes[-2] * 100 if closes[-2] else 0

        if vol_spike > 4.0 and price_move > 1.5:
            score += 0.50
            evidence.append(
                f"Spike volumen x{vol_spike:.1f} (baseline 20h) + movimiento {price_move:.2f}% "
                f"— patrón insider clásico (Foley et al. 2023)"
            )
        elif vol_spike > 3.0 and price_move > 1.0:
            score += 0.32
            evidence.append(f"Spike volumen x{vol_spike:.1f} con movimiento {price_move:.2f}%")

        if vol_spike > 6.0:
            score += 0.20
            evidence.append(f"Volumen extremo: x{vol_spike:.1f} del baseline 20h")

        # Social — solo si disponible
        if s.get("social_coordinated") is True:
            score += 0.25
            evidence.append("Actividad social coordinada detectada")
        elif s.get("social_coordinated") is None:
            evidence.append("⏳ Coordinación social: pendiente LunarCrush")

        if score < 0.28:
            return None

        direction = "UP" if closes[-1] > closes[-2] else "DOWN"

        return ActorDetection(
            actor_type="INSIDER",
            confidence=min(score, 0.85),
            evidence=evidence,
            estimated_impact=round(score * 5.0, 2),
            direction=direction,
            icd_score=_build_icd("INSIDER", min(score, 0.85)),
            data_sources_used=["binance_candles"],
            alert_level="CRITICAL" if score > 0.70 else "HIGH"
        )


class BotDetector:
    """
    I=0.60: Bots ganan con spread arbitrage — no importa la dirección.
            Si predices dirección, bots ganan igual (posición neutral).
    C=0.80: HFT ejecuta 1000s trades/sec pero efecto acotado a minutos.
    D=confidence: Spread + orderbook son observables directos.
                  Confianza natural alta: 45-50%.

    Señales activas:  spread, orderbook, volumen + precio (Binance)
    Mejor cobertura actual — todos sus datos vienen de Binance.
    """

    def detect(self, s: dict) -> Optional[ActorDetection]:
        evidence = []
        score = 0.0

        spread = _safe(s.get("spread"), 0)
        last_price = _safe(s.get("last_price"), 1)
        spread_pct = spread / last_price * 100 if last_price else 0

        if spread_pct < 0.003:
            score += 0.45
            evidence.append(
                f"Spread ultra-ajustado: {spread_pct:.5f}% — "
                f"señal HFT fuerte (Brogaard et al. 2021)"
            )
        elif spread_pct < 0.006:
            score += 0.25
            evidence.append(f"Spread ajustado: {spread_pct:.5f}% — posible actividad algorítmica")

        # Simetría orderbook
        ob = s.get("raw", {}).get("binance", {}).get("orderbook", {})
        bids = ob.get("bids", [])
        asks = ob.get("asks", [])

        if len(bids) >= 5 and len(asks) >= 5:
            avg_b = sum(b[1] for b in bids[:5]) / 5
            avg_a = sum(a[1] for a in asks[:5]) / 5
            symmetry = 1 - abs(avg_b - avg_a) / (avg_b + avg_a + 1e-9)
            if symmetry > 0.93:
                score += 0.35
                evidence.append(f"Simetría orderbook: {symmetry:.3f} — market-maker bot")
            elif symmetry > 0.85:
                score += 0.15
                evidence.append(f"Simetría orderbook moderada: {symmetry:.3f}")

        price_change = abs(_safe(s.get("price_change_24h_pct"), 0))
        avg_vol_1h = _safe(s.get("avg_volume_1h"), 0)

        if avg_vol_1h > 2000 and price_change < 0.8:
            score += 0.20
            evidence.append(
                f"Alto volumen/hora ({avg_vol_1h:,.0f}) + precio estable "
                f"({price_change:.2f}%) — market-maker activo"
            )

        if score < 0.25:
            return None

        return ActorDetection(
            actor_type="BOT",
            confidence=min(score, 0.85),
            evidence=evidence,
            estimated_impact=round(score * 1.5, 2),
            direction="NEUTRAL",
            icd_score=_build_icd("BOT", min(score, 0.85)),
            data_sources_used=["binance_orderbook", "binance_ticker"],
            alert_level="MEDIUM" if score > 0.55 else "LOW"
        )


class InfluencerDetector:
    """
    I=0.70: Influencer con 100K+ seguidores mueve $5-50M en compras.
            Riesgo bubble si coincide con tu predicción alcista.
    C=0.50: Mueve 2-3% corto plazo — desaparece si macro falla.
    D=confidence: Sentimiento es indirecto. Confianza baja natural.

    Señales activas:  ninguna (⏳ LunarCrush pendiente)
    Retorna None hasta tener datos sociales reales.
    """

    def detect(self, s: dict) -> Optional[ActorDetection]:
        sentiment   = s.get("social_sentiment")
        coordinated = s.get("social_coordinated")

        if sentiment is None and coordinated is None:
            return None

        evidence = []
        score = 0.0

        if coordinated is True:
            score += 0.45
            evidence.append("Publicación coordinada detectada (posible pump narrativo)")

        if sentiment is not None and abs(sentiment) > 0.6:
            score += 0.35
            txt = "positivo extremo" if sentiment > 0 else "negativo extremo"
            evidence.append(f"Sentimiento {txt}: {sentiment:.2f} (Urquhart 2024)")

        if score < 0.25:
            return None

        direction = "UP" if (sentiment or 0) > 0.3 else ("DOWN" if (sentiment or 0) < -0.3 else "NEUTRAL")

        return ActorDetection(
            actor_type="INFLUENCER",
            confidence=min(score, 0.80),
            evidence=evidence,
            estimated_impact=round(score * 5.0, 2),
            direction=direction,
            icd_score=_build_icd("INFLUENCER", min(score, 0.80)),
            data_sources_used=["lunarcrush"],
            alert_level="HIGH" if score > 0.65 else "MEDIUM"
        )


class MacroDetector:
    """
    I=0.50: Macro-traders ganan con volatilidad, no direccionalidad.
            Si BTC sube O baja, macro-trader gana igual (opciones, spreads).
            Fuente: Soros — Reflexivity and Economics (SSRN).
    C=0.95: Fed + SP500 tienen 95% de correlación con cripto.
            Máxima capacidad de cualquier actor.
    D=confidence: Fear & Greed es métrica directa de macro-sentiment.
                  Validado vs CME Futures data (Alternative.me).

    Señales activas:  Fear & Greed Index (Alternative.me) ✓
    Señales ⏳:       correlaciones DXY/SP500 (CoinGecko Pro)
    """

    def detect(self, s: dict) -> Optional[ActorDetection]:
        evidence = []
        score = 0.0

        fear_greed = _safe(s.get("fear_greed"), 50)
        fg_label   = _safe(s.get("fear_greed_label"), "Neutral")
        change     = _safe(s.get("price_change_24h_pct"), 0)

        if fear_greed <= 20:
            score += 0.50
            evidence.append(f"Fear & Greed MIEDO EXTREMO: {fear_greed}/100 ({fg_label})")
        elif fear_greed <= 30:
            score += 0.35
            evidence.append(f"Fear & Greed MIEDO: {fear_greed}/100 ({fg_label})")
        elif fear_greed >= 80:
            score += 0.50
            evidence.append(f"Fear & Greed CODICIA EXTREMA: {fear_greed}/100 ({fg_label})")
        elif fear_greed >= 70:
            score += 0.35
            evidence.append(f"Fear & Greed CODICIA: {fear_greed}/100 ({fg_label})")

        # Precio consistente con macro
        if fear_greed <= 30 and change < -3.0:
            score += 0.20
            evidence.append(f"Caída {change:.2f}% consistente con macro bearish")
        elif fear_greed >= 70 and change > 3.0:
            score += 0.20
            evidence.append(f"Subida {change:.2f}% consistente con macro bullish")

        evidence.append("⏳ Correlaciones DXY/SP500: pendiente CoinGecko Pro")

        if score < 0.25:
            return None

        direction = "DOWN" if fear_greed <= 35 else ("UP" if fear_greed >= 65 else "NEUTRAL")

        return ActorDetection(
            actor_type="MACRO",
            confidence=min(score, 0.80),
            evidence=evidence,
            estimated_impact=round(score * 4.0, 2),
            direction=direction,
            icd_score=_build_icd("MACRO", min(score, 0.80)),
            data_sources_used=["alternative_me"],
            alert_level="HIGH" if fear_greed <= 20 or fear_greed >= 80 else "MEDIUM"
        )


# ─── Motor Principal ──────────────────────────────────────────────────────────

class DetectorEngine:

    def __init__(self):
        self.detectors = {
            "WHALE":      WhaleDetector(),
            "INSIDER":    InsiderDetector(),
            "BOT":        BotDetector(),
            "INFLUENCER": InfluencerDetector(),
            "MACRO":      MacroDetector(),
        }

    def analyze(self, summary: dict) -> DetectionReport:
        asset = summary["asset"]
        actors_found: list[ActorDetection] = []

        for name, detector in self.detectors.items():
            try:
                result = detector.detect(summary)
                if result:
                    actors_found.append(result)
            except Exception as e:
                log.warning(f"[{name}] Error en detector: {e}")

        actors_found.sort(key=lambda a: a.icd_score.icd, reverse=True)  # ordenar por ICD

        manipulation_score = self._calc_manipulation_score(actors_found)
        p_base             = self._estimate_p_base(summary)
        dominant           = actors_found[0].actor_type if actors_found else "RETAIL"
        narrative          = self._build_narrative(asset, actors_found, manipulation_score)
        data_quality       = self._check_data_quality(summary)

        return DetectionReport(
            asset=asset,
            timestamp=datetime.utcnow().isoformat(),
            actors_detected=actors_found,
            dominant_actor=dominant,
            market_manipulation_score=manipulation_score,
            p_base=p_base,
            narrative=narrative,
            data_quality=data_quality,
        )

    def _calc_manipulation_score(self, actors: list[ActorDetection]) -> float:
        """
        Ahora usa ICD directamente en vez de pesos manuales.
        Score = suma ponderada de ICD por actor.
        """
        if not actors:
            return 0.0
        total_icd = sum(a.icd_score.icd for a in actors)
        # Bonus si múltiples actores apuntan en misma dirección
        dirs = [a.direction for a in actors if a.direction != "NEUTRAL"]
        if len(dirs) >= 2 and len(set(dirs)) == 1:
            total_icd *= 1.25
        return round(min(total_icd, 1.0), 3)

    """
    def _estimate_p_base(self, s: dict) -> float:
        p = 0.50
        change = _safe(s.get("price_change_24h_pct"), 0)
        p += change * 0.004
        bar = _safe(s.get("bid_ask_ratio"), 1.0)
        if bar > 1.3:   p += 0.04
        elif bar < 0.7: p -= 0.04
        fg = _safe(s.get("fear_greed"), 50)
        if fg < 25:   p += 0.05
        elif fg > 75: p -= 0.05
        return round(max(0.05, min(0.95, p)), 3)
    """
    def _estimate_p_base(self, s: dict) -> float:
        return estimate_p_base(
            price_change_24h_pct=_safe(s.get("price_change_24h_pct"), 0),
            bid_ask_ratio=_safe(s.get("bid_ask_ratio"), 1.0),
            fear_greed=_safe(s.get("fear_greed"), 50),
        )
    
    def _check_data_quality(self, s: dict) -> dict:
        return {
            "binance_precio":    s.get("last_price") is not None,
            "binance_orderbook": s.get("bid_ask_ratio") is not None,
            "binance_velas":     bool(s.get("raw", {}).get("binance", {}).get("candles_1h")),
            "alternative_me_fg": s.get("fear_greed") is not None,
            "glassnode_onchain": s.get("whale_wallets_active") is not None,
            "lunarcrush_social": s.get("social_sentiment") is not None,
        }

    def _build_narrative(self, asset: str, actors: list[ActorDetection], manip: float) -> str:
        if not actors:
            return f"[{asset}] Sin actores significativos con datos actuales."

        lines = [f"[{asset}] Actores ordenados por ICD (mayor amenaza primero):"]
        for a in actors[:3]:
            real_ev = [e for e in a.evidence if not e.startswith("⏳")]
            ev_txt = real_ev[0] if real_ev else "señal débil"
            lines.append(
                f"  • {a.actor_type:12} ICD={a.icd_score.icd:.3f} "
                f"({a.direction}): {ev_txt}"
            )

        if manip > 0.55:
            lines.append(f"  ⚠️  Manipulación ALTA ({manip:.0%}) — revisar Capa 3 antes de operar.")
        elif manip > 0.30:
            lines.append(f"  ⚡ Manipulación MODERADA ({manip:.0%}) — ICD sugiere cautela.")
        else:
            lines.append(f"  ✓ Manipulación baja ({manip:.0%}) — ICD dentro de rangos normales.")

        return "\n".join(lines)


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)

    from src.capas.capaUno_ingesta_datos import IngestaPipeline
    import time

    pipeline = IngestaPipeline()
    engine   = DetectorEngine()

    for asset in ["BTC", "ETH", "XRP", "SOL"]:
        summary = pipeline.fetch_all(asset)
        report  = engine.analyze(summary)
        report.print_report()
        time.sleep(0.5)