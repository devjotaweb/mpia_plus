# Copiar TODO esto en: pipeline_integrado.py

from src.cripto_apis import CryptoAPIs
from src.backtest_engine import BacktestEngine
import pandas as pd
import numpy as np

class PipelineIntegrado:
    """A+B+E: APIs → Backtest → Dashboard"""
    
    def __init__(self, fred_key=None):
        self.api = CryptoAPIs()
        self.fred_key = fred_key
        self.backtest = BacktestEngine()
        
    def paso1_descargar_datos(self):
        """OPCIÓN A: Descarga APIs reales"""
        print("\n[Paso 1] Descargando datos (API)...")
        
        self.cripto_datos = self.api.obtener_precio_cripto(
            ['bitcoin', 'ethereum'], dias=90
        )
        
        if self.fred_key and self.fred_key != 'demo':
            self.macro_datos = self.api.obtener_macro(self.fred_key)
        else:
            print("⚠ Usando macro mock")
            self.macro_datos = None
        
        print("✓ Datos descargados")
    
    def paso2_generar_predicciones(self):
        """SIMULACIÓN: Genera predicciones"""
        print("\n[Paso 2] Generando predicciones...")
        #¡¡¡¡Prueba¡¡¡¡
        if 'bitcoin' not in self.cripto_datos:
            print("✗ CoinGecko falló. Reintentando...")
        self.cripto_datos = self.api.obtener_precio_cripto(['bitcoin', 'ethereum'], dias=30)
        if not self.cripto_datos:  # ✅ Genera datos mock si vacío
            print("⚠ CoinGecko falló, usando mock...")
        self.cripto_datos = {
            'bitcoin': pd.DataFrame({
                'date': pd.date_range('2024-12-01', periods=30),
                'price': np.linspace(42000, 43000, 30),
                'volume': [25000000000]*30
            }),
            'ethereum': pd.DataFrame({
                'date': pd.date_range('2024-12-01', periods=30),
                'price': np.linspace(2300, 2400, 30),
                'volume': [10000000000]*30
            })
        }
        #¡¡¡Culmina¡¡
        # Predicción simple: si precio subió hoy, predice que sigue subiendo
        df_btc = self.cripto_datos['bitcoin']
        
        predicciones = []
        for i in range(len(df_btc)):
            fecha = df_btc.iloc[i]['date']
            
            if i == 0:
                cambio = 0
            else:
                cambio = (df_btc.iloc[i]['price'] - df_btc.iloc[i-1]['price']) / df_btc.iloc[i-1]['price']
            
            # Predicción simple: si subió, espera que siga subiendo
            P_pred = 0.5 + cambio * 2  # Clamp a 0-1
            P_pred = max(0, min(1, P_pred))
            
            confianza = 0.65  # Confianza media por ahora
            
            predicciones.append((fecha, P_pred, confianza))
        
        self.predicciones = predicciones
        print(f"✓ {len(predicciones)} predicciones generadas")
    
    def paso3_backtest(self):
        """OPCIÓN B: Backtest histórico"""
        print("\n[Paso 3] Backtest walk-forward...")
        
        self.backtest.cargar_datos(self.cripto_datos)
        self.backtest_resultados = self.backtest.run_backtest(self.predicciones)
        
        print(f"✓ Capital final: ${self.backtest_resultados['capital_final']:,.0f}")
        print(f"✓ Retorno: {self.backtest_resultados['retorno_pct']:.2f}%")
    
    def run_completo(self):
        """Ejecuta A+B en secuencia"""
        self.paso1_descargar_datos()
        
        if not self.cripto_datos or len(self.cripto_datos) == 0:
            print("✗ Error: No hay datos de cripto. Chequeando...")
            return None

        self.paso2_generar_predicciones()
        #self.paso2_generar_predicciones()
        self.paso3_backtest()
        
        return {
            'datos': self.cripto_datos,
            'predicciones': self.predicciones,
            'backtest': self.backtest_resultados
        }

# ===== EJECUTAR ===== semana 1 de pruebas
if __name__ == '__main__':
    print("=" * 70)
    print("MPIA-PLUS: A+B INTEGRADO")
    print("=" * 70)
    
    fred_key = "1c775d3fcb7da39b7834d418a46d09ec"
    
    pipeline = PipelineIntegrado(fred_key=fred_key)
    
    # Genera datos mock (simulación realista)
    pipeline.cripto_datos = {
        'bitcoin': pd.DataFrame({
            'date': pd.date_range('2024-11-01', periods=90),
            'price': 42000 + np.cumsum(np.random.randn(90)*300),
            'volume': np.random.uniform(20e9, 35e9, 90)
        }),
        'ethereum': pd.DataFrame({
            'date': pd.date_range('2024-11-01', periods=90),
            'price': 2300 + np.cumsum(np.random.randn(90)*50),
            'volume': np.random.uniform(10e9, 18e9, 90)
        })
    }
    
    print("✓ Datos mock cargados (90 días)")
    
    pipeline.paso2_generar_predicciones()
    pipeline.paso3_backtest()
    
    resultados = {'backtest': pipeline.backtest_resultados}
    
    print("\n" + "=" * 70)
    print("RESUMEN FINAL")
    print("=" * 70)
    print(f"Capital: ${pipeline.backtest.capital_inicial:,.0f} → ${resultados['backtest']['capital_final']:,.0f}")
    print(f"Retorno: {resultados['backtest']['retorno_pct']:.2f}%")
    print(f"Sharpe: {resultados['backtest']['sharpe_ratio']:.2f} | Max DD: {resultados['backtest']['max_drawdown']:.2f}%")
    print(f"Trades: {resultados['backtest']['num_trades']}")
    print("=" * 70)