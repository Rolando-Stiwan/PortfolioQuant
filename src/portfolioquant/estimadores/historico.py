import numpy as np
import pandas as pd


def pivotear_retornos(retornos_largos: pd.DataFrame) -> pd.DataFrame:
    """
    Convierte retornos de formato largo (ticker, fecha, retorno) a formato ancho
    (fecha como índice, un ticker por columna). Elimina fechas con al menos un NaN
    (día donde no todos los activos tienen dato).
    """
    pivote = retornos_largos.pivot(index="fecha", columns="ticker", values="retorno")
    filas_antes = len(pivote)
    pivote = pivote.dropna(how="any")
    filas_despues = len(pivote)

    if filas_despues < filas_antes:
        print(
            f"AVISO: se descartaron {filas_antes - filas_despues} fechas por no tener "
            f"datos completos para todos los tickers (de {filas_antes} fechas totales)."
        )

    return pivote


def estimar_media_historica(retornos_anchos: pd.DataFrame) -> pd.Series:
    """Media muestral de retornos por ticker."""
    return retornos_anchos.mean()


def estimar_covarianza_historica(retornos_anchos: pd.DataFrame) -> pd.DataFrame:
    """Matriz de covarianza muestral entre tickers."""
    return retornos_anchos.cov()


def estimar_historico(retornos_largos: pd.DataFrame) -> dict:
    """
    Calcula media y covarianza histórica a partir de retornos en formato largo.
    Devuelve {"media": Series, "covarianza": DataFrame, "n_observaciones": int}.
    """
    retornos_anchos = pivotear_retornos(retornos_largos)
    return {
        "media": estimar_media_historica(retornos_anchos),
        "covarianza": estimar_covarianza_historica(retornos_anchos),
        "n_observaciones": len(retornos_anchos),
    }