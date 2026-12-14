"""
walk_forward.py

Backtesting walk-forward: en cada fecha de rebalanceo el modelo solo usa datos
hasta esa fecha (ventana movil de entrenamiento), construye las carteras de
cada metodo y perfil, y se mide su rendimiento en el periodo siguiente.
Las posiciones derivan con los precios entre rebalanceos (buy and hold).
"""

import numpy as np
import pandas as pd
from pandas.tseries.offsets import DateOffset

from portfolioquant.backtesting.metricas import DIAS_ANUALES, metricas_rendimiento
from portfolioquant.estimadores.black_litterman import estimar_black_litterman
from portfolioquant.estimadores.historico import estimar_historico
from portfolioquant.estimadores.shrinkage import estimar_shrinkage
from portfolioquant.optimizacion.equal_weight import optimizar_equal_weight
from portfolioquant.optimizacion.markowitz import PERFILES, optimizar_markowitz
from portfolioquant.optimizacion.risk_parity import optimizar_risk_parity

ESTIMADORES_DISPONIBLES = ("historico", "shrinkage", "black_litterman")


def _a_ancho(retornos_diarios: pd.DataFrame) -> pd.DataFrame:
    """Retornos log diarios en formato ancho (fecha x ticker), solo fechas completas."""
    df = retornos_diarios.copy()
    df["fecha"] = pd.to_datetime(df["fecha"])
    ancho = df.pivot(index="fecha", columns="ticker", values="retorno").sort_index()
    return ancho.dropna()


def generar_fechas_rebalanceo(fechas: pd.DatetimeIndex, anios_entrenamiento: int,
                               meses_rebalanceo: int, fecha_inicio_prueba=None) -> list:
    """
    Primera fecha: cuando la ventana de entrenamiento ya esta completa (o
    fecha_inicio_prueba). Despues, una cada meses_rebalanceo meses. Cada fecha es
    un dia de negociacion con al menos un dia posterior para medir el resultado.
    """
    minima = fechas[0] + DateOffset(years=anios_entrenamiento)
    primera = minima if fecha_inicio_prueba is None else pd.Timestamp(fecha_inicio_prueba)
    if primera < minima:
        raise ValueError("fecha_inicio_prueba deja la ventana de entrenamiento incompleta")

    objetivos, k = [], 0
    while True:
        objetivo = primera + DateOffset(months=k * meses_rebalanceo)
        if objetivo >= fechas[-1]:
            break
        objetivos.append(objetivo)
        k += 1
    posiciones = np.searchsorted(fechas.values, np.array(objetivos, dtype="datetime64[ns]"),
                                  side="left")
    return sorted({fechas[p] for p in posiciones if p < len(fechas) - 1})


def _estimar(estimador, ventana_ancho, precios_mensuales, fecha, bl):
    """mu diario y Sigma diaria del estimador elegido, con datos hasta 'fecha'."""
    largos = ventana_ancho.reset_index().melt(
        id_vars="fecha", var_name="ticker", value_name="retorno"
    )
    if estimador == "historico":
        r = estimar_historico(largos)
        return r["media"], r["covarianza"]

    shrinkage = estimar_shrinkage(largos)
    if estimador == "shrinkage":
        return shrinkage["media"], shrinkage["covarianza"]

    # black_litterman: mu de Black-Litterman con la covarianza de shrinkage
    resultado = estimar_black_litterman(
        shrinkage["covarianza"],
        precios_mensuales.loc[:fecha],
        delta=bl["delta"],
        ventana_meses=bl["ventana_meses"],
        lambda_amortiguacion=bl["lambda_amortiguacion"],
        tau=bl["tau"],
    )
    return resultado["mu_bl"], shrinkage["covarianza"]


