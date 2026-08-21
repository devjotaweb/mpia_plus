"""
MPIA-PLUS: Capa 1 — Ingesta de Datos REAL
==========================================
Arquitectura evolutiva: agregá nuevas APIs sin romper nada.

APIs activas:
  ✓ Binance        — precio, velas OHLCV, orderbook (sin registro)
  ✓ Alternative.me — Fear & Greed Index (sin registro)
  ⏳ CoinGecko     — volumen, market cap (agregar COINGECKO_KEY en .env)
  ⏳ Glassnode     — on-chain, whale wallets (agregar GLASSNODE_KEY en .env)
  ⏳ LunarCrush    — sentimiento social (agregar LUNARCRUSH_KEY en .env)

Uso:
  python src/capas/capa1_ingesta.py
"""

import os
import json
import time
import logging
import requests
from abc import ABC, abstractmethod
from datetime import datetime
from dotenv import load_dotenv
from pathlib import Path
load_dotenv(dotenv_path=Path("C:/dev/secrets/mpia_keys.txt"))

load_dotenv()

# ─── Logger ──────────────────────────────────────────────────────────────────
"""
-Filtra solo lo relevante (INFO).
-Le pone fecha y nombre a cada nota.
-Lo muestra en pantalla y lo guarda en un archivo.
-Identifica que estos reportes vienen específicamente de la sección de "capaUno".
"""
BASE_DIR = Path(__file__).resolve().parent.parent.parent

if BASE_DIR.name == "src":
    BASE_DIR = BASE_DIR.parent

DATA_RAW_DIR = BASE_DIR / "data" / "raw"
LOGS_DIR = BASE_DIR / "logs"

LOGS_DIR.mkdir(parents=True, exist_ok=True)
DATA_RAW_DIR.mkdir(parents=True, exist_ok=True)

# ← Agregá esta línea temporalmente para verificar
print(f"[DEBUG] ROOT: {BASE_DIR}")
print(f"[DEBUG] DATA: {DATA_RAW_DIR}")
print(f"[DEBUG] LOGS: {LOGS_DIR}")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOGS_DIR / "capa1.log", encoding="utf-8"),
    ]
)

log = logging.getLogger("capa1_ingesta")

# ─── Assets/Activos ───────────────────────────────────────────────────────

ASSETS = {
    "BTC": {"binance_symbol": "BTCUSDT", "coingecko_id": "bitcoin"},
    "ETH": {"binance_symbol": "ETHUSDT", "coingecko_id": "ethereum"},
    "XRP": {"binance_symbol": "XRPUSDT", "coingecko_id": "ripple"},
    "SOL": {"binance_symbol": "SOLUSDT", "coingecko_id": "solana"},
}

# ─── Base — el "enchufe" ────────────────────────────────────────────

class BaseDataSource(ABC):
    """
    Clase base para todas las fuentes de datos.
    Para agregar una nueva API: heredá esta clase e implementá fetch().
    """
    name: str = "base"
    requires_key: bool = False
    key_env_var: str = ""

    def __init__(self):
        self.enabled = self._check_enabled()
        if not self.enabled:
            log.warning(f"[{self.name}] Deshabilitado — falta {self.key_env_var} en .env")

    def _check_enabled(self) -> bool:
        if not self.requires_key:
            return True
        return bool(os.getenv(self.key_env_var))

    def _get(self, url: str, params: dict = None, headers: dict = None, retries: int = 3):
        """GET con reintentos automáticos y manejo de errores."""
        for attempt in range(1, retries + 1):
            try:
                resp = requests.get(url, params=params, headers=headers, timeout=10)
                resp.raise_for_status()
                return resp.json()
            except requests.exceptions.HTTPError as e:
                log.error(f"[{self.name}] HTTP {resp.status_code}: {e}")
                if resp.status_code in (429, 418):
                    wait = 10 * attempt
                    log.warning(f"[{self.name}] Rate limit — esperando {wait}s...")
                    time.sleep(wait)
                else:
                    return None
            except requests.exceptions.ConnectionError:
                log.error(f"[{self.name}] Sin conexión (intento {attempt}/{retries})")
                time.sleep(3)
            except Exception as e:
                log.error(f"[{self.name}] Error inesperado: {e}")
                return None
        return None

    @abstractmethod
    def fetch(self, asset: str) -> dict:
        """Retorna dict con datos normalizados. {} si falla."""
        pass


