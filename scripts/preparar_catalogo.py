"""
preparar_catalogo.py

Descarga el histórico del catálogo de activos desde una fecha fija, los tipos de
cambio y las tasas libres de riesgo, valida los datos y genera un único archivo
SQLite (data/catalogo.db). Si la validación falla, NO sustituye el archivo anterior.

El catálogo se lee de catalogo/activos.csv, con cabecera: ticker,clase,nombre
(sin comas dentro del nombre).

Uso (desde la raíz del proyecto):
    python scripts/preparar_catalogo.py
    python scripts/preparar_catalogo.py --max-fallos 5   # primera vez: ver qué tickers fallan
"""
import argparse
import os
import sqlite3
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from portfolioquant.data.almacenamiento import guardar_precios, inicializar_bd
from portfolioquant.data.conversion_fx import descargar_tasa_fx_vs_usd
from portfolioquant.data.precios import descargar_precios_ticker, obtener_divisa_nativa
from portfolioquant.data.tasas_libres_riesgo import descargar_tasas_libres_riesgo

DIVISAS_BASE_APP = ("EUR", "USD")
SERIES_RF = ("largo_plazo", "corto_plazo")
CLASES_VALIDAS = {"equity", "fixed_income"}
MAX_DIAS_DESFASE = 7
SALTO_DIARIO_SOSPECHOSO = 0.5  # |retorno diario| > 50 % -> aviso


def leer_catalogo(ruta: str) -> pd.DataFrame:
    """Lee catalogo/activos.csv (cabecera: ticker,clase,nombre) y valida su contenido."""
    ruta_p = Path(ruta)
    if not ruta_p.exists():
        raise FileNotFoundError(f"No se encontró el archivo: {ruta}")

    df = pd.read_csv(ruta_p, encoding="utf-8-sig", dtype=str)
    faltan = {"ticker", "clase", "nombre"} - set(df.columns)
    if faltan:
        raise ValueError(f"Faltan columnas en {ruta}: {sorted(faltan)}")

    df = df[["ticker", "clase", "nombre"]].copy()
    for columna in df.columns:
        df[columna] = df[columna].str.strip()
    if df.isna().any().any() or (df == "").any().any():
        raise ValueError(f"Hay filas con ticker, clase o nombre vacíos en {ruta}")

    df["ticker"] = df["ticker"].str.upper()
    df["clase"] = df["clase"].str.lower()

    clases_invalidas = set(df["clase"]) - CLASES_VALIDAS
    if clases_invalidas:
        raise ValueError(f"Clases no reconocidas en el archivo: {clases_invalidas}")
    if df["ticker"].duplicated().any():
        duplicados = df.loc[df["ticker"].duplicated(), "ticker"].tolist()
        raise ValueError(f"Tickers duplicados en el archivo: {duplicados}")
    return df


def _con_reintentos(funcion, *args, intentos: int = 3, espera: float = 2.0):
    """Reintenta una descarga con espera creciente (yfinance falla de forma intermitente)."""
    ultimo_error = None
    for i in range(intentos):
        try:
            return funcion(*args)
        except Exception as e:  # yfinance puede lanzar distintos tipos de error
            ultimo_error = e
            time.sleep(espera * (i + 1))
    raise ultimo_error


def _recortar_final_sin_precio(df: pd.DataFrame):
    """
    Descarta las filas FINALES sin precio (posteriores al último precio válido).
    Un hueco en medio de la serie NO se toca: seguirá siendo un error en la validación.
    Devuelve (df_recortado, n_filas_descartadas).
    """
    df = df.sort_values("fecha").reset_index(drop=True)
    ultima_valida = df.loc[df["precio_cierre"].notna(), "fecha"].max()
    if pd.isna(ultima_valida):
        raise ValueError("no hay ningún precio válido")
    sobrantes = df["fecha"] > ultima_valida
    return df.loc[~sobrantes].reset_index(drop=True), int(sobrantes.sum())


