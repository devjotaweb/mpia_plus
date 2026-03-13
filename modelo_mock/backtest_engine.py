# Copiar TODO esto en: backtest_engine.py

import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, List, Tuple

class BacktestEngine:
    """Motor de backtest walk-forward"""
    
    def __init__(self, capital_inicial=10000, comisión=0.001):
        self.capital_inicial = capital_inicial
        self.comisión = comisión
        self.trades = []
        self.equity_curve = []
        
    def cargar_datos(self, datos: Dict[str, pd.DataFrame]) -> None:
        """Carga datos históricos por activo"""
        self.datos = datos
        self.fechas = datos['bitcoin']['date'].values
        
    def run_backtest(self, predicciones: List[Tuple[datetime, float, float]]) -> Dict:
        """Corre backtest con predicciones"""
        
        equity = self.capital_inicial
        positions = 0
        
        trades_ejecutados = []
        equity_history = []
        
        for i, (fecha, P_pred, confianza) in enumerate(predicciones):
            
            # Busca precio en esa fecha
            try:
                idx = self.datos['bitcoin'][self.datos['bitcoin']['date'] == fecha].index[0]
                precio_real = self.datos['bitcoin'].loc[idx, 'price']
            except:
                continue
            
            # DECISIÓN: Comprar si P_pred > 0.55 y confianza > 0.6
            if P_pred > 0.55 and confianza > 0.6 and positions == 0:
                cantidad = (equity * 0.95) / precio_real
                costo = cantidad * precio_real * (1 + self.comisión)
                
                positions = cantidad
                equity -= costo
                
                trades_ejecutados.append({
                    'fecha': fecha,
                    'tipo': 'BUY',
                    'precio': precio_real,
                })
            
            # VENTA: Si P_pred < 0.45
            elif P_pred < 0.45 and positions > 0:
                valor = positions * precio_real * (1 - self.comisión)
                equity += valor
                
                trades_ejecutados.append({
                    'fecha': fecha,
                    'tipo': 'SELL',
                    'precio': precio_real,
                })
                
                positions = 0
            
            # Registrar equity diario
            equity_actual = equity + (positions * precio_real if positions > 0 else 0)
            equity_history.append({'fecha': fecha, 'equity': equity_actual})
        
        # Cerrar posiciones
        if positions > 0:
            precio_final = self.datos['bitcoin'].iloc[-1]['price']
            equity += positions * precio_final * (1 - self.comisión)
        
        # Calcular métricas
        retorno = (equity - self.capital_inicial) / self.capital_inicial
        
        df_equity = pd.DataFrame(equity_history)
        if len(df_equity) > 1:
            returns_diarios = df_equity['equity'].pct_change().dropna()
            sharpe = (returns_diarios.mean() / returns_diarios.std()) * np.sqrt(252) if returns_diarios.std() > 0 else 0
            max_dd = (df_equity['equity'].min() - self.capital_inicial) / self.capital_inicial
        else:
            sharpe = 0
            max_dd = 0
        
        return {
            'capital_final': equity,
            'retorno_pct': retorno * 100,
            'sharpe_ratio': sharpe,
            'max_drawdown': max_dd * 100,
            'num_trades': len(trades_ejecutados),
            'trades': trades_ejecutados,
            'equity_history': df_equity
        }