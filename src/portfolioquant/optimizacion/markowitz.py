"""
markowitz.py

Optimizacion media-varianza (Markowitz) con restricciones por perfil de riesgo.
Para cada perfil devuelve tres puntos de la frontera eficiente:
minima varianza, maximo Sharpe y el punto del perfil, que se coloca a una
fraccion del rango de volatilidad que permite el universo (de la volatilidad
minima a la del portafolio de maximo retorno). Usa cvxpy.
"""

from dataclasses import dataclass

import cvxpy as cp
import numpy as np
import pandas as pd

from portfolioquant.estimadores.sharpe import calcular_sharpe

DIAS_ANUALES = 252
SOLVER = cp.CLARABEL
TOLERANCIA_PESO = 1e-6
TOLERANCIA_VOL = 1e-6


@dataclass(frozen=True)
class PerfilRiesgo:
    nombre: str
    max_largo: float          # peso maximo por activo en largo (renta variable)
    max_corto: float          # peso maximo por activo en corto (renta variable)
    max_bruto_corto: float    # suma maxima de posiciones cortas
    min_renta_fija: float     # peso minimo en el activo de renta fija
    max_renta_fija: float = 1.0  # peso maximo en renta fija; 1.0 = sin tope


PERFILES = {
    "conservador": PerfilRiesgo("conservador", 0.15, 0.00, 0.00, 0.30, 0.60),
    "moderado": PerfilRiesgo("moderado", 0.20, 0.10, 0.15, 0.15, 0.40),
    "agresivo": PerfilRiesgo("agresivo", 0.25, 0.15, 0.30, 0.00, 0.25),
}

# Posicion del punto del perfil dentro de su rango de volatilidad (0 = minima, 1 = maxima)
FRACCIONES_RANGO_DEFECTO = {"conservador": 0.25, "moderado": 0.50, "agresivo": 0.75}


def clase_riesgo_srri(volatilidad_anual: float) -> int:
    """
    Clase de riesgo SRRI (1-7) segun bandas aproximadas de volatilidad anual
    (UCITS). Solo informativa; verificar las bandas antes de citarlas.
    """
    limites = [0.005, 0.02, 0.05, 0.10, 0.15, 0.25]
    return int(np.searchsorted(limites, volatilidad_anual, side="right") + 1)


def _preparar(mu_diario: pd.Series, Sigma_diaria: pd.DataFrame):
    """Anualiza mu y Sigma (x252) y las devuelve como arrays alineados."""
    tickers = list(Sigma_diaria.columns)
    mu = mu_diario.reindex(tickers).values * DIAS_ANUALES
    S = Sigma_diaria.values * DIAS_ANUALES
    S = (S + S.T) / 2
    return tickers, mu, S


def _restricciones(w, tickers, perfil, aplicar_min_renta_fija, ticker_renta_fija):
    """
    Restricciones del perfil:
    - suma de pesos = 1 (exposicion neta 100%)
    - limites por activo (largo/corto) en renta variable
    - renta fija exenta del limite por activo (tiene su propio tope por perfil)
      y sin posicion corta
    - suma de posiciones cortas <= max_bruto_corto
    - peso minimo en renta fija (opcional)
    """
    if ticker_renta_fija not in tickers:
        raise ValueError(f"No se encontro {ticker_renta_fija} en el universo de activos")

    n = len(tickers)
    idx_rf = tickers.index(ticker_renta_fija)
    limite_sup = np.full(n, perfil.max_largo)
    limite_inf = np.full(n, -perfil.max_corto)
    limite_sup[idx_rf] = perfil.max_renta_fija
    limite_inf[idx_rf] = 0.0

    restricciones = [
        cp.sum(w) == 1,
        w <= limite_sup,
        w >= limite_inf,
        cp.sum(cp.neg(w)) <= perfil.max_bruto_corto,
    ]
    if aplicar_min_renta_fija:
        restricciones.append(w[idx_rf] >= perfil.min_renta_fija)
    return restricciones


def _resolver(problema, w):
    """Resuelve y devuelve los pesos, o None si el problema es infactible."""
    try:
        problema.solve(solver=SOLVER)
    except cp.SolverError:
        return None
    if problema.status not in ("optimal", "optimal_inaccurate") or w.value is None:
        return None
    return np.array(w.value, dtype=float)


def _min_varianza(tickers, mu, S, perfil, aplicar_min_rf, ticker_rf, retorno_min=None):
    w = cp.Variable(len(tickers))
    restricciones = _restricciones(w, tickers, perfil, aplicar_min_rf, ticker_rf)
    if retorno_min is not None:
        restricciones.append(mu @ w >= retorno_min)
    problema = cp.Problem(cp.Minimize(cp.quad_form(w, cp.psd_wrap(S))), restricciones)
    return _resolver(problema, w)


def _max_retorno(tickers, mu, S, perfil, aplicar_min_rf, ticker_rf, vol_max=None):
    w = cp.Variable(len(tickers))
    restricciones = _restricciones(w, tickers, perfil, aplicar_min_rf, ticker_rf)
    if vol_max is not None:
        restricciones.append(cp.quad_form(w, cp.psd_wrap(S)) <= vol_max ** 2)
    problema = cp.Problem(cp.Maximize(mu @ w), restricciones)
    return _resolver(problema, w)


def _metricas(w, mu, S, rf_anual, tickers):
    w = np.where(np.abs(w) < TOLERANCIA_PESO, 0.0, w)
    retorno = float(w @ mu)
    volatilidad = float(np.sqrt(w @ S @ w))
    return {
        "pesos": pd.Series(w, index=tickers),
        "retorno": retorno,
        "volatilidad": volatilidad,
        "sharpe": calcular_sharpe(retorno, volatilidad, rf_anual),
        "clase_srri": clase_riesgo_srri(volatilidad),
    }


