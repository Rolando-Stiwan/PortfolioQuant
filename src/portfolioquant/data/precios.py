import sqlite3
from datetime import date
from dateutil.relativedelta import relativedelta
from pathlib import Path

import pandas as pd
import yfinance as yf


def calcular_fecha_inicio(años_historico: int) -> date:
    """Calcula la fecha de inicio del histórico como hoy - N años."""
    return date.today() - relativedelta(years=años_historico)


def obtener_divisa_nativa(ticker: str) -> str:
    """Consulta la divisa nativa de cotización de un ticker vía yfinance."""
    info = yf.Ticker(ticker).info
    divisa = info.get("currency")
    if divisa is None:
        raise ValueError(f"No se pudo determinar la divisa nativa de {ticker}")
    return divisa


def descargar_precios_ticker(ticker: str, fecha_inicio: date) -> pd.DataFrame:
    """
    Descarga el histórico de precios de cierre ajustado para un ticker
    desde fecha_inicio hasta hoy.
    """
    hist = yf.Ticker(ticker).history(start=fecha_inicio.isoformat(), auto_adjust=True)
    if hist.empty:
        raise ValueError(f"yfinance no devolvió datos para {ticker}")

    df = hist[["Close"]].reset_index()
    df.columns = ["fecha", "precio_cierre"]
    df["fecha"] = df["fecha"].dt.date
    df["ticker"] = ticker
    return df[["ticker", "fecha", "precio_cierre"]]


def validar_cobertura(df_precios: pd.DataFrame, ticker: str, fecha_inicio: date) -> bool:
    """
    Verifica si un ticker tiene datos desde cerca de fecha_inicio.
    Tolerancia de 10 días hábiles para festivos/diferencias de calendario bursátil.
    """
    primera_fecha = df_precios["fecha"].min()
    tolerancia_dias = 15
    if (primera_fecha - fecha_inicio).days > tolerancia_dias:
        print(
            f"AVISO: {ticker} excluido — histórico disponible desde {primera_fecha}, "
            f"se requería desde {fecha_inicio} (faltan {(primera_fecha - fecha_inicio).days} días)"
        )
        return False
    return True


def descargar_universo(
    activos: pd.DataFrame, años_historico: int
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Descarga precios para todos los tickers del universo.
    Devuelve (precios_validos, activos_excluidos).
    """
    fecha_inicio = calcular_fecha_inicio(años_historico)
    precios_validos = []
    excluidos = []

    for _, fila in activos.iterrows():
        ticker = fila["ticker"]
        try:
            df_ticker = descargar_precios_ticker(ticker, fecha_inicio)
        except ValueError as e:
            print(f"AVISO: {ticker} excluido — error de descarga: {e}")
            excluidos.append(fila)
            continue

        if not validar_cobertura(df_ticker, ticker, fecha_inicio):
            excluidos.append(fila)
            continue

        divisa = obtener_divisa_nativa(ticker)
        df_ticker["divisa_original"] = divisa
        precios_validos.append(df_ticker)

    df_precios = pd.concat(precios_validos, ignore_index=True) if precios_validos else pd.DataFrame()
    df_excluidos = pd.DataFrame(excluidos)
    return df_precios, df_excluidos