import numpy as np
import pandas as pd


def calcular_retornos_diarios(df_precios: pd.DataFrame) -> pd.DataFrame:
    """
    Calcula retornos logarítmicos diarios por ticker a partir de precio_cierre_base.
    Devuelve columnas: ticker, fecha, retorno.
    """
    df = df_precios.sort_values(["ticker", "fecha"]).copy()
    df["retorno"] = df.groupby("ticker")["precio_cierre_base"].transform(
        lambda precios: np.log(precios / precios.shift(1))
    )
    return df.dropna(subset=["retorno"])[["ticker", "fecha", "retorno"]]


def calcular_retornos_mensuales(df_precios: pd.DataFrame) -> pd.DataFrame:
    """
    Calcula retornos logarítmicos mensuales por ticker, usando el último precio
    disponible de cada mes calendario.
    """
    df = df_precios.copy()
    df["fecha"] = pd.to_datetime(df["fecha"])
    df["periodo"] = df["fecha"].dt.to_period("M")

    precios_mensuales = (
        df.sort_values("fecha")
        .groupby(["ticker", "periodo"])
        .last()
        .reset_index()[["ticker", "periodo", "precio_cierre_base"]]
    )

    precios_mensuales = precios_mensuales.sort_values(["ticker", "periodo"])
    precios_mensuales["retorno"] = precios_mensuales.groupby("ticker")["precio_cierre_base"].transform(
        lambda precios: np.log(precios / precios.shift(1))
    )
    precios_mensuales["fecha"] = precios_mensuales["periodo"].dt.to_timestamp(how="end").dt.date

    return precios_mensuales.dropna(subset=["retorno"])[["ticker", "fecha", "retorno"]]