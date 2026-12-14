"""
catalogo.py

Lectura del catálogo preparado por scripts/preparar_catalogo.py (data/catalogo.db).
Devuelve los datos con el mismo formato que las funciones de descarga del pipeline,
para que el resto del código no cambie.
"""

import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

RUTA_CATALOGO_DEFAULT = "data/catalogo.db"
TOLERANCIA_COBERTURA_DIAS = 15  # la misma que validar_cobertura en precios.py
MARGEN_FX_DIAS = 10             # tipos de cambio previos al inicio (merge_asof mira hacia atrás)
N_RENTA_VARIABLE = 15
N_RENTA_FIJA = 1
SERIES_RF = ("largo_plazo", "corto_plazo")


def _consultar(ruta_bd: str, sql: str, parametros=()) -> pd.DataFrame:
    if not Path(ruta_bd).exists():
        raise FileNotFoundError(
            f"No se encontró el catálogo: {ruta_bd}. Genéralo con scripts/preparar_catalogo.py"
        )
    con = sqlite3.connect(ruta_bd)
    try:
        return pd.read_sql_query(sql, con, params=list(parametros))
    finally:
        con.close()


def _marcadores(valores) -> str:
    return ",".join("?" * len(valores))


def leer_metadatos_catalogo(ruta_bd: str = RUTA_CATALOGO_DEFAULT) -> dict:
    df = _consultar(ruta_bd, "SELECT clave, valor FROM metadatos")
    return dict(zip(df["clave"], df["valor"]))


def leer_activos_catalogo(ruta_bd: str = RUTA_CATALOGO_DEFAULT) -> pd.DataFrame:
    """Tabla de activos: ticker, nombre, clase, divisa_original, primera_fecha, ultima_fecha, n_observaciones."""
    return _consultar(ruta_bd, "SELECT * FROM activos ORDER BY rowid")


def seleccionar_activos(seleccion: pd.DataFrame, catalogo: pd.DataFrame, fecha_inicio: date,
                        n_renta_variable: int = N_RENTA_VARIABLE,
                        n_renta_fija: int = N_RENTA_FIJA) -> pd.DataFrame:
    """
    Valida la selección del usuario (DataFrame de leer_tickers: ticker, clase) contra el
    catálogo: que existan, que la clase coincida, que tengan datos desde fecha_inicio
    (misma tolerancia que validar_cobertura) y que haya el número exacto de activos por clase.
    Devuelve ticker, clase, nombre y divisa_original, en el orden de la selección.
    """
    desconocidos = sorted(set(seleccion["ticker"]) - set(catalogo["ticker"]))
    if desconocidos:
        raise ValueError(f"Tickers fuera del catálogo: {desconocidos}")

    union = seleccion[["ticker", "clase"]].merge(
        catalogo[["ticker", "clase", "nombre", "divisa_original", "primera_fecha"]],
        on="ticker", how="left", suffixes=("", "_catalogo"),
    )

    errores = []
    clase_distinta = union.loc[union["clase"] != union["clase_catalogo"], "ticker"].tolist()
    if clase_distinta:
        errores.append(f"Clase distinta a la del catálogo en: {clase_distinta}")

    limite = fecha_inicio + timedelta(days=TOLERANCIA_COBERTURA_DIAS)
    primera = pd.to_datetime(union["primera_fecha"]).dt.date
    sin_cobertura = union.loc[primera > limite]
    if not sin_cobertura.empty:
        detalle = [f"{t} (datos desde {p})"
                   for t, p in zip(sin_cobertura["ticker"], sin_cobertura["primera_fecha"])]
        errores.append(f"Sin datos suficientes desde {fecha_inicio}: {detalle}")

    conteo = union["clase"].value_counts()
    n_rv, n_rf = int(conteo.get("equity", 0)), int(conteo.get("fixed_income", 0))
    if n_rv != n_renta_variable or n_rf != n_renta_fija:
        errores.append(
            f"Se necesitan {n_renta_variable} activos de renta variable y {n_renta_fija} de "
            f"renta fija; se recibieron {n_rv} y {n_rf}"
        )

    if errores:
        raise ValueError("; ".join(errores))
    return union[["ticker", "clase", "nombre", "divisa_original"]]


def leer_precios_catalogo(tickers: list, fecha_inicio: date,
                          ruta_bd: str = RUTA_CATALOGO_DEFAULT) -> pd.DataFrame:
    """Mismas columnas que descargar_universo: ticker, fecha (date), precio_cierre, divisa_original."""
    df = _consultar(
        ruta_bd,
        "SELECT ticker, fecha, precio_cierre, divisa_original FROM precios "
        f"WHERE ticker IN ({_marcadores(tickers)}) AND fecha >= ? ORDER BY ticker, fecha",
        [*tickers, fecha_inicio.isoformat()],
    )
    faltan = sorted(set(tickers) - set(df["ticker"]))
    if faltan:
        raise ValueError(f"El catálogo no tiene precios desde {fecha_inicio} para: {faltan}")
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.date
    return df


def leer_fx_catalogo(divisas, fecha_inicio: date,
                     ruta_bd: str = RUTA_CATALOGO_DEFAULT) -> dict:
    """{divisa: DataFrame(fecha, tasa_divisa_por_usd)} para las divisas distintas de USD."""
    divisas = sorted(set(divisas) - {"USD"})
    if not divisas:
        return {}
    desde = (fecha_inicio - timedelta(days=MARGEN_FX_DIAS)).isoformat()
    df = _consultar(
        ruta_bd,
        "SELECT divisa, fecha, tasa_divisa_por_usd FROM fx "
        f"WHERE divisa IN ({_marcadores(divisas)}) AND fecha >= ? ORDER BY divisa, fecha",
        [*divisas, desde],
    )
    faltan = sorted(set(divisas) - set(df["divisa"]))
    if faltan:
        raise ValueError(f"El catálogo no tiene tipos de cambio para: {faltan}")
    df["fecha"] = pd.to_datetime(df["fecha"])
    return {
        divisa: grupo[["fecha", "tasa_divisa_por_usd"]].reset_index(drop=True)
        for divisa, grupo in df.groupby("divisa")
    }


def leer_tasas_catalogo(divisa_base: str, fecha_inicio: date,
                        ruta_bd: str = RUTA_CATALOGO_DEFAULT) -> dict:
    """Mismo formato que descargar_tasas_libres_riesgo: {"largo_plazo", "corto_plazo"} -> (fecha, tasa_decimal)."""
    df = _consultar(
        ruta_bd,
        "SELECT serie, fecha, tasa_decimal FROM tasas_rf "
        "WHERE divisa = ? AND fecha >= ? ORDER BY serie, fecha",
        [divisa_base, fecha_inicio.isoformat()],
    )
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.date
    resultado = {}
    for serie in SERIES_RF:
        parte = df.loc[df["serie"] == serie, ["fecha", "tasa_decimal"]].reset_index(drop=True)
        if parte.empty:
            raise ValueError(f"El catálogo no tiene la tasa {divisa_base}/{serie} desde {fecha_inicio}")
        resultado[serie] = parte
    return resultado