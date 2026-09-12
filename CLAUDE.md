# MPIA-PLUS — Context IA

Sistema de auditoría de decisiones en mercados cripto.
No predice ganancias. Entiende quién influye en cada decisión antes de operar.

---

## Tech Stack

- Python 3.13+ — sin framework web
- `requests==2.32.5` — HTTP client (Binance, Alternative.me)
- `python-dotenv==1.2.1` — variables de entorno opcionales
- Todo lo demás es stdlib: `json`, `logging`, `dataclasses`, `pathlib`, `uuid`, `enum`
- Sin base de datos — persistencia en JSON dentro de `data/`

---

## Comandos

```bash
# Entorno virtual
python -m venv .venv
source .venv/bin/activate          # macOS/Linux
.venv\Scripts\activate             # Windows

# Dependencias
pip install -r requirements.txt

# Correr el sistema completo (entry point principal)
python src/capas/capaCinco_auditor.py

# Tests (cuando existan)
python -m pytest tests/ -v

# Calibrar Kelly por activo (script offline)
python scripts/calibrate_kelly_b.py

# Backtest de P_base
python scripts/backtest_p_base.py
```

---

## Estructura del Proyecto

```
mpia_plus/
├── CLAUDE.md                          ← este archivo
├── README.md                          ← documentación pública
├── requirements.txt
├── .gitignore
│
├── src/
│   └── capas/
│       ├── capaUno_ingesta_datos.py   ← C1: Binance + Alternative.me
│       ├── capaDos_detection.py       ← C2: Detección de actores (ICD scores)
│       ├── capaTres_incentivos.py     ← C3: Mapa de incentivos + recomendación
│       ├── capaCuatro_prediction.py   ← C4: P_final, robustez, Kelly
│       └── capaCinco_auditor.py       ← C5: CLI + registro + métricas (ENTRY POINT)
│
├── scripts/
│   ├── backtest_p_base.py             ← backtest offline de P_base
│   └── calibrate_kelly_b.py           ← calibra parámetro b por activo
│
├── data/
│   ├── kelly_b.json                   ← b calibrado por activo — NO TOCAR, NO COMMITEAR
│   ├── raw/                           ← snapshots de datos crudos (ignorado por git)
│   └── trades/                        ← un JSON por trade (ignorado por git)
│
├── tests/                             ← tests unitarios (pendiente de crear)
├── logs/                              ← generado en runtime (ignorado por git)
└── modelo_mock/                       ← prototipo inicial — solo referencia
```

---

## Arquitectura — Las 5 Capas

El pipeline corre **C1 → C2 → C3 → C4 → C5** automáticamente desde Capa 5.

**Contrato entre capas: cada capa expone `to_dict()` como interfaz de salida.**
No pasar objetos de una capa a otra directamente. Usar `to_dict()`.

```
C1  capaUno_ingesta_datos.py
    └── MarketSnapshot.to_dict()
        Datos: precio, velas OHLCV, orderbook, Fear & Greed Index
        APIs: Binance (pública), Alternative.me (pública)
        ⏳ Pendiente: CoinGecko, Glassnode, LunarCrush

C2  capaDos_detection.py
    └── DetectionReport.to_dict()
        Detecta actores: WHALE, INSIDER, BOT, INFLUENCER, MACRO
        Calcula ICDScore(I, C, D) por actor
        Fuentes: Foley (2023), Brogaard (2021), Urquhart (2024), Levin (2023), Baur & Lucey (2021)

C3  capaTres_incentivos.py
    └── IncentivosReport.to_dict()
        Pregunta: ¿quién gana si el trader falla?
        Calcula: ICD_signed = I × C × D × direction_sign
        Produce: conflict_score, recomendación (OPERAR / PRECAUCIÓN / EVITAR)
        VETO: si recomendación == EVITAR → C4 fuerza HOLD sin excepción

C4  capaCuatro_prediction.py
    └── PredictionResult.to_dict()
        P_final = clamp(P_base + Δ_ext + Δ_reflex, 0.05, 0.95)
        robustez = 1 - conflict_score
        Kelly Half = clamp(((p × b - q) / b) × 0.5, 0, kelly_cap)
        b calibrado por activo desde data/kelly_b.json
        Assets: BTC, ETH, XRP, SOL

C5  capaCinco_auditor.py  ← ENTRY POINT
    CLI interactivo — las 5 preguntas MPIA post-trade:
        1. ¿Cuál fue P_base?
        2. ¿Qué actores la bajaron o subieron?
        3. ¿Quién ganó con mi error?
        4. ¿Mi predicción cambió el mercado? (reflexividad)
        5. ¿Debería haber operado? ¿Por qué sí o no?
    Persiste trades en data/trades/ (un JSON por trade)
    Métricas: Brier Score, accuracy por conflicto, bias detector
```