# ─── Fuente 1: Binance (sin registro) ────────────────────────────────────────

class BinanceSource(BaseDataSource):
    """
    Binance Public API — sin API key.
    Datos: precio actual, velas OHLCV 4h (últimas 24), orderbook top 20.
    Docs: https://binance-docs.github.io/apidocs/spot/en/
    """
    name = "Binance"
    BASE = "https://api.binance.com/api/v3"

    def fetch(self, asset: str) -> dict:
        symbol = ASSETS[asset]["binance_symbol"]
        log.info(f"[Binance] Fetching {symbol}...")

        ticker = self._get(f"{self.BASE}/ticker/24hr", params={"symbol": symbol})
        if not ticker:
            return {}

        klines = self._get(f"{self.BASE}/klines", params={
            "symbol": symbol, "interval": "4h", "limit": 24
        })

        orderbook = self._get(f"{self.BASE}/depth", params={
            "symbol": symbol, "limit": 20
        })

        candles = []
        if klines:
            for k in klines:
                candles.append({
                    "timestamp": datetime.utcfromtimestamp(k[0] / 1000).isoformat(),
                    "open":  float(k[1]),
                    "high":  float(k[2]),
                    "low":   float(k[3]),
                    "close": float(k[4]),
                    "volume": float(k[5]),
                })

        bids, asks = [], []
        bid_ask_ratio = 1.0
        spread = 0.0
        if orderbook:
            bids = [(float(p), float(q)) for p, q in orderbook.get("bids", [])[:20]]
            asks = [(float(p), float(q)) for p, q in orderbook.get("asks", [])[:20]]
            if bids and asks:
                spread = asks[0][0] - bids[0][0]
                total_bids = sum(q for _, q in bids[:10])
                total_asks = sum(q for _, q in asks[:10])
                bid_ask_ratio = round(total_bids / (total_asks + 1e-9), 4)

        result = {
            "source":           "binance",
            "asset":            asset,
            "timestamp":        datetime.utcnow().isoformat(),
            "last_price":       float(ticker.get("lastPrice", 0)),
            "price_change_24h": float(ticker.get("priceChangePercent", 0)),
            "volume_24h":       float(ticker.get("volume", 0)),
            "quote_volume_24h": float(ticker.get("quoteVolume", 0)),
            "high_24h":         float(ticker.get("highPrice", 0)),
            "low_24h":          float(ticker.get("lowPrice", 0)),
            "trades_24h":       int(ticker.get("count", 0)),
            "candles_1h":       candles,
            "orderbook": {
                "bids":          bids,
                "asks":          asks,
                "spread":        round(spread, 6),
                "bid_ask_ratio": bid_ask_ratio,
            },
        }

        log.info(f"[Binance] {asset} — ${result['last_price']:,.4f} | {result['price_change_24h']:+.2f}%")
        return result


# ─── Fuente 2: Alternative.me (sin registro) ─────────────────────────────────

class AlternativeMeSource(BaseDataSource):
    """
    Alternative.me Fear & Greed Index — sin API key.
    Datos: índice 0-100, clasificación textual, histórico 30 días.
    Docs: https://alternative.me/crypto/fear-and-greed-index/
    """
    name = "AlternativeMe"
    URL = "https://api.alternative.me/fng/"

    def fetch(self, asset: str = None) -> dict:
        log.info("[AlternativeMe] Fetching Fear & Greed Index...")

        data = self._get(self.URL, params={"limit": 30, "format": "json"})
        if not data or "data" not in data:
            return {}

        latest = data["data"][0]
        history = [
            {
                "timestamp": datetime.utcfromtimestamp(int(d["timestamp"])).isoformat(),
                "value":     int(d["value"]),
                "label":     d["value_classification"],
            }
            for d in data["data"]
        ]

        result = {
            "source":           "alternative.me",
            "timestamp":        datetime.utcnow().isoformat(),
            "fear_greed_value": int(latest["value"]),
            "fear_greed_label": latest["value_classification"],
            "history_30d":      history,
        }

        log.info(f"[AlternativeMe] {result['fear_greed_value']}/100 ({result['fear_greed_label']})")
        return result