def descargar_catalogo(activos: pd.DataFrame, fecha_inicio: date):
    """Devuelve (precios, tabla_activos, fallos). Un activo con poca historia NO se excluye."""
    precios, filas_activos, fallos, recortes = [], [], [], {}
    for _, fila in activos.iterrows():
        ticker = fila["ticker"]
        try:
            df = _con_reintentos(descargar_precios_ticker, ticker, fecha_inicio)
            divisa = _con_reintentos(obtener_divisa_nativa, ticker)
            df, n_recortadas = _recortar_final_sin_precio(df)
        except Exception as e:
            print(f"FALLO {ticker}: {e}")
            fallos.append({"ticker": ticker, "error": str(e)})
            continue

        if n_recortadas:
            recortes[ticker] = n_recortadas
        df["divisa_original"] = divisa
        precios.append(df)
        filas_activos.append({
            "ticker": ticker,
            "nombre": fila["nombre"],
            "clase": fila["clase"],
            "divisa_original": divisa,
            "primera_fecha": str(df["fecha"].min()),
            "ultima_fecha": str(df["fecha"].max()),
            "n_observaciones": len(df),
        })
        print(f"OK {ticker} ({fila['nombre']}): {len(df)} filas ({df['fecha'].min()} a {df['fecha'].max()})")
        time.sleep(0.3)  # no saturar a Yahoo

    if recortes:
        print(f"\nAVISO: se descartaron filas finales sin precio en {len(recortes)} tickers: {recortes}")

    if not precios:
        return pd.DataFrame(), pd.DataFrame(), fallos
    return pd.concat(precios, ignore_index=True), pd.DataFrame(filas_activos), fallos


def descargar_fx(divisas_activos, fecha_inicio: date) -> pd.DataFrame:
    divisas = (set(divisas_activos) | set(DIVISAS_BASE_APP)) - {"USD"}
    partes = []
    for divisa in sorted(divisas):
        df = _con_reintentos(descargar_tasa_fx_vs_usd, divisa, fecha_inicio)
        df = df.copy()
        df["divisa"] = divisa
        df["fecha"] = pd.to_datetime(df["fecha"]).dt.strftime("%Y-%m-%d")
        partes.append(df[["divisa", "fecha", "tasa_divisa_por_usd"]])
        print(f"OK FX {divisa}: {len(df)} filas")
    return pd.concat(partes, ignore_index=True)


def descargar_rf(fecha_inicio: date) -> pd.DataFrame:
    partes = []
    for divisa in DIVISAS_BASE_APP:
        series = _con_reintentos(descargar_tasas_libres_riesgo, divisa, fecha_inicio)
        for nombre, df in series.items():
            d = df.copy()
            d["fecha"] = d["fecha"].astype(str)
            d.insert(0, "serie", nombre)
            d.insert(0, "divisa", divisa)
            partes.append(d[["divisa", "serie", "fecha", "tasa_decimal"]])
            print(f"OK tasa {divisa}/{nombre}: {len(d)} filas")
    return pd.concat(partes, ignore_index=True)


def validar(precios, fallos, tasas_rf, max_fallos, hoy):
    errores, avisos = [], []

    if len(fallos) > max_fallos:
        errores.append(
            f"{len(fallos)} tickers fallaron (máximo permitido: {max_fallos}): "
            f"{[f['ticker'] for f in fallos]}"
        )

    malos = precios[precios["precio_cierre"].isna() | (precios["precio_cierre"] <= 0)]
    if not malos.empty:
        resumen = malos.groupby("ticker")["fecha"].agg(["count", "min", "max"])
        detalle = "; ".join(
            f"{t}: {int(r['count'])} filas ({r['min']} a {r['max']})"
            for t, r in resumen.iterrows()
        )
        errores.append(f"Hay precios vacíos o no positivos: {detalle}")
        print(malos.head(20).to_string())

    ultima = precios["fecha"].max()
    if (hoy - ultima).days > MAX_DIAS_DESFASE:
        errores.append(f"Último dato {ultima}: más de {MAX_DIAS_DESFASE} días de desfase")

    por_ticker = precios.groupby("ticker")["fecha"].max()
    atrasados = por_ticker[por_ticker < ultima - timedelta(days=MAX_DIAS_DESFASE)]
    if not atrasados.empty:
        errores.append(f"Tickers con datos atrasados: {list(atrasados.index)}")

    for divisa in DIVISAS_BASE_APP:
        for serie in SERIES_RF:
            sel = tasas_rf[(tasas_rf["divisa"] == divisa) & (tasas_rf["serie"] == serie)]
            if sel.empty:
                errores.append(f"Falta la tasa libre de riesgo {divisa}/{serie}")

    ordenado = precios.sort_values(["ticker", "fecha"])
    saltos = ordenado.groupby("ticker")["precio_cierre"].apply(
        lambda s: s.pct_change(fill_method=None).abs().max()
    )
    sospechosos = saltos[saltos > SALTO_DIARIO_SOSPECHOSO]
    if not sospechosos.empty:
        avisos.append(
            f"Saltos diarios > {SALTO_DIARIO_SOSPECHOSO:.0%} (revisar splits/errores): "
            f"{sospechosos.round(2).to_dict()}"
        )
    return errores, avisos