---

## Convenciones de Código

```python
# Patrón: dataclass frozen=True para resultados de capa
@dataclass(frozen=True)
class PredictionResult:
    p_final: float
    robustez: float
    kelly_fraction: float
    # ...

    def to_dict(self) -> Dict[str, Any]:
        return {
            "p_final": self.p_final,
            "robustez": self.robustez,
            # ...
        }

# Patrón: CONFIG centralizado al inicio del módulo
CONFIG = {
    "umbral_conflict_alto": 0.55,
    "kelly_cap": 0.25,
}

# Patrón: Enums para recomendaciones, nunca strings sueltos
class Recommendation(Enum):
    OPERAR    = "OPERAR"
    PRECAUCION = "PRECAUCIÓN"
    EVITAR    = "EVITAR"

# Patrón: logger por módulo
log = logging.getLogger("capa4_prediccion")
```

**Naming:** `snake_case` para todo. Clases en `PascalCase`. Constantes en `UPPER_SNAKE`.
**Módulos:** un archivo por capa. No crear subcarpetas dentro de `capas/`.
**Imports:** stdlib primero, luego externos (`requests`, `dotenv`), luego internos.

---

## Boundaries

**Siempre hacer:**
- Usar `to_dict()` como contrato entre capas
- Respetar el veto EVITAR de C3 → C4 fuerza HOLD sin excepción
- Respetar bounds de P_final: `clamp(valor, 0.05, 0.95)`
- Usar `frozen=True` en dataclasses de resultado
- Loggear con `logging`, nunca con `print` en producción

**Preguntar primero:**
- Cambiar la fórmula de Kelly o sus parámetros
- Agregar una nueva dependencia a `requirements.txt`
- Modificar el schema de `TradeRecord` en C5 (rompe trades históricos)
- Agregar un nuevo actor a C2 (requiere literatura académica como fuente)
- Cambiar la API de Binance (afecta C1 y C2)

**Nunca hacer:**
- Commitear `data/kelly_b.json` — contiene calibración privada
- Commitear `.env` o cualquier archivo con keys
- Hardcodear rutas absolutas (usar `Path(__file__).resolve().parent`)
- Pasar objetos entre capas sin `to_dict()`
- Remover el veto EVITAR de C3
- Inventar valores académicos de ICD — si no hay fuente, usar placeholder y marcarlo ⏳

---

## APIs y Keys

| API | Key requerida | Variable `.env` | Estado |
|---|---|---|---|
| Binance | No | — | ✅ activa |
| Alternative.me | No | — | ✅ activa |
| CoinGecko | Opcional | `COINGECKO_KEY` | ⏳ pendiente |
| Glassnode | Sí | `GLASSNODE_KEY` | ⏳ pendiente |
| LunarCrush | Sí | `LUNARCRUSH_KEY` | ⏳ pendiente |

El sistema corre **sin ninguna key** usando solo Binance y Alternative.me.

---

## Assets Soportados

`BTC` · `ETH` · `XRP` · `SOL`

Para agregar un asset nuevo: actualizar `kelly_b.json` con b calibrado y registrarlo en C4.

---

## Estado Actual del Proyecto

```
✅ Pipeline C1→C2→C3→C4→C5 funcional
✅ Kelly calibrado empíricamente por activo (data/kelly_b.json)
✅ README exportable — funciona en máquina limpia
✅ .gitignore limpio

⏳ Tests unitarios — pendiente (PRIORIDAD 1)
   Críticos: Kelly Half, bounds P_final, veto EVITAR C3
⏳ Glassnode + LunarCrush — pendiente de integrar
⏳ Evidence Layer — trazabilidad fuente + timestamp por dato
⏳ Cierre automático por precio vía WebSocket
⏳ Migración a SQLite cuando el historial escale (>100 trades)
```

---

## Métricas del Sistema

| Métrica | Descripción | Útil con |
|---|---|---|
| Brier Score | Calidad de probabilidades (0=perfecto, 1=pésimo) | 5+ trades cerrados |
| Accuracy por conflicto | Resultados con conflict_score bajo vs alto | 10+ trades cerrados |
| Bias detector | ¿El modelo es sistemáticamente optimista o pesimista? | 10+ trades cerrados |

---

## Referencias Académicas (fuentes de ICD scores en C2)

- Foley et al. (2023) — SSRN:4128375 → INSIDER (I=0.95, C=0.70)
- Brogaard et al. (2021) — doi:10.1016/j.jfineco.2021.05.044 → BOT (I=0.60, C=0.80)
- Urquhart (2024) → INFLUENCER (I=0.70, C=0.50)
- Levin (2023), CryptoQuant → WHALE (I=0.85, C=0.80)
- Baur & Lucey (2021) — doi:10.1016/j.econlet.2021.109777 → MACRO (C=0.95)
