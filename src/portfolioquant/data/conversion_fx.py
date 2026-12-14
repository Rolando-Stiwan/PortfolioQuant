from datetime import date

import pandas as pd
import yfinance as yf


DIVISAS_BASE_CONTRA_USD = {"EUR", "GBP", "AUD", "NZD"}


def obtener_par_fx_estandar(divisa: str) -> tuple[str, bool]:
    if divisa in DIVISAS_BASE_CONTRA_USD:
        return f"{divisa}USD=X", True
    else:
        return f"USD{divisa}=X", False


def descargar_tasa_fx_vs_usd(divisa: str, fecha_inicio: date) -> pd.DataFrame:
    ticker_par, invertir = obtener_par_fx_estandar(divisa)
    hist = yf.Ticker(ticker_par).history(start=fecha_inicio.isoformat(), auto_adjust=True)
    if hist.empty:
        raise ValueError(f"yfinance no devolvió datos para el par {ticker_par}")

    df = hist[["Close"]].reset_index()
    df.columns = ["fecha", "valor_par"]
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.tz_localize(None)  # datetime64, sin timezone

    if invertir:
        df["tasa_divisa_por_usd"] = 1 / df["valor_par"]
    else:
        df["tasa_divisa_por_usd"] = df["valor_par"]

    return df[["fecha", "tasa_divisa_por_usd"]].sort_values("fecha")


def convertir_a_divisa_base(df_precios: pd.DataFrame, divisa_base: str,
                            tasas_fx: dict | None = None) -> pd.DataFrame:
    """
    Convierte los precios a la divisa base.
    tasas_fx: opcional, {divisa: DataFrame(fecha, tasa_divisa_por_usd)} ya cargado (p. ej. del
    catálogo). Si es None, descarga los tipos de cambio de Yahoo como hasta ahora.
    """
    df_precios = df_precios.copy()
    df_precios["fecha"] = pd.to_datetime(df_precios["fecha"])  # asegurar datetime64

    divisas_presentes = set(df_precios["divisa_original"].unique()) | {divisa_base}
    divisas_no_usd = divisas_presentes - {"USD"}

    if tasas_fx is None:
        fecha_inicio = df_precios["fecha"].min().date()
        tasas_por_divisa = {
            divisa: descargar_tasa_fx_vs_usd(divisa, fecha_inicio) for divisa in divisas_no_usd
        }
    else:
        faltan = divisas_no_usd - set(tasas_fx)
        if faltan:
            raise ValueError(f"Faltan tipos de cambio para: {sorted(faltan)}")
        tipo_fecha = df_precios["fecha"].dtype  # misma resolución de fecha para merge_asof
        tasas_por_divisa = {}
        for divisa in divisas_no_usd:
            tasa = tasas_fx[divisa].copy()
            tasa["fecha"] = pd.to_datetime(tasa["fecha"]).astype(tipo_fecha)
            tasas_por_divisa[divisa] = tasa.sort_values("fecha")

    df_resultado = []

    for divisa_original, grupo in df_precios.groupby("divisa_original"):
        grupo = grupo.sort_values("fecha").copy()

        if divisa_original == divisa_base:
            grupo["precio_cierre_base"] = grupo["precio_cierre"]
            df_resultado.append(grupo)
            continue

        if divisa_original != "USD":
            tasa_origen = tasas_por_divisa[divisa_original]
            grupo = pd.merge_asof(grupo, tasa_origen, on="fecha", direction="backward")
            grupo["precio_usd"] = grupo["precio_cierre"] / grupo["tasa_divisa_por_usd"]
            grupo = grupo.drop(columns=["tasa_divisa_por_usd"])
        else:
            grupo["precio_usd"] = grupo["precio_cierre"]

        if divisa_base != "USD":
            tasa_destino = tasas_por_divisa[divisa_base]
            grupo = pd.merge_asof(grupo, tasa_destino, on="fecha", direction="backward")
            grupo["precio_cierre_base"] = grupo["precio_usd"] * grupo["tasa_divisa_por_usd"]
        else:
            grupo["precio_cierre_base"] = grupo["precio_usd"]

        df_resultado.append(grupo)

    resultado = pd.concat(df_resultado, ignore_index=True).sort_values(["ticker", "fecha"])
    resultado["fecha"] = resultado["fecha"].dt.date  # volver a date para consistencia con el resto del pipeline
    return resultado