def escribir_bd(ruta_tmp, precios, tabla_activos, fx, tasas_rf, metadatos):
    inicializar_bd(ruta_tmp)       # misma tabla 'precios' que usa el resto del proyecto
    guardar_precios(precios, ruta_tmp)
    con = sqlite3.connect(ruta_tmp)
    try:
        tabla_activos.to_sql("activos", con, if_exists="replace", index=False)
        fx.to_sql("fx", con, if_exists="replace", index=False)
        tasas_rf.to_sql("tasas_rf", con, if_exists="replace", index=False)
        pd.DataFrame(list(metadatos.items()), columns=["clave", "valor"]).to_sql(
            "metadatos", con, if_exists="replace", index=False
        )
        con.commit()
    finally:
        con.close()


def main():
    parser = argparse.ArgumentParser(description="Prepara el catálogo de precios (SQLite).")
    parser.add_argument("--ruta-activos", default="catalogo/activos.csv")
    parser.add_argument("--salida", default="data/catalogo.db")
    parser.add_argument("--fecha-inicio", default="2018-01-01")
    parser.add_argument("--max-fallos", type=int, default=0)
    args = parser.parse_args()

    fecha_inicio = date.fromisoformat(args.fecha_inicio)
    activos = leer_catalogo(args.ruta_activos)
    print(f"Catálogo: {len(activos)} activos ({activos['clase'].value_counts().to_dict()}), "
          f"desde {fecha_inicio}\n")

    precios, tabla_activos, fallos = descargar_catalogo(activos, fecha_inicio)
    if precios.empty:
        sys.exit("No se descargó ningún precio. No se escribe nada.")

    fx = descargar_fx(tabla_activos["divisa_original"].unique(), fecha_inicio)
    tasas_rf = descargar_rf(fecha_inicio)

    hoy = date.today()
    errores, avisos = validar(precios, fallos, tasas_rf, args.max_fallos, hoy)
    for aviso in avisos:
        print(f"\nAVISO: {aviso}")

    if errores:
        print("\nVALIDACIÓN FALLIDA — no se sustituye el catálogo anterior:")
        for error in errores:
            print(f" - {error}")
        sys.exit(1)

    salida = Path(args.salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(salida) + ".tmp")
    if tmp.exists():
        tmp.unlink()

    metadatos = {
        "fecha_actualizacion": hoy.isoformat(),
        "fecha_inicio_catalogo": fecha_inicio.isoformat(),
        "ultima_fecha_datos": str(precios["fecha"].max()),
        "n_activos": str(len(tabla_activos)),
        "n_filas_precios": str(len(precios)),
        "tickers_fallidos": ",".join(f["ticker"] for f in fallos),
        "fuente": "Yahoo Finance (yfinance) y FRED",
    }
    escribir_bd(str(tmp), precios, tabla_activos, fx, tasas_rf, metadatos)
    os.replace(tmp, salida)
    print(f"\nCatálogo escrito en {salida} ({len(tabla_activos)} activos, "
          f"{len(precios)} filas, último dato {metadatos['ultima_fecha_datos']})")


if __name__ == "__main__":
    main()