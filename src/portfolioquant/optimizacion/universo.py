"""
universo.py

Utilidades sobre el universo de activos leido de tickers.txt.
"""

import pandas as pd

CLASE_RENTA_FIJA = "fixed_income"


def detectar_ticker_renta_fija(activos: pd.DataFrame) -> str:
    """
    Devuelve el ticker del activo de renta fija del universo, a partir del
    DataFrame de leer_tickers (columnas 'ticker' y 'clase').
    La plataforma espera exactamente un activo de renta fija.
    """
    renta_fija = activos.loc[activos["clase"] == CLASE_RENTA_FIJA, "ticker"].tolist()
    if len(renta_fija) != 1:
        raise ValueError(
            f"Se esperaba exactamente 1 activo de clase '{CLASE_RENTA_FIJA}' "
            f"y se encontraron {len(renta_fija)}: {renta_fija}"
        )
    return renta_fija[0]