# ─── Fuentes 3: Coingecko ────────────────────────────

class CoinGeckoSource(BaseDataSource):
    """
    ⏳ Sumará: market cap global, dominancia BTC, volumen por exchange, ranking de asset.
    """
    name = "CoinGecko"
    requires_key = True
    key_env_var = "COINGECKO_KEY"
    BASE = "https://api.coingecko.com/api/v3"

    def fetch(self, asset: str) -> dict:
        if not self.enabled:
            return {"source": "coingecko", "status": "disabled"}
        
        key = os.getenv(self.key_env_var)
        headers = {"x-cg-pro-api-key": key}
        cg_id = ASSETS[asset]["coingecko_id"]

        log.info(f"[Coingecko] Fetching {asset} ({cg_id})...")

        # 1. Datos globales del mercado como dominancia de BTC, market cap total
        global_data = self._get (f"{self.BASE}/global", headers=headers)

        # 2. Datos del asset especifíco
        asset_data = self._get(f"{self.BASE}/coins/{cg_id}",
                               params={
                                   "localization": "false",
                                   "tickers": "false",
                                   "market_data": "true",
                                   "community_data": "false",
                                   "developer_data": "false",
                               },
                               headers=headers
                    
        )
        
        if not global_data or not asset_data:
            log.warning(f"[Coingecko] Sin datos para {asset}")
            return {}
        
        gd = global_data.get("data",{})
        md = asset_data.get("market_data",{})

        result = {
            "source":              "coingecko",
            "asset":               asset,
            "timestamp":           datetime.utcnow().isoformat(),
            # Global
            "btc_dominance":       round(gd.get("market_cap_percentage", {}).get("btc", 0), 2),
            "eth_dominance":       round(gd.get("market_cap_percentage", {}).get("eth", 0), 2),
            "total_market_cap_usd": gd.get("total_market_cap", {}).get("usd", 0),
            "total_volume_usd":    gd.get("total_volume", {}).get("usd", 0),
            "active_cryptos":      gd.get("active_cryptocurrencies", 0),
            # Asset específico
            "market_cap_usd":      md.get("market_cap", {}).get("usd", 0),
            "market_cap_rank":     asset_data.get("market_cap_rank", 0),
            "price_usd":           md.get("current_price", {}).get("usd", 0),
            "ath_usd":             md.get("ath", {}).get("usd", 0),
            "ath_change_pct":      md.get("ath_change_percentage", {}).get("usd", 0),
            "circulating_supply":  md.get("circulating_supply", 0),
            "total_supply":        md.get("total_supply", 0),
        }

        log.info(
            f"[Coingecko {asset} - Market Cap: ${result['market_cap_usd']:,.0f}]"
            f"BTC dominance: {result['btc_dominance']}%"
        )
        return result

# ─── Fuente 4: FRED (FRED_KEY) ───────────────────────────────────────────────
 
