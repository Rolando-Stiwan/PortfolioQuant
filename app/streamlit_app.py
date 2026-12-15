"""streamlit_app.py — PortfolioQuant: formulario, cálculo en segundo plano y resultados."""
import time
from datetime import date, timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import catalogo_remoto
import ejecutor
from portfolioquant.data.catalogo import (
    TOLERANCIA_COBERTURA_DIAS,
    leer_activos_catalogo,
    leer_metadatos_catalogo,
)

st.set_page_config(page_title="PortfolioQuant", layout="wide")

PERFILES = ["conservador", "moderado", "agresivo"]
N_ACCIONES = 15
ANIOS_PRUEBA_MINIMOS = 3
RUTA_CATALOGO = ejecutor.RAIZ / "data" / "catalogo.db"


# ---------------------------------------------------------------- utilidades
@st.cache_data(show_spinner=False)
def cargar_catalogo(ruta: str, mtime: float):
    return leer_activos_catalogo(ruta), leer_metadatos_catalogo(ruta)


@st.cache_data(show_spinner=False)
def leer_csv(ruta: str) -> pd.DataFrame:
    return pd.read_csv(ruta, sep=";", decimal=",", encoding="utf-8-sig")


@st.cache_data(show_spinner=False)
def leer_parametros(ruta: str) -> pd.DataFrame:
    # parametros.csv usa punto decimal: se lee como texto y se muestra tal cual
    return pd.read_csv(ruta, sep=";", dtype=str, encoding="utf-8-sig")


def mostrar_altair(grafico) -> None:
    try:
        st.altair_chart(grafico, width="stretch")
    except TypeError:  # versiones antiguas de Streamlit
        st.altair_chart(grafico, use_container_width=True)


# ---------------------------------------------------------------- catálogo
with st.spinner("Comprobando el catálogo de datos…"):
    estado_catalogo = catalogo_remoto.actualizar_si_toca(
        RUTA_CATALOGO, aplazar=ejecutor.RUTA_CANDADO.exists()
    )

if not RUTA_CATALOGO.exists():
    st.error(f"No se encontró el catálogo: {RUTA_CATALOGO}. "
             "Genéralo con scripts/preparar_catalogo.py o inténtalo de nuevo en unos minutos.")
    if estado_catalogo["error"]:
        st.error(f"No se pudo descargar: {estado_catalogo['error']}")
    st.stop()
activos, meta = cargar_catalogo(str(RUTA_CATALOGO), RUTA_CATALOGO.stat().st_mtime)
ultima = date.fromisoformat(meta["ultima_fecha_datos"])

# ---------------------------------------------------------------- avisos fijos
st.title("PortfolioQuant")
st.warning(
    f"**Último dato del catálogo: {ultima}** (actualizado el {meta['fecha_actualizacion']}).\n\n"
    "- Es un **backtest histórico**, no una recomendación de inversión. "
    "Lo ocurrido en el pasado no garantiza resultados futuros.\n"
    "- **Sesgo de supervivencia:** el catálogo es una lista fija de activos que existen hoy; "
    "no incluye los que desaparecieron, lo que tiende a favorecer los resultados.\n"
    "- **Baja liquidez:** los ADR OTC (por ejemplo los que terminan en Y) se negocian poco y "
    "sus precios pueden ser menos fiables."
)
if estado_catalogo["error"]:
    st.warning(f"No se pudo actualizar el catálogo; se usan los datos anteriores "
               f"(actualizados el {meta['fecha_actualizacion']}). Detalle: {estado_catalogo['error']}")

# ---------------------------------------------------------------- formulario
st.sidebar.header("Tu cartera")
etiqueta = dict(zip(activos["ticker"], activos["ticker"] + " — " + activos["nombre"]))
acciones_cat = activos.loc[activos["clase"] == "equity", "ticker"].tolist()
renta_fija_cat = activos.loc[activos["clase"] == "fixed_income", "ticker"].tolist()

acciones = st.sidebar.multiselect(
    f"Acciones (elige {N_ACCIONES})", acciones_cat, format_func=etiqueta.get,
    max_selections=N_ACCIONES,
)
renta_fija = st.sidebar.selectbox("Renta fija (elige 1)", renta_fija_cat, format_func=etiqueta.get)
divisa = st.sidebar.radio("Divisa base", ["EUR", "USD"], horizontal=True)

