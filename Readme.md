# MPIA-PLUS
### Sistema de Auditoría de Decisiones en Mercados Cripto

> **No predice ganancias. Entiende quién influye en cada decisión.**

Para cada operación, el sistema responde 5 preguntas:

1. ¿Cuál fue la probabilidad base?
2. ¿Qué actores la bajaron o subieron?
3. ¿Quién ganó con mi error?
4. ¿Mi predicción cambió el mercado?
5. ¿Debería haber operado? ¿Por qué sí o no?

---

## Requisitos

- Python 3.13+
- 2 dependencias externas (`requests`, `python-dotenv`)
- Sin API keys — Binance y Alternative.me son públicas

---

## Instalación en 4 pasos

```bash
# 1. Clonar el repositorio
git clone https://github.com/devjotaweb/mpia_plus.git
cd mpia_plus

# 2. Crear entorno virtual
python -m venv .venv

# 3. Activar entorno virtual
# macOS / Linux:
source .venv/bin/activate
# Windows:
.venv\Scripts\activate

# 4. Instalar dependencias
pip install -r requirements.txt
```

No se necesita ningún archivo `.env` para correr. El sistema funciona sin configuración adicional.

---

## Uso

El sistema se opera desde la Capa 5:

```bash
python src/capas/capaCinco_auditor.py
```

```
═══════════════════════════════════════════════════════
  MPIA-PLUS — Sistema de Auditoría de Decisiones Cripto
═══════════════════════════════════════════════════════
  [1] Nuevo análisis + registrar trade
  [2] Cerrar trade abierto
  [3] Ver reporte del sistema
  [4] Salir
```

### Flujo típico

**Antes de operar:**
```
[1] → elegir asset → elegir dirección (UP/DOWN)
    → el sistema corre C1 → C2 → C3 → C4 automáticamente
    → ingresar: entry price, stop loss, take profit, monto, apalancamiento
    → trade queda guardado como OPEN en data/trades/
```

**Después de cerrar el trade:**
```
[2] → seleccionar el trade abierto
    → ingresar: exit price, WIN o LOSS
    → el sistema calcula PnL y responde las 5 preguntas MPIA
```

**Para ver el rendimiento del modelo:**
```
[3] → Brier Score + accuracy por nivel de conflicto + sesgo del modelo
    → útil con 10+ trades cerrados
```

---

## Assets soportados

`BTC` · `ETH` · `XRP` · `SOL`

---

## Arquitectura — 5 Capas

```
Capa 1  Ingesta       Precio, velas OHLCV, orderbook, Fear & Greed (Binance + Alternative.me)
Capa 2  Detección     Identifica actores: Ballena, Insider, Bot, Influencer, Macro
Capa 3  Incentivos    Calcula I×C×D — ¿quién gana si fallo?
Capa 4  Predicción    Calcula P_final, robustez y Kelly Criterion calibrado por activo
Capa 5  Auditoría     CLI + registro de trades + Brier Score + 5 preguntas MPIA
```

Cada capa consume el output de la anterior vía `to_dict()`. El pipeline completo corre automáticamente desde Capa 5.

---

## APIs

| Fuente             | Datos                            | Key requerida |
| ------------------ | -------------------------------- | ------------- |
| Binance Public API | Precio, velas OHLCV, orderbook   | No            |
| Alternative.me     | Fear & Greed Index               | No            |
| CoinGecko          | Market cap, dominancia BTC       | No (rate limit bajo) |
| Glassnode          | Whale wallets, netflow exchanges | ⏳ Pendiente  |
| LunarCrush         | Sentimiento social               | ⏳ Pendiente  |

---

## Estructura del proyecto

```
mpia_plus/
├── src/
│   └── capas/
│       ├── capaUno_ingesta_datos.py    # Ingesta — Binance + Alternative.me
│       ├── capaDos_detection.py        # Detección de actores + ICD scores
│       ├── capaTres_incentivos.py      # Mapa de incentivos
│       ├── capaCuatro_prediction.py    # P_final, robustez, Kelly
│       └── capaCinco_auditor.py        # CLI + auditoría + persistencia
├── scripts/
│   ├── backtest_p_base.py              # Backtest de P_base contra histórico
│   └── calibrate_kelly_b.py           # Calibra parámetro b por activo
├── data/
│   ├── trades/                         # Un JSON por trade (auto-generado)
│   ├── raw/                            # Snapshots de datos crudos por asset
│   └── kelly_b.json                    # b calibrado por activo (BTC/ETH/XRP/SOL)
├── modelo_mock/                        # Prototipo inicial — referencia
├── logs/
│   └── capa1.log                       # Log de ingesta (auto-generado)
├── requirements.txt
└── Readme.md
```

---

## Conceptos clave

**ICD** — Incentivo × Capacidad × Detección. Mide la amenaza real de cada actor de mercado basado en literatura académica. Responde: *¿quién gana si me equivoco?*

**P_base** — Probabilidad técnica calculada desde orderbook, momentum y Fear & Greed. Punto de partida antes de ajustes.

**P_final** — P_base ajustada por incentivos del mercado (Capa 3) y reflexividad de tu orden (Capa 4).

**Robustez** — `1 - conflict_score`. Qué tan sólida es la señal frente a la presión de actores adversos.

**Reflexividad** — Penalización por el peso de tu orden relativo al volumen del mercado. Si tu orden representa más del 1% del volumen 24h, el mercado puede leerte.

**Kelly calibrado** — El parámetro `b` se calibra por activo desde datos históricos reales. BTC y ETH tienen `b < 1` (bajadas más grandes que subidas en promedio). XRP tiene `b > 1` (asimetría de subida).

---

## Métricas del sistema

| Métrica                    | Descripción                                          | Cuándo es útil          |
| -------------------------- | ---------------------------------------------------- | ----------------------- |
| **Brier Score**            | Calidad de probabilidades (0 = perfecto, 1 = pésimo) | Con 5+ trades cerrados  |
| **Accuracy por conflicto** | Resultados con conflict_score bajo vs alto           | Con 10+ trades cerrados |
| **Bias detector**          | ¿El modelo es sistemáticamente optimista o pesimista? | Con 10+ trades cerrados |

---

## Limitaciones v1

- Entrada manual — sin conexión directa a exchange
- Cierre manual — SL/TP no se monitorean automáticamente
- Glassnode y LunarCrush no integrados — esos campos muestran `⏳`
- Sin tests automatizados — en desarrollo
- Sin interfaz gráfica — operación 100% por consola

---

## Roadmap

- [ ] Tests unitarios (Kelly, P_final, veto EVITAR de C3)
- [ ] Integrar Glassnode (whale wallets, netflow)
- [ ] Integrar LunarCrush (sentimiento social)
- [ ] Calibration Curve semanal
- [ ] Sharpe Ratio con historial suficiente (30+ trades)
- [ ] Cierre automático por precio vía WebSocket
- [ ] Evidence Layer — trazabilidad fuente + timestamp por dato
- [ ] Migración a SQLite cuando el historial escale

---

## Referencias académicas

- Baur & Lucey (2021) — *Cryptocurrency and Macroeconomic Hedges* · doi:10.1016/j.econlet.2021.109777
- Foley et al. (2023) — *Market Manipulation and Insider Trading in Crypto* · SSRN:4128375
- Brogaard et al. (2021) — *High-Frequency Trading and Market Quality* · doi:10.1016/j.jfineco.2021.05.044
- Levin (2023) — *Blockchain-based assets and the theory of the firm* · CryptoQuant Research
- Urquhart (2024) — *Cryptocurrency Manipulation and Coordinated Social Media* · ResearchGate

---

## Licencia

MIT