import sqlite3
from pathlib import Path

import pandas as pd


RUTA_BD_DEFAULT = "data/portfolioquant.db"


def inicializar_bd(ruta_bd: str = RUTA_BD_DEFAULT) -> None:
    """Crea la base de datos y la tabla de precios si no existen."""
    Path(ruta_bd).parent.mkdir(parents=True, exist_ok=True)

    con = sqlite3.connect(ruta_bd)
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS precios (
                ticker TEXT NOT NULL,
                fecha TEXT NOT NULL,
                precio_cierre REAL NOT NULL,
                divisa_original TEXT NOT NULL,
                PRIMARY KEY (ticker, fecha)
            )
            """
        )
        con.commit()
    finally:
        con.close()


def guardar_precios(df_precios: pd.DataFrame, ruta_bd: str = RUTA_BD_DEFAULT) -> None:
    """
    Guarda precios en SQLite con upsert (INSERT OR REPLACE).
    Espera columnas: ticker, fecha, precio_cierre, divisa_original.
    """
    if df_precios.empty:
        return

    df_a_guardar = df_precios.copy()
    df_a_guardar["fecha"] = df_a_guardar["fecha"].astype(str)

    con = sqlite3.connect(ruta_bd)
    try:
        cursor = con.cursor()
        cursor.executemany(
            """
            INSERT OR REPLACE INTO precios (ticker, fecha, precio_cierre, divisa_original)
            VALUES (?, ?, ?, ?)
            """,
            df_a_guardar[["ticker", "fecha", "precio_cierre", "divisa_original"]].itertuples(
                index=False, name=None
            ),
        )
        con.commit()
    finally:
        con.close()


def leer_precios(ruta_bd: str = RUTA_BD_DEFAULT) -> pd.DataFrame:
    """Lee todos los precios almacenados en SQLite."""
    if not Path(ruta_bd).exists():
        return pd.DataFrame(columns=["ticker", "fecha", "precio_cierre", "divisa_original"])

    con = sqlite3.connect(ruta_bd)
    try:
        df = pd.read_sql_query("SELECT * FROM precios", con)
    finally:
        con.close()

    df["fecha"] = pd.to_datetime(df["fecha"]).dt.date
    return df