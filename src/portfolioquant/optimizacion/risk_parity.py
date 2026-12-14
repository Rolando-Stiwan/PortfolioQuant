"""
risk_parity.py

Risk Parity (contribucion igual al riesgo): cada activo aporta la misma fraccion
del riesgo total de la cartera. Solo largo y sin limites de concentracion.
Opcionalmente se exige el peso minimo en renta fija del perfil, lo que puede
alejar la solucion de la paridad exacta (se reporta cuanto). Usa scipy.optimize (SLSQP).
"""

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from portfolioquant.optimizacion.markowitz import PERFILES, _metricas, _preparar


def _contribuciones(w: np.ndarray, S: np.ndarray) -> np.ndarray:
    """Fraccion del riesgo total aportada por cada activo (suma 1)."""
    sigma_w = S @ w
    return w * sigma_w / (w @ sigma_w)


def optimizar_risk_parity(mu_diario: pd.Series, Sigma_diaria: pd.DataFrame,
                           perfil: str, rf_anual: float, ticker_renta_fija: str,
                           aplicar_min_renta_fija: bool = True) -> dict:
    """
    Minimiza la distancia entre la contribucion al riesgo de cada activo y 1/N,
    con suma de pesos = 1, pesos >= 0 y, opcionalmente, peso en renta fija >=
    minimo del perfil.

    Devuelve las metricas de la cartera mas:
    - contribuciones_riesgo: fraccion del riesgo aportada por cada activo
    - desviacion_max_contribucion: maxima distancia a 1/N (0 = paridad exacta)
    - min_renta_fija_aplicado y convergio.
    """
    if perfil not in PERFILES:
        raise ValueError(f"Perfil no valido: {perfil}. Opciones: {list(PERFILES)}")
    tickers, mu, S = _preparar(mu_diario, Sigma_diaria)
    if ticker_renta_fija not in tickers:
        raise ValueError(f"No se encontro {ticker_renta_fija} en el universo de activos")

    n = len(tickers)
    idx_rf = tickers.index(ticker_renta_fija)
    min_rf = PERFILES[perfil].min_renta_fija if aplicar_min_renta_fija else 0.0

    cotas = [(0.0, 1.0)] * n
    cotas[idx_rf] = (min_rf, 1.0)

    # Punto de partida: pesos inversos a la volatilidad, respetando el minimo en renta fija
    w0 = 1.0 / np.sqrt(np.diag(S))
    w0 = w0 / w0.sum()
    if w0[idx_rf] < min_rf:
        resto = np.delete(w0, idx_rf)
        w0 = np.insert(resto / resto.sum() * (1.0 - min_rf), idx_rf, min_rf)

    resultado = minimize(
        lambda w: float(np.sum((_contribuciones(w, S) - 1.0 / n) ** 2)),
        w0,
        method="SLSQP",
        bounds=cotas,
        constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1.0}],
        options={"ftol": 1e-14, "maxiter": 2000},
    )

    w = np.clip(resultado.x, 0.0, None)
    w = w / w.sum()
    contribuciones = _contribuciones(w, S)

    salida = _metricas(w, mu, S, rf_anual, tickers)
    salida["contribuciones_riesgo"] = pd.Series(contribuciones, index=tickers)
    salida["desviacion_max_contribucion"] = float(np.max(np.abs(contribuciones - 1.0 / n)))
    salida["min_renta_fija_aplicado"] = min_rf
    salida["convergio"] = bool(resultado.success)
    return salida