def _simular(pesos_por_fecha: pd.DataFrame, retornos_simples: pd.DataFrame,
              costo_bps: float):
    """
    Retornos diarios de la cartera: pesos objetivo en cada rebalanceo, deriva con
    los precios hasta el siguiente. El coste de transaccion (bps sobre la rotacion)
    se descuenta del primer dia tras cada rebalanceo.
    Devuelve (serie de retornos diarios, rotacion media anual sin contar la compra inicial).
    """
    fechas_rebal = list(pesos_por_fecha.index)
    columnas = retornos_simples.columns
    w_deriva = np.zeros(len(columnas))
    retornos, indice, rotaciones = [], [], []

    for i, t in enumerate(fechas_rebal):
        w = pesos_por_fecha.loc[t].reindex(columnas).values
        rotacion = float(np.abs(w - w_deriva).sum())
        if i > 0:
            rotaciones.append(rotacion)

        t_siguiente = fechas_rebal[i + 1] if i + 1 < len(fechas_rebal) else retornos_simples.index[-1]
        periodo = retornos_simples.loc[(retornos_simples.index > t) & (retornos_simples.index <= t_siguiente)]

        posiciones = w * (1.0 - costo_bps / 10000.0 * rotacion)
        valor_previo = 1.0
        for dia, fila in periodo.iterrows():
            posiciones = posiciones * (1.0 + fila.values)
            valor = posiciones.sum()
            retornos.append(valor / valor_previo - 1.0)
            indice.append(dia)
            valor_previo = valor
        w_deriva = posiciones / posiciones.sum()

    serie = pd.Series(retornos, index=pd.DatetimeIndex(indice))
    anios = len(serie) / DIAS_ANUALES
    rotacion_anual = float(np.sum(rotaciones) / anios) if anios > 0 else 0.0
    return serie, rotacion_anual


