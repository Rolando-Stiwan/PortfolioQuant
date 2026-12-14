import os
from datetime import date

import pandas as pd
from dotenv import load_dotenv
from fredapi import Fred


SERIES_RF_POR_DIVISA = {
    "EUR": {
        "largo_plazo": "IRLTLT01DEM156N",       # Bono soberano alemán 10Y, mensual
        "corto_plazo": "ECBESTRVOLWGTTRMDMNRT", # €STR (desde oct-2019)
        "corto_plazo_legado": "EONIARATE",      # EONIA (hasta dic-2021), usado para rellenar antes de €STR
    },
    "USD": {
        "largo_plazo": "DGS10",
        "corto_plazo": "SOFR",
        "corto_plazo_legado": None,  # SOFR ya cubre bien el histórico de USD, no necesita empalme
    },
}


def _obtener_cliente_fred() -> Fred:
    load_dotenv()
    api_key = os.getenv("FRED_API_KEY")
    if not api_key:
        raise ValueError("FRED_API_KEY no encontrada. Verifica tu archivo .env")
    return Fred(api_key=api_key)


def descargar_tasa_fred(serie_id: str, fecha_inicio: date) -> pd.DataFrame:
    fred = _obtener_cliente_fred()
    serie = fred.get_series(serie_id, observation_start=fecha_inicio.isoformat())

    if serie is None or serie.empty:
        raise ValueError(f"FRED no devolvió datos para la serie {serie_id}")

    df = serie.reset_index()
    df.columns = ["fecha", "valor_pct"]
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.date
    df["tasa_decimal"] = df["valor_pct"] / 100

    return df[["fecha", "tasa_decimal"]].dropna()


def descargar_tasa_corto_plazo_empalmada(
    serie_principal: str, serie_legado: str | None, fecha_inicio: date
) -> pd.DataFrame:
    """
    Descarga la tasa de corto plazo principal, y si hay una serie legado configurada,
    la usa para rellenar el período anterior al inicio de la serie principal.
    """
    df_principal = descargar_tasa_fred(serie_principal, fecha_inicio)

    if serie_legado is None:
        return df_principal

    fecha_inicio_principal = df_principal["fecha"].min()
    if fecha_inicio >= fecha_inicio_principal:
        # El histórico pedido ya empieza después de que la serie principal exista
        return df_principal

    df_legado = descargar_tasa_fred(serie_legado, fecha_inicio)
    df_legado_recorte = df_legado[df_legado["fecha"] < fecha_inicio_principal]

    df_empalmado = pd.concat([df_legado_recorte, df_principal], ignore_index=True)
    return df_empalmado.sort_values("fecha").reset_index(drop=True)


def descargar_tasas_libres_riesgo(divisa_base: str, fecha_inicio: date) -> dict[str, pd.DataFrame]:
    if divisa_base not in SERIES_RF_POR_DIVISA:
        raise ValueError(f"No hay series de tasa libre de riesgo configuradas para {divisa_base}")

    series = SERIES_RF_POR_DIVISA[divisa_base]
    return {
        "largo_plazo": descargar_tasa_fred(series["largo_plazo"], fecha_inicio),
        "corto_plazo": descargar_tasa_corto_plazo_empalmada(
            series["corto_plazo"], series["corto_plazo_legado"], fecha_inicio
        ),
    }