# La fecha de inicio tiene tope: último dato - (años de entrenamiento + 3)
entren = st.session_state.get("p_entren", 3)
limite = ultima - timedelta(days=round((entren + ANIOS_PRUEBA_MINIMOS) * 365.25))
minimo = pd.to_datetime(activos["primera_fecha"]).min().date()
if limite < minimo:
    st.sidebar.error("Con esos años de entrenamiento no hay datos suficientes. Reduce el entrenamiento.")
    st.stop()
if "p_fecha" not in st.session_state:
    st.session_state["p_fecha"] = min(date(2019, 6, 3), limite)
elif not (minimo <= st.session_state["p_fecha"] <= limite):
    st.session_state["p_fecha"] = limite
fecha = st.sidebar.date_input(
    "Datos desde", min_value=minimo, max_value=limite, key="p_fecha",
    help=f"Como máximo {limite}: hacen falta {entren} años de entrenamiento y {ANIOS_PRUEBA_MINIMOS} de prueba.",
)

with st.sidebar.expander("Parámetros avanzados"):
    frac_cons = st.slider("Fracción de rango: conservador", 0.0, 1.0, 0.25, 0.05, key="p_fc")
    frac_mod = st.slider("Fracción de rango: moderado", 0.0, 1.0, 0.50, 0.05, key="p_fm")
    frac_agr = st.slider("Fracción de rango: agresivo", 0.0, 1.0, 0.75, 0.05, key="p_fa")
    bl_delta = st.number_input("Black-Litterman: aversión al riesgo", 0.1, 20.0, 2.5, 0.1, key="p_delta")
    bl_tau = st.number_input("Black-Litterman: tau", 0.001, 1.0, 0.05, 0.01, format="%.3f", key="p_tau")
    bl_lambda = st.number_input("Black-Litterman: amortiguación (0-1)", 0.05, 1.0, 0.5, 0.05, key="p_lambda")
    bl_ventana = st.number_input("Black-Litterman: ventana de momentum (meses)", 1, 36, 12, 1, key="p_vent")
    entren = st.number_input("Años de entrenamiento", 1, 5, 3, 1, key="p_entren")
    meses_reb = st.number_input("Meses entre rebalanceos", 1, 12, 3, 1, key="p_reb")
    costo_bps = st.number_input("Coste de transacción (puntos básicos)", 0.0, 100.0, 0.0, 1.0, key="p_costo")

# ---------------------------------------------------------------- validación previa
errores = []
if len(acciones) != N_ACCIONES:
    errores.append(f"Has elegido {len(acciones)} acciones; hacen falta {N_ACCIONES}.")
elegidos = acciones + [renta_fija]
sel = activos[activos["ticker"].isin(elegidos)]
tarde = sel.loc[pd.to_datetime(sel["primera_fecha"]).dt.date
                > fecha + timedelta(days=TOLERANCIA_COBERTURA_DIAS)]
if not tarde.empty:
    detalle = ", ".join(f"{t} (desde {p})" for t, p in zip(tarde["ticker"], tarde["primera_fecha"]))
    errores.append(f"Sin datos desde {fecha}: {detalle}. Elige otra fecha u otro activo.")

for e in errores:
    st.sidebar.warning(e)
if st.sidebar.button("Calcular", type="primary", disabled=bool(errores)):
    config = {
        "divisa_base": divisa,
        "años_ventana_covarianza": 2,
        "bl_ventana_momentum_meses": int(bl_ventana),
        "bl_lambda_amortiguacion": float(bl_lambda),
        "bl_tau": float(bl_tau),
        "bl_delta_aversion_riesgo": float(bl_delta),
        "fracciones_rango": {"conservador": frac_cons, "moderado": frac_mod, "agresivo": frac_agr},
        "bt_anios_entrenamiento": int(entren),
        "bt_meses_rebalanceo": int(meses_reb),
        "bt_costo_transaccion_bps": float(costo_bps),
        "bt_ventanas_sensibilidad": [int(entren)],
    }
    tickers = [(t, "equity") for t in acciones] + [(renta_fija, "fixed_income")]
    nuevo = ejecutor.lanzar(config, tickers, fecha.isoformat())
    if nuevo is None:
        st.sidebar.error("La app está ocupada con otro cálculo. Vuelve a intentarlo en unos minutos.")
    else:
        st.query_params["calculo"] = nuevo
        st.rerun()

