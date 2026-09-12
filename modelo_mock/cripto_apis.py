# Copiar TODO esto en un archivo llamado: cripto_apis.py

import requests
import pandas as pd
from datetime import datetime, timedelta
import json

class CryptoAPIs:
    """Conecta APIs reales sin auth (CoinGecko, FRED, Binance)"""
    
    def __init__(self):
        self.coingecko_url = "https://api.coingecko.com/api/v3"
        self.fred_url = "https://api.stlouisfed.org/fred"
        
    def obtener_precio_cripto(self, activos=['bitcoin', 'ethereum'], dias=365):
        """CoinGecko: precio histórico + volumen"""
        datos = {}
        
        for activo in activos:
            try:
                url = f"{self.coingecko_url}/coins/{activo}/market_chart"
                params = {
                    'vs_currency': 'usd',
                    'days': dias,
                    'interval': 'daily'
                }
                
                response = requests.get(url, params=params, timeout=10)
                data = response.json()
                
                df = pd.DataFrame({
                    'date': pd.to_datetime([d[0] for d in data['prices']], unit='ms'),
                    'price': [d[1] for d in data['prices']],
                    'volume': [d[1] for d in data['volumes']]
                })
                
                datos[activo] = df
                print(f"✓ {activo}: {len(df)} días descargados")
                
            except Exception as e:
                print(f"✗ {activo}: {e}")
        
        return datos
    
    def obtener_macro(self, fred_key):
        """FRED: S&P500, NASDAQ, Fed Rate, CPI, Unemployment"""
        
        series_ids = {
            'sp500': 'SP500',
            'fed_rate': 'DFEDTARU',
            'cpi': 'CPIAUCSL',
            'unemployment': 'UNRATE',
        }
        
        macro = {}
        
        for nombre, serie_id in series_ids.items():
            try:
                url = f"{self.fred_url}/series/{serie_id}/observations"
                params = {
                    'api_key': fred_key,
                    'file_type': 'json',
                    'limit': 365
                }
                
                response = requests.get(url, params=params, timeout=10)
                data = response.json()
                
                observations = data.get('observations', [])
                df = pd.DataFrame({
                    'date': pd.to_datetime([o['date'] for o in observations]),
                    'value': [float(o['value']) if o['value'] != '.' else None 
                             for o in observations]
                })
                
                macro[nombre] = df.dropna()
                print(f"✓ {nombre}: {len(df)} observaciones")
                
            except Exception as e:
                print(f"✗ {nombre}: {e}")
        
        return macro
    
    def obtener_order_book_binance(self, symbol='BTCUSDT', limit=5):
        """Binance: order book real-time"""
        
        url = "https://api.binance.com/api/v3/depth"
        params = {'symbol': symbol, 'limit': limit}
        
        try:
            response = requests.get(url, params=params, timeout=5)
            data = response.json()
            
            bids = pd.DataFrame(data['bids'], columns=['price', 'quantity']).astype(float)
            asks = pd.DataFrame(data['asks'], columns=['price', 'quantity']).astype(float)
            
            spread = (float(asks.iloc[0]['price']) - float(bids.iloc[0]['price'])) / float(bids.iloc[0]['price'])
            
            print(f"✓ {symbol} order book: spread={spread*100:.3f}%")
            
            return {'bids': bids, 'asks': asks, 'spread': spread}
            
        except Exception as e:
            print(f"✗ Order book: {e}")
            return None

# ===== SCRIPT PRINCIPAL =====
if __name__ == '__main__':
    print("=" * 60)
    print("DESCARGANDO DATOS REALES")
    print("=" * 60)
    
    api = CryptoAPIs()
    
    # 1. Cripto precio/volumen (SIN auth)
    print("\n[1] Descargando precios cripto (CoinGecko)...")
    cripto_datos = api.obtener_precio_cripto(
        activos=['bitcoin', 'ethereum'],
        dias=90  # Últimos 90 días para demo rápida
    )
    
    # 2. Macroeconomía (CON FRED KEY)
    print("\n[2] Descargando macro (FRED)...")
    fred_key = input("\nPega tu FRED API key (o escribe 'demo' para mock): ").strip()
    
    if fred_key != 'demo':
        macro_datos = api.obtener_macro(fred_key)
    else:
        print("⚠ Usando datos mock para demo")
        macro_datos = None
    
    # 3. Order book Binance
    print("\n[3] Obteniendo order book Binance (real-time)...")
    ob = api.obtener_order_book_binance('BTCUSDT')
    
    print("\n✓ Datos listos para backtesting")