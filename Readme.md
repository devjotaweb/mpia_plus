# MPIA-PLUS
### Sistema de Auditoría de Decisiones en Mercados Cripto

> **No predice ganancias. Entiende quién influye en cada decisión.**

Para cada predicción, el sistema responde 5 preguntas:
1. ¿Cuál fue la probabilidad base?
2. ¿Qué actores la bajaron o subieron?
3. ¿Quién ganó con mi error?
4. ¿Mi predicción cambió el mercado?
5. ¿Debería haber operado? ¿Por qué sí o no?

---

## Assets soportados

`BTC` · `ETH` · `XRP` · `SOL`

---

## Arquitectura — 5 Capas

```
Capa 1  Ingesta          Obtiene precio, velas, orderbook, Fear & Greed
Capa 2  Detección        Identifica actores: Ballena, Insider, Bot, Influencer, Macro
Capa 3  Incentivos       Calcula I×C×D — ¿quién gana si fallo?
Capa 4  Predicción       Calcula P_final, robustez y Kelly Criterion
Capa 5  Auditoría        Registra trades, mide Brier Score, responde las 5 preguntas
```

Cada capa consume el output de la anterior. El pipeline completo corre automáticamente desde Capa 5.

---

## APIs

| Fuente | Datos | Registro |
|--------|-------|----------|
| Binance Public API | Precio, velas OHLCV, orderbook | No requerido |
| Alternative.me | Fear & Greed Index | No requerido |
| CoinGecko | Market cap, dominancia BTC | ⏳ Pendiente |
| Glassnode | Whale wallets, netflow exchanges | ⏳ Pendiente |
| LunarCrush | Sentimiento social | ⏳ Pendiente |

---

## Requisitos

- Python 3.13+
- pip

---

## Instalación

```bash
# 1. Clonar el repositorio
git clone https://github.com/tu-usuario/mpia_plus_cripto.git
cd mpia_plus_cripto

# 2. Crear entorno virtual
python -m venv .venv

# 3. Activar entorno virtual
# Windows:
.venv\Scripts\activate
# Mac/Linux:
source .venv/bin/activate

# 4. Instalar dependencias
pip install -r requirements.txt

# 5. Crear archivo de variables de entorno
cp .env.example .env
```

---

## Configuración

Editá el archivo `.env` con tus API keys cuando las tengas:

```env
# APIs sin registro — no necesitan key
# Binance y Alternative.me funcionan sin configuración

# APIs con registro (agregar cuando estén disponibles)
COINGECKO_KEY=
GLASSNODE_KEY=
LUNARCRUSH_KEY=
```

Las fuentes sin key se activan automáticamente. Las que tienen key se ignoran silenciosamente si el campo está vacío.

---

## Uso

El sistema se opera completamente desde Capa 5:

```bash
python src/capas/capa5_auditoria.py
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
    → el sistema corre C1→C2→C3→C4 automáticamente
    → ingresar: entry price, stop loss, take profit, monto, apalancamiento
    → trade queda guardado como OPEN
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
    → significativo con 10+ trades cerrados
```

---

## Estructura del proyecto

```
mpia_plus_cripto/
├── src/
│   ├── capas/
│   │   ├── capa1_ingesta.py       # Ingesta de datos — Binance + Alternative.me
│   │   ├── capa2_deteccion.py     # Detección de actores + ICD scores
│   │   ├── capa3_incentivos.py    # Mapa de incentivos — ¿quién gana si fallo?
│   │   ├── capa4_prediccion.py    # P_final, robustez, Kelly Criterion
│   │   └── capa5_auditoria.py     # CLI + auditoría + persistencia JSON
│   ├── __init__.py
├── data/
│   ├── trades/                    # Un JSON por trade (generado automáticamente)
│   ├── raw/                       # Snapshots de datos crudos por asset
│   └── mock/                      # Datos de prueba para desarrollo
├── docs/
│   └── capa5_documentacion.md     # Documentación detallada de Capa 5
├── logs/
│   └── capa1.log                  # Log de ingesta (generado automáticamente)
├── .env                           # Variables de entorno (no se sube a Git)
├── .env.example                   # Plantilla de variables de entorno
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Datos persistidos

Cada trade registrado genera un archivo JSON en `data/trades/`:

```json
{
  "trade_id": "a3f9c1b2",
  "asset": "BTC",
  "timestamp": "2026-03-10T15:29:45+00:00",
  "p_base": 0.523,
  "p_final": 0.441,
  "robustez": 0.136,
  "conflict_score": 0.864,
  "decision": "HOLD",
  "side": "BUY",
  "entry_price": 83400.0,
  "stop_loss": 81000.0,
  "take_profit": 88000.0,
  "risk_reward": 1.92,
  "outcome": "OPEN",
  "resultado_real": -1.0
}
```

---

## Métricas del sistema

| Métrica | Descripción | Cuándo es útil |
|---------|-------------|----------------|
| **Brier Score** | Calidad de las probabilidades (0=perfecto, 1=pésimo) | Con 5+ trades cerrados |
| **Accuracy por conflicto** | Compara resultados con conflicto bajo vs alto | Con 10+ trades cerrados |
| **Bias detector** | ¿El modelo es optimista o pesimista? | Con 10+ trades cerrados |

---

## Limitaciones v1

- Sin conexión a exchange — los niveles de entrada se ingresan manualmente
- Sin cierre automático por SL/TP — se registra manualmente en opción `[2]`
- Glassnode y LunarCrush pendientes — los campos `whale_wallets` y `social_sentiment` muestran `⏳`
- Sin interfaz gráfica — operación 100% por consola

---

## Roadmap

- [ ] Integrar Glassnode (whale wallets, netflow exchanges)
- [ ] Integrar LunarCrush (sentimiento social)
- [ ] Calibration Curve en `notebooks/reflexion_semanal.ipynb`
- [ ] Sharpe Ratio con historial suficiente
- [ ] Cierre automático por precio via WebSocket
- [ ] Migración a SQLite cuando el historial escale

---

## Conceptos clave

**ICD** — Incentivo × Capacidad × Detección. Score que mide la amenaza real de cada actor de mercado basado en literatura académica.

**P_base** — Probabilidad técnica calculada desde orderbook, momentum y Fear & Greed. Punto de partida antes de ajustes.

**P_final** — P_base ajustada por incentivos de mercado (Capa 3) y reflexividad de la orden (Capa 4).

**Robustez** — `1 - conflict_score`. Qué tan sólida es la señal frente a la presión de actores adversos.

**Reflexividad** — Riesgo de que tu propia orden sea visible en el mercado y genere reacción adversa.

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