def rango_volatilidad_perfiles(mu_diario: pd.Series, Sigma_diaria: pd.DataFrame,
                                ticker_renta_fija: str,
                                aplicar_min_renta_fija: bool = True) -> pd.DataFrame:
    """
    Para cada perfil: volatilidad minima (cartera de minima varianza) y volatilidad
    de la cartera de maximo retorno, es decir, el rango de riesgo que ese perfil
    puede alcanzar con el universo dado.
    """
    tickers, mu, S = _preparar(mu_diario, Sigma_diaria)
    filas = {}
    for nombre, perfil in PERFILES.items():
        w_min = _min_varianza(tickers, mu, S, perfil, aplicar_min_renta_fija, ticker_renta_fija)
        w_max = _max_retorno(tickers, mu, S, perfil, aplicar_min_renta_fija, ticker_renta_fija)
        if w_min is None or w_max is None:
            filas[nombre] = {"vol_minima": np.nan, "vol_maxima_frontera": np.nan,
                              "retorno_en_vol_minima": np.nan, "retorno_maximo": np.nan}
            continue
        m_min = _metricas(w_min, mu, S, 0.0, tickers)
        m_max = _metricas(w_max, mu, S, 0.0, tickers)
        filas[nombre] = {
            "vol_minima": m_min["volatilidad"],
            "vol_maxima_frontera": m_max["volatilidad"],
            "retorno_en_vol_minima": m_min["retorno"],
            "retorno_maximo": m_max["retorno"],
        }
    return pd.DataFrame(filas).T


def optimizar_markowitz(mu_diario: pd.Series, Sigma_diaria: pd.DataFrame,
                         perfil: str, rf_anual: float, ticker_renta_fija: str,
                         fraccion_rango: float = None,
                         aplicar_min_renta_fija: bool = True,
                         n_puntos: int = 50) -> dict:
    """
    Calcula la frontera eficiente del perfil y sus tres puntos:
    minima varianza, maximo Sharpe y punto del perfil.

    mu_diario / Sigma_diaria: estimador elegido (por defecto, shrinkage), en base diaria.
    rf_anual: tasa libre de riesgo anual en decimal.
    ticker_renta_fija: ticker del activo de renta fija del universo.
    fraccion_rango: posicion del punto del perfil entre la volatilidad minima (0)
                    y la del portafolio de maximo retorno (1). Si es None se usa
                    el valor por defecto del perfil (25% / 50% / 75%).
    """
    if perfil not in PERFILES:
        raise ValueError(f"Perfil no valido: {perfil}. Opciones: {list(PERFILES)}")
    if fraccion_rango is None:
        fraccion_rango = FRACCIONES_RANGO_DEFECTO[perfil]
    if not 0 <= fraccion_rango <= 1:
        raise ValueError("fraccion_rango debe estar entre 0 y 1")

    p = PERFILES[perfil]
    tickers, mu, S = _preparar(mu_diario, Sigma_diaria)

    w_min = _min_varianza(tickers, mu, S, p, aplicar_min_renta_fija, ticker_renta_fija)
    w_max = _max_retorno(tickers, mu, S, p, aplicar_min_renta_fija, ticker_renta_fija)
    if w_min is None or w_max is None:
        raise ValueError(f"Restricciones del perfil '{perfil}' infactibles con este universo")

    m_min = _metricas(w_min, mu, S, rf_anual, tickers)
    m_max = _metricas(w_max, mu, S, rf_anual, tickers)

    # Frontera eficiente y punto de maximo Sharpe
    filas, pesos_frontera = [], []
    for objetivo in np.linspace(m_min["retorno"], m_max["retorno"], n_puntos):
        w = _min_varianza(tickers, mu, S, p, aplicar_min_renta_fija, ticker_renta_fija,
                           retorno_min=objetivo - 1e-7)
        if w is None:
            continue
        m = _metricas(w, mu, S, rf_anual, tickers)
        filas.append({"retorno": m["retorno"], "volatilidad": m["volatilidad"],
                      "sharpe": m["sharpe"]})
        pesos_frontera.append(m["pesos"])

    frontera = pd.DataFrame(filas)
    pesos_frontera = pd.DataFrame(pesos_frontera).reset_index(drop=True)
    i_sharpe = frontera["sharpe"].idxmax()
    maximo_sharpe = _metricas(pesos_frontera.iloc[i_sharpe].values, mu, S, rf_anual, tickers)

    # Punto del perfil: maximo retorno con volatilidad <= objetivo, donde el objetivo
    # esta a 'fraccion_rango' del camino entre la volatilidad minima y la maxima.
    vol_objetivo = m_min["volatilidad"] + fraccion_rango * (
        m_max["volatilidad"] - m_min["volatilidad"]
    )
    w = _max_retorno(tickers, mu, S, p, aplicar_min_renta_fija, ticker_renta_fija,
                      vol_max=vol_objetivo + TOLERANCIA_VOL)
    factible = w is not None
    punto_perfil = _metricas(w if factible else w_min, mu, S, rf_anual, tickers)
    punto_perfil["vol_objetivo"] = vol_objetivo
    punto_perfil["fraccion_rango"] = fraccion_rango
    punto_perfil["factible"] = factible

    return {
        "perfil": perfil,
        "frontera": frontera,
        "pesos_frontera": pesos_frontera,
        "minima_varianza": m_min,
        "maximo_sharpe": maximo_sharpe,
        "punto_perfil": punto_perfil,
    }