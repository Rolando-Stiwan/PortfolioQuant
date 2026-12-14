"""
sharpe.py

Ratio de Sharpe: funcion generica reutilizable tanto para activos
individuales como para carteras (una vez existan pesos de optimizacion).
"""

import numpy as np
import pandas as pd


def calcular_sharpe(retorno_anual: float, volatilidad_anual: float,
                     tasa_libre_riesgo_anual: float) -> float:
    """
    Ratio de Sharpe generico: (retorno - tasa libre de riesgo) / volatilidad.
    Todos los inputs deben estar ya anualizados y en la misma escala (decimal, no %).
    """
    return (retorno_anual - tasa_libre_riesgo_anual) / volatilidad_anual


def anualizar_retorno_cartera(pesos: np.ndarray, mu_diario: pd.Series) -> float:
    """Retorno esperado anual de cartera a partir de retornos log diarios."""
    return float(pesos @ mu_diario.values) * 252


def anualizar_volatilidad_cartera(pesos: np.ndarray, Sigma_diaria: pd.DataFrame) -> float:
    """Volatilidad anual de cartera a partir de covarianza diaria."""
    varianza_diaria = pesos @ Sigma_diaria.values @ pesos
    return float(np.sqrt(varianza_diaria) * np.sqrt(252))


def obtener_tasa_libre_riesgo_actual(tasas_rf: dict, serie: str = "corto_plazo") -> float:
    """
    Ultimo valor disponible de la tasa libre de riesgo, ya en decimal
    (usa la columna tasa_decimal ya calculada en tasas_libres_riesgo.py).
    """
    df = tasas_rf[serie].dropna(subset=["tasa_decimal"])
    return float(df["tasa_decimal"].iloc[-1])


def calcular_sharpe_cartera(pesos: np.ndarray, mu_diario: pd.Series,
                             Sigma_diaria: pd.DataFrame, tasas_rf: dict) -> dict:
    """
    Pipeline completo: dados pesos de cartera, mu y Sigma diarios, y las
    tasas libres de riesgo, devuelve retorno/volatilidad/Sharpe anualizados.
    """
    retorno_anual = anualizar_retorno_cartera(pesos, mu_diario)
    volatilidad_anual = anualizar_volatilidad_cartera(pesos, Sigma_diaria)
    rf_anual = obtener_tasa_libre_riesgo_actual(tasas_rf, serie="corto_plazo")
    sharpe = calcular_sharpe(retorno_anual, volatilidad_anual, rf_anual)

    return {
        "retorno_anual": retorno_anual,
        "volatilidad_anual": volatilidad_anual,
        "tasa_libre_riesgo_anual": rf_anual,
        "sharpe": sharpe,
    }