def ejecutar_backtest(retornos_diarios: pd.DataFrame, tasas_rf: dict,
                       ticker_renta_fija: str, estimador: str = "shrinkage",
                       precios_mensuales: pd.DataFrame = None,
                       anios_entrenamiento: int = 3, meses_rebalanceo: int = 3,
                       fracciones_rango: dict = None, bl_parametros: dict = None,
                       costo_transaccion_bps: float = 0.0, n_puntos_frontera: int = 30,
                       fecha_inicio_prueba=None, verbose: bool = True) -> dict:
    """
    retornos_diarios: DataFrame largo (ticker, fecha, retorno log) de todo el historico.
    tasas_rf: dict de descargar_tasas_libres_riesgo (se usa "corto_plazo").
    estimador: "historico", "shrinkage" o "black_litterman".
    bl_parametros: dict con delta, ventana_meses, lambda_amortiguacion, tau
                   (solo para black_litterman, que ademas necesita precios_mensuales).

    Estrategias: 1/N (una vez, todos los perfiles), y por perfil: Risk Parity y los
    tres puntos de Markowitz (minima varianza, maximo Sharpe, punto del perfil).
    Devuelve {"resumen", "retornos", "pesos", "fechas_rebalanceo", ...}.
    """
    if estimador not in ESTIMADORES_DISPONIBLES:
        raise ValueError(f"Estimador no valido: {estimador}. Opciones: {ESTIMADORES_DISPONIBLES}")
    if estimador == "black_litterman" and (precios_mensuales is None or bl_parametros is None):
        raise ValueError("black_litterman requiere precios_mensuales y bl_parametros")

    ancho = _a_ancho(retornos_diarios)
    retornos_simples = np.exp(ancho) - 1.0
    fechas_rebal = generar_fechas_rebalanceo(
        ancho.index, anios_entrenamiento, meses_rebalanceo, fecha_inicio_prueba
    )

    rf_df = tasas_rf["corto_plazo"]
    rf_serie = pd.Series(rf_df["tasa_decimal"].values,
                         index=pd.to_datetime(rf_df["fecha"])).sort_index()

    def rf_en(fecha):
        valor = rf_serie.asof(fecha)
        return 0.0 if pd.isna(valor) else float(valor)

    pesos = {}

    def registrar(estrategia, fecha, serie_pesos):
        pesos.setdefault(estrategia, {})[fecha] = serie_pesos

    for i, t in enumerate(fechas_rebal):
        if verbose:
            print(f"  Rebalanceo {i + 1}/{len(fechas_rebal)}: {t.date()}")
        ventana = ancho.loc[(ancho.index > t - DateOffset(years=anios_entrenamiento))
                            & (ancho.index <= t)]
        mu, Sigma = _estimar(estimador, ventana, precios_mensuales, t, bl_parametros)
        rf_t = rf_en(t)

        registrar(("1/N", "todos"), t, optimizar_equal_weight(mu, Sigma, rf_t)["pesos"])
        for perfil in PERFILES:
            fraccion = None if fracciones_rango is None else fracciones_rango.get(perfil)
            mk = optimizar_markowitz(mu, Sigma, perfil, rf_t, ticker_renta_fija,
                                      fraccion_rango=fraccion, n_puntos=n_puntos_frontera)
            registrar(("Markowitz min. varianza", perfil), t, mk["minima_varianza"]["pesos"])
            registrar(("Markowitz max. Sharpe", perfil), t, mk["maximo_sharpe"]["pesos"])
            registrar(("Markowitz perfil", perfil), t, mk["punto_perfil"]["pesos"])
            rp = optimizar_risk_parity(mu, Sigma, perfil, rf_t, ticker_renta_fija)
            registrar(("Risk Parity", perfil), t, rp["pesos"])

    pesos_df = {e: pd.DataFrame(d).T.sort_index() for e, d in pesos.items()}

    dias_prueba = retornos_simples.index[retornos_simples.index > fechas_rebal[0]]
    rf_diaria = (rf_serie.reindex(rf_serie.index.union(dias_prueba)).ffill()
                 .reindex(dias_prueba).fillna(0.0) / DIAS_ANUALES)

    filas, retornos_estrategias = [], {}
    for (metodo, perfil), df_pesos in pesos_df.items():
        serie, rotacion_anual = _simular(df_pesos, retornos_simples, costo_transaccion_bps)
        retornos_estrategias[(metodo, perfil)] = serie
        fila = {"metodo": metodo, "perfil": perfil}
        fila.update(metricas_rendimiento(serie, rf_diaria, rotacion_anual))
        filas.append(fila)

    return {
        "resumen": pd.DataFrame(filas),
        "retornos": pd.DataFrame(retornos_estrategias),
        "pesos": pesos_df,
        "fechas_rebalanceo": fechas_rebal,
        "estimador": estimador,
        "anios_entrenamiento": anios_entrenamiento,
        "meses_rebalanceo": meses_rebalanceo,
        "periodo_prueba": (dias_prueba[0], dias_prueba[-1]),
    }


def tabla_sensibilidad_ventana(retornos_diarios: pd.DataFrame, tasas_rf: dict,
                                ticker_renta_fija: str, ventanas=(2, 3, 5),
                                **kwargs) -> pd.DataFrame:
    """
    Repite el backtest con distintas ventanas de entrenamiento sobre el MISMO periodo
    de prueba (el que permite la ventana mas larga), para que las filas sean comparables.
    kwargs: el resto de argumentos de ejecutar_backtest (sin anios_entrenamiento
    ni fecha_inicio_prueba).
    """
    ancho = _a_ancho(retornos_diarios)
    inicio_comun = ancho.index[0] + DateOffset(years=max(ventanas))
    partes = []
    for v in ventanas:
        res = ejecutar_backtest(retornos_diarios, tasas_rf, ticker_renta_fija,
                                anios_entrenamiento=v, fecha_inicio_prueba=inicio_comun,
                                verbose=False, **kwargs)
        r = res["resumen"].copy()
        r.insert(0, "ventana_anios", v)
        partes.append(r)
    return pd.concat(partes, ignore_index=True)