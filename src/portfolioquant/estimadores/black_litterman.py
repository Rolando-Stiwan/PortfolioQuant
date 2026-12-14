"""
black_litterman.py

Estimador Black-Litterman: combina un prior de referencia (pesos de
minima varianza) con una view de momentum generada automaticamente.

ESCALA: todo el calculo interno se hace en unidades ANUALES (Sigma x252),
porque la view de momentum (retorno 12-1) es anual. Para ser coherente con
el resto de estimadores, el resultado se devuelve tambien en base diaria
(mu_bl, Sigma_bl) ademas de mu_bl_anual / Sigma_bl_anual.
"""

import numpy as np
import pandas as pd

DIAS_ANUALES = 252


def construir_precios_mensuales(precios_convertidos: pd.DataFrame) -> pd.DataFrame:
    df = precios_convertidos.copy()
    df["fecha"] = pd.to_datetime(df["fecha"])
    precios_anchos = df.pivot(index="fecha", columns="ticker", values="precio_cierre_base")
    return precios_anchos.resample("M").last()


def calcular_pesos_minima_varianza(Sigma: pd.DataFrame) -> pd.Series:
    inv_Sigma = np.linalg.inv(Sigma.values)
    unos = np.ones(len(Sigma))
    w = inv_Sigma @ unos / (unos @ inv_Sigma @ unos)
    return pd.Series(w, index=Sigma.columns)


def calcular_prior_equilibrio(Sigma: pd.DataFrame, w_prior: pd.Series,
                                delta: float) -> pd.Series:
    """pi = delta * Sigma * w_prior. Sigma debe estar en la misma escala que Q."""
    pi = delta * (Sigma.values @ w_prior.values)
    return pd.Series(pi, index=Sigma.columns)


def generar_view_momentum(precios_mensuales: pd.DataFrame,
                           orden_activos: list,
                           ventana_meses: int,
                           lambda_amortiguacion: float,
                           excluir_ultimo_mes: bool = True) -> dict:
    precios = precios_mensuales[orden_activos]
    n = len(orden_activos)

    if excluir_ultimo_mes:
        precio_fin = precios.iloc[-2]
        precio_inicio = precios.iloc[-2 - ventana_meses]
    else:
        precio_fin = precios.iloc[-1]
        precio_inicio = precios.iloc[-1 - ventana_meses]

    R = (precio_fin / precio_inicio - 1)  # retorno simple acumulado de la ventana

    orden = R.values.argsort()[::-1]
    tam_grupo = n // 3
    idx_top = orden[:tam_grupo]
    idx_bottom = orden[-tam_grupo:]

    P = np.zeros((1, n))
    P[0, idx_top] = 1 / tam_grupo
    P[0, idx_bottom] = -1 / tam_grupo

    Q = np.array([lambda_amortiguacion * (R.values[idx_top].mean() - R.values[idx_bottom].mean())])

    return {
        "P": P,
        "Q": Q,
        "R_momentum": R,
        "activos_top": [orden_activos[i] for i in idx_top],
        "activos_bottom": [orden_activos[i] for i in idx_bottom],
    }


def calcular_omega(P: np.ndarray, Sigma: pd.DataFrame, tau: float) -> np.ndarray:
    return tau * (P @ Sigma.values @ P.T)


def black_litterman(Sigma: pd.DataFrame, pi: pd.Series, P: np.ndarray,
                     Q: np.ndarray, Omega: np.ndarray, tau: float):
    tau_Sigma = tau * Sigma.values
    inv_tau_Sigma = np.linalg.inv(tau_Sigma)
    inv_Omega = np.linalg.inv(Omega)

    precision_posterior = inv_tau_Sigma + P.T @ inv_Omega @ P
    M3 = inv_tau_Sigma @ pi.values + P.T @ inv_Omega @ Q

    mu_bl = np.linalg.inv(precision_posterior) @ M3
    Sigma_bl = Sigma.values + np.linalg.inv(precision_posterior)

    return (
        pd.Series(mu_bl, index=Sigma.columns),
        pd.DataFrame(Sigma_bl, index=Sigma.columns, columns=Sigma.columns),
    )


def estimar_black_litterman(Sigma_shrinkage: pd.DataFrame,
                             precios_mensuales: pd.DataFrame,
                             delta: float,
                             ventana_meses: int,
                             lambda_amortiguacion: float,
                             tau: float,
                             excluir_ultimo_mes: bool = True) -> dict:
    """
    Sigma_shrinkage: covarianza DIARIA (shrinkage). Internamente se anualiza
    (x252) para que pi, Q, Omega y Sigma esten todos en unidades anuales.
    """
    Sigma_anual = Sigma_shrinkage * DIAS_ANUALES
    orden_activos = list(Sigma_anual.columns)

    w_minvar = calcular_pesos_minima_varianza(Sigma_anual)
    pi_anual = calcular_prior_equilibrio(Sigma_anual, w_minvar, delta)

    view = generar_view_momentum(
        precios_mensuales,
        orden_activos,
        ventana_meses=ventana_meses,
        lambda_amortiguacion=lambda_amortiguacion,
        excluir_ultimo_mes=excluir_ultimo_mes,
    )

    Omega = calcular_omega(view["P"], Sigma_anual, tau)

    mu_bl_anual, Sigma_bl_anual = black_litterman(
        Sigma_anual, pi_anual, view["P"], view["Q"], Omega, tau
    )

    return {
        "w_minvar": w_minvar,
        "pi_anual": pi_anual,
        "view": view,
        "Omega": Omega,
        "mu_bl_anual": mu_bl_anual,
        "Sigma_bl_anual": Sigma_bl_anual,
        # misma base diaria que el resto de estimadores (entrada directa a Markowitz)
        "mu_bl": mu_bl_anual / DIAS_ANUALES,
        "Sigma_bl": Sigma_bl_anual / DIAS_ANUALES,
    }