class FREDSource(BaseDataSource):
    """
    Federal Reserve Economic Data (FRED)
    Datos: DXY (índice dólar), SP500, Fed Funds Rate.
    Estos son los factores macro que más correlacionan con cripto.
    Docs: https://fred.stlouisfed.org/docs/api/fred/
 
    Series usadas:
      DTWEXBGS → DXY (Trade Weighted U.S. Dollar Index)
      SP500     → S&P 500 Index
      FEDFUNDS  → Federal Funds Effective Rate
    """
    name        = "FRED"
    requires_key = True
    key_env_var  = "FRED_KEY"
    BASE         = "https://api.stlouisfed.org/fred/series/observations"
 
    # Series FRED relevantes para cripto
    SERIES = {
        "dxy":      "DTWEXBGS",  # Dollar Index — correlación inversa con BTC
        "sp500":    "SP500",     # S&P 500 — correlación positiva con cripto
        "fed_rate": "FEDFUNDS",  # Fed Funds Rate — presión macro
    }
 
    def fetch(self, asset: str = None) -> dict: #the fetch function ignores the parameters asset, analiyzes macroeconomic with FED
        """
        FRED es global — asset se ignora.
        Retorna últimos valores de cada serie macro.
        """
        if not self.enabled:
            return {"source": "fred", "status": "disabled"}
 
        key    = os.getenv(self.key_env_var)
        log.info("[FRED] Fetching macro indicators...")
 
        result = {
            "source":    "fred",
            "timestamp": datetime.utcnow().isoformat(),
        }
 
        for name, series_id in self.SERIES.items():
            data = self._get(self.BASE, params={
                "series_id":       series_id,
                "api_key":         key,
                "file_type":       "json",
                "sort_order":      "desc",
                "limit":           5,          # últimas 5 observaciones
                "observation_start": "2020-01-01",
            })
 
            if not data or "observations" not in data:
                log.warning(f"[FRED] Sin datos para {series_id}")
                result[name]          = None
                result[f"{name}_date"] = None
                continue
 
            # Filtrar valores válidos (FRED usa "." para datos faltantes)
            obs_valid = [
                o for o in data["observations"]
                if o.get("value", ".") != "."
            ]
 
            if obs_valid:
                latest = obs_valid[0]
                result[name]           = float(latest["value"])
                result[f"{name}_date"] = latest["date"]
            else:
                result[name]           = None
                result[f"{name}_date"] = None
 
        log.info(
            f"[FRED] DXY={result.get('dxy')} | "
            f"SP500={result.get('sp500')} | "
            f"FedRate={result.get('fed_rate')}%"
        )
        return result

#------------------PENDIENTES-------------NO HAY PLATA----------------
class GlassnodeSource(BaseDataSource):
    """
    ⏳ Registrate en glassnode.com → agrega GLASSNODE_KEY en .env
    Sumará: netflow exchanges, whale wallets activas, active addresses.
    Esto completa los campos None del summary (whale_wallets, netflow).
    """
    name = "Glassnode"
    requires_key = True
    key_env_var = "GLASSNODE_KEY"

    def fetch(self, asset: str) -> dict:
        if not self.enabled:
            return {"source": "glassnode", "status": "disabled"}
        # TODO: implementar con key
        return {}


class LunarCrushSource(BaseDataSource):
    """
    ⏳ Registrate en lunarcrush.com → agrega LUNARCRUSH_KEY en .env
    Sumará: sentiment score, menciones, influencers activos por asset.
    """
    name = "LunarCrush"
    requires_key = True
    key_env_var = "LUNARCRUSH_KEY"

    def fetch(self, asset: str) -> dict:
        if not self.enabled:
            return {"source": "lunarcrush", "status": "disabled"}
        # TODO: implementar con key
        return {}


# ─── Pipeline Orquestador ─────────────────────────────────────────────────────

