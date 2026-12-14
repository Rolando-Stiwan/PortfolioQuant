import pandas as pd
from pathlib import Path


def leer_tickers(ruta_archivo: str) -> pd.DataFrame:
    """
    Lee el archivo de tickers en formato CSV plano (ticker,clase).
    Devuelve un DataFrame con columnas: ticker, clase.
    """
    ruta = Path(ruta_archivo)
    if not ruta.exists():
        raise FileNotFoundError(f"No se encontró el archivo: {ruta_archivo}")

    df = pd.read_csv(ruta, header=None, names=["ticker", "clase"])
    df["ticker"] = df["ticker"].str.strip().str.upper()
    df["clase"] = df["clase"].str.strip().str.lower()

    clases_validas = {"equity", "fixed_income"}
    clases_invalidas = set(df["clase"].unique()) - clases_validas
    if clases_invalidas:
        raise ValueError(f"Clases no reconocidas en el archivo: {clases_invalidas}")

    if df["ticker"].duplicated().any():
        duplicados = df.loc[df["ticker"].duplicated(), "ticker"].tolist()
        raise ValueError(f"Tickers duplicados en el archivo: {duplicados}")

    return df