# ---------------------------------------------------------------- estado del cálculo
id_calculo = st.query_params.get("calculo")
estado = ejecutor.leer_estado(id_calculo) if id_calculo else None

if id_calculo and estado is None:
    st.info("Ese cálculo ya no existe (los resultados se borran a la hora). Lanza uno nuevo.")
    st.query_params.clear()
    st.stop()
if estado is None:
    st.info("Elige 15 acciones y 1 de renta fija en la barra lateral y pulsa **Calcular**.")
    st.stop()
if estado["estado"] in ("error", "tiempo"):
    st.error(estado["mensaje"])
    st.stop()
if estado["estado"] == "corriendo":
    seg = int(time.time() - estado["inicio"])
    st.info(f"Calculando… {seg} s (máximo {ejecutor.LIMITE_SEG // 60} min). "
            "Puedes recargar la página: el cálculo sigue.")
    time.sleep(3)
    st.rerun()

# ---------------------------------------------------------------- resultados
carpeta = Path(estado["carpeta"])
ranking = leer_csv(str(carpeta / "ranking_metodos.csv"))
valor = leer_csv(str(carpeta / "valor_acumulado.csv"))
pesos_reb = leer_csv(str(carpeta / "pesos_rebalanceo.csv"))
frontera = leer_csv(str(carpeta / "frontera_eficiente.csv"))
puntos = leer_csv(str(carpeta / "puntos_muestra_completa.csv"))
pesos_mc = leer_csv(str(carpeta / "pesos_muestra_completa.csv"))
universo = leer_csv(str(carpeta / "universo.csv"))
parametros = leer_parametros(str(carpeta / "parametros.csv"))

perfil = st.radio("Perfil de riesgo", PERFILES, horizontal=True, key="perfil")
tabs = st.tabs(["Ranking", "Valor acumulado", "Pesos", "Frontera eficiente", "Universo", "Parámetros"])

# --- Ranking
with tabs[0]:
    d = ranking[ranking["perfil"] == perfil].sort_values("ranking").copy()
    cols_pct = ["retorno_anual", "volatilidad", "max_drawdown", "rotacion_anual"]
    d[cols_pct] = d[cols_pct] * 100
    vista = d[["ranking", "metodo", "estimador", "sharpe", "sharpe_ic95_inf", "sharpe_ic95_sup",
               "retorno_anual", "volatilidad", "max_drawdown", "rotacion_anual",
               "veredicto_vs_mejor", "vs_1N"]]
    st.dataframe(
        vista, hide_index=True,
        column_config={
            "ranking": "Puesto", "metodo": "Método", "estimador": "Estimador",
            "sharpe": st.column_config.NumberColumn("Sharpe", format="%.2f"),
            "sharpe_ic95_inf": st.column_config.NumberColumn("Sharpe IC95% inf.", format="%.2f"),
            "sharpe_ic95_sup": st.column_config.NumberColumn("Sharpe IC95% sup.", format="%.2f"),
            "retorno_anual": st.column_config.NumberColumn("Retorno anual", format="%.1f%%"),
            "volatilidad": st.column_config.NumberColumn("Volatilidad", format="%.1f%%"),
            "max_drawdown": st.column_config.NumberColumn("Caída máxima", format="%.1f%%"),
            "rotacion_anual": st.column_config.NumberColumn("Rotación anual", format="%.0f%%"),
            "veredicto_vs_mejor": "Frente al mejor", "vs_1N": "Frente a 1/N",
        },
    )
    st.caption("El intervalo del Sharpe es al 95%. Si dos métodos tienen intervalos que se solapan "
               "mucho, la diferencia entre ellos puede ser casualidad.")

# --- Valor acumulado
with tabs[1]:
    d = valor[valor["perfil"] == perfil].copy()
    d["fecha"] = pd.to_datetime(d["fecha"])
    d["serie"] = d["metodo"].where(d["estimador"] == "—", d["metodo"] + " (" + d["estimador"] + ")")
    series = sorted(d["serie"].unique())
    elegidas = st.multiselect("Series a mostrar", series, default=series, key="series_valor")
    if elegidas:
        tabla = d.pivot_table(index="fecha", columns="serie", values="valor", aggfunc="last")[elegidas]
        st.line_chart(tabla)
    st.caption("Base 100 al inicio del periodo de prueba.")