class IngestaPipeline:
    """
    Orquesta todas las fuentes disponibles.
    Fuentes sin key se omiten silenciosamente.
    Para sumar una nueva API: instanciala y agregala a self.sources.
    """
    GLOBAL_SOURCES = {"alternative_me", "fred"}

    def __init__(self):
        self.sources = {
            "binance":        BinanceSource(),
            "alternative_me": AlternativeMeSource(),
            "coingecko":      CoinGeckoSource(),
            "fred":           FREDSource(),
            "glassnode":      GlassnodeSource(),
            "lunarcrush":     LunarCrushSource(),
        }
        active = [n for n, s in self.sources.items() if s.enabled]
        log.info(f"Pipeline iniciado — fuentes activas: {active}")

    def fetch_all(self, asset: str) -> dict:
        """Fetch completo para un asset. Combina todas las fuentes activas."""
        asset = asset.upper()
        if asset not in ASSETS:
            raise ValueError(f"Asset no soportado: {asset}. Opciones: {list(ASSETS.keys())}")

        log.info(f"{'='*50}")
        log.info(f"Iniciando ingesta: {asset}")

        raw = {}#guarda los datos obtenidos de las APIs
        for name, source in self.sources.items():
            if not source.enabled:
                continue
            raw[name] = source.fetch() if name == "alternative_me" else source.fetch(asset)

        summary = self._build_summary(asset, raw)
        summary["raw"] = raw
        return summary

    def _build_summary(self, asset: str, raw: dict) -> dict:#ordena los datos, si alguno viene none le pone por defecto "0"
        """Unifica fuentes en un dict limpio — input directo para Capa 2."""
        binance = raw.get("binance", {})
        fg = raw.get("alternative_me", {})

        candles = binance.get("candles_1h", [])
        avg_volume = sum(c["volume"] for c in candles) / len(candles) if candles else 0

        return {
            "asset":                asset,
            "fetched_at":           datetime.utcnow().isoformat(),
            # ── Precio (Binance) ──────────────────────────────
            "last_price":           binance.get("last_price", 0),
            "price_change_24h_pct": binance.get("price_change_24h", 0),
            "high_24h":             binance.get("high_24h", 0),
            "low_24h":              binance.get("low_24h", 0),
            "volume_24h":           binance.get("volume_24h", 0),
            "trades_24h":           binance.get("trades_24h", 0),
            "avg_volume_1h":        round(avg_volume, 4),
            # ── Orderbook (Binance) ───────────────────────────
            "bid_ask_ratio":        binance.get("orderbook", {}).get("bid_ask_ratio", 1.0),
            "spread":               binance.get("orderbook", {}).get("spread", 0),
            # ── Macro (Alternative.me) ────────────────────────
            "fear_greed":           fg.get("fear_greed_value", 50),
            "fear_greed_label":     fg.get("fear_greed_label", "Neutral"),
            # ── On-chain (⏳ Glassnode) ───────────────────────
            "whale_wallets_active": None,
            "exchange_netflow":     None,
            "large_txs_24h":        None,
            # ── Social (⏳ LunarCrush) ────────────────────────
            "social_sentiment":     None,
            "social_coordinated":   None,
        }
    ##======CRITICO##====RUTAA
    def save_raw(self, asset: str, data: dict) -> str:
        """Guarda snapshot JSON para debugging y reproducibilidad."""
        raw_dir = Path(__file__).resolve().parent.parent.parent / "data" / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        path = raw_dir / f"{asset}_{ts}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False, default=str)
        log.info(f"Snapshot guardado: {path}")
        return str(path)

    def print_summary(self, s: dict):
        print(f"\n{'='*55}")
        print(f"  MPIA-PLUS | CAPA 1 — {s['asset']} | {s['fetched_at'][:19]}")
        print(f"{'='*55}")
        print(f"  Precio:        ${s['last_price']:>14,.4f}")
        print(f"  Cambio 24h:    {s['price_change_24h_pct']:>+13.2f}%")
        print(f"  High/Low:      ${s['high_24h']:,.4f} / ${s['low_24h']:,.4f}")
        print(f"  Volumen 24h:   {s['volume_24h']:>14,.2f}")
        print(f"  Trades 24h:    {s['trades_24h']:>14,}")
        print(f"  Bid/Ask ratio: {s['bid_ask_ratio']:>14.4f}")
        print(f"  Spread:        {s['spread']:>14.6f}")
        print(f"  Fear & Greed:  {s['fear_greed']:>6}/100  ({s['fear_greed_label']})")
        print(f"  Whale wallets: {'⏳ Glassnode':>20}")
        print(f"  Netflow:       {'⏳ Glassnode':>20}")
        print(f"  Sentiment:     {'⏳ LunarCrush':>20}")
        print(f"{'='*55}\n")


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    pipeline = IngestaPipeline()

    for asset in ["BTC", "ETH", "XRP", "SOL"]:
        data = pipeline.fetch_all(asset)
        pipeline.print_summary(data)
        pipeline.save_raw(asset, data)
        time.sleep(0.5)  # Respetar rate limit de Binance