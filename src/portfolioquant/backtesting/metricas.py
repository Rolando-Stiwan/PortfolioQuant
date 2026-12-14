"""
metricas.py

Metricas de rendimiento de una serie de retornos diarios simples de una cartera.
"""

import numpy as np
import pandas as pd

from portfolioquant.optimizacion.markowitz import clase_riesgo_srri

DIAS_ANUALES = 252


def metricas_rendimiento(retornos: pd.Series, rf_diaria: pd.Series,
                          rotacion_anual: float) -> dict:
    """
    retornos: retornos diarios simples de la cartera (fuera de muestra).
    rf_diaria: tasa libre de riesgo por dia (tasa anual / 252), indexada por fecha.
    """
    exceso = retornos - rf_diaria.reindex(retornos.index).ffill().fillna(0.0)
    valor = (1.0 + retornos).cumprod()
    anios = len(retornos) / DIAS_ANUALES
    volatilidad = float(retornos.std(ddof=1) * np.sqrt(DIAS_ANUALES))
    return {
        "retorno_anual": float(valor.iloc[-1] ** (1.0 / anios) - 1.0),
        "volatilidad": volatilidad,
        "sharpe": float(exceso.mean() / exceso.std(ddof=1) * np.sqrt(DIAS_ANUALES)),
        "max_drawdown": float((valor / valor.cummax() - 1.0).min()),
        "rotacion_anual": float(rotacion_anual),
        "clase_srri": clase_riesgo_srri(volatilidad),
    }