# --- Pesos
with tabs[2]:
    nombres = universo.set_index("ticker")["nombre"]
    st.subheader("Muestra completa")
    d = pesos_mc[pesos_mc["perfil"] == perfil]
    metodo_mc = st.selectbox("Método", sorted(d["metodo"].unique()), key="metodo_mc")
    d = d[d["metodo"] == metodo_mc].sort_values("peso", ascending=False).copy()
    d["nombre"] = d["ticker"].map(nombres)
    d["peso"] = d["peso"] * 100
    st.bar_chart(d[d["peso"] > 0.05].set_index("ticker")["peso"])
    st.dataframe(d[["ticker", "nombre", "peso"]], hide_index=True,
                 column_config={"peso": st.column_config.NumberColumn("Peso", format="%.1f%%")})

    st.subheader("Evolución en cada rebalanceo")
    d = pesos_reb[pesos_reb["perfil"] == perfil]
    c1, c2 = st.columns(2)
    metodo_rb = c1.selectbox("Método", sorted(d["metodo"].unique()), key="metodo_rb")
    d = d[d["metodo"] == metodo_rb]
    estimador_rb = c2.selectbox("Estimador", sorted(d["estimador"].unique()), key="estimador_rb")
    d = d[d["estimador"] == estimador_rb].copy()
    d["fecha_rebalanceo"] = pd.to_datetime(d["fecha_rebalanceo"]).dt.strftime("%Y-%m-%d")
    tabla = d.pivot_table(index="fecha_rebalanceo", columns="ticker", values="peso", aggfunc="last")
    tabla = tabla.loc[:, tabla.max() > 0.001]
    st.bar_chart(tabla)

# --- Frontera eficiente
with tabs[3]:
    fr = frontera[frontera["perfil"] == perfil].sort_values("volatilidad")
    pm = puntos[puntos["perfil"] == perfil]
    ejes_x = alt.X("volatilidad:Q", title="Volatilidad anual", axis=alt.Axis(format=".0%"),
                   scale=alt.Scale(zero=False))
    ejes_y = alt.Y("retorno:Q", title="Retorno anual", axis=alt.Axis(format=".0%"),
                   scale=alt.Scale(zero=False))
    linea = alt.Chart(fr).mark_line().encode(
        x=ejes_x, y=ejes_y,
        tooltip=[alt.Tooltip("volatilidad:Q", format=".1%"), alt.Tooltip("retorno:Q", format=".1%"),
                 alt.Tooltip("sharpe:Q", format=".2f")],
    )
    marcas = alt.Chart(pm).mark_point(size=140, filled=True).encode(
        x=ejes_x, y=ejes_y, color=alt.Color("metodo:N", title="Método"),
        tooltip=["metodo", alt.Tooltip("volatilidad:Q", format=".1%"),
                 alt.Tooltip("retorno:Q", format=".1%"), alt.Tooltip("sharpe:Q", format=".2f"),
                 "clase_srri"],
    )
    mostrar_altair((linea + marcas).properties(height=450))
    st.caption("Calculado con todos los datos a la vez (no es el backtest). "
               "La línea es la frontera eficiente; los puntos, cada método.")
    st.dataframe(pm[["metodo", "retorno", "volatilidad", "sharpe", "clase_srri"]], hide_index=True)

# --- Universo
with tabs[4]:
    st.dataframe(universo, hide_index=True,
                 column_config={"ticker": "Ticker", "clase": "Clase", "nombre": "Nombre",
                                "divisa_original": "Divisa original"})
    if "APNHY" in universo["ticker"].values:
        st.warning("**APNHY:** en torno al 38% de sus días el precio no cambia. "
                   "Es un valor poco negociado y sus estadísticas (volatilidad, correlaciones) "
                   "pueden salir distorsionadas.")

# --- Parámetros
with tabs[5]:
    st.dataframe(parametros, hide_index=True,
                 column_config={"parametro": "Parámetro", "valor": "Valor"})