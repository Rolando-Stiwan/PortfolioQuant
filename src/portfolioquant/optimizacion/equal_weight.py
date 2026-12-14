"""
equal_weight.py

Cartera 1/N: pesos iguales en todos los activos. Benchmark fijo, sin parametros
ni restricciones; se calcula una sola vez y es igual para los tres perfiles.
"""

import numpy as np
import pandas as pd

from portfolioquant.optimizacion.markowitz import _metricas, _preparar


def optimizar_equal_weight(mu_diario: pd.Series, Sigma_diaria: pd.DataFrame,
                            rf_anual: float) -> dict:
    """
    Devuelve pesos 1/N con su retorno, volatilidad, Sharpe y clase de riesgo (anuales).
    mu_diario / Sigma_diaria en base diaria, igual que el resto de optimizadores.
    """
    tickers, mu, S = _preparar(mu_diario, Sigma_diaria)
    n = len(tickers)
    return _metricas(np.full(n, 1.0 / n), mu, S, rf_anual, tickers)