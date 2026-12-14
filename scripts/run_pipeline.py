import cvxpy  # noqa: F401  (cargarlo primero evita un crash de OSQP en Windows)
from portfolioquant.config import ConfigCartera
from portfolioquant.data.tickers import leer_tickers
from portfolioquant.data.precios import descargar_universo, calcular_fecha_inicio
from portfolioquant.data.almacenamiento import inicializar_bd, guardar_precios, leer_precios
from portfolioquant.data.conversion_fx import convertir_a_divisa_base
from portfolioquant.data.tasas_libres_riesgo import descargar_tasas_libres_riesgo
from portfolioquant.estimadores.retornos import calcular_retornos_diarios, calcular_retornos_mensuales
from portfolioquant.estimadores.historico import estimar_historico
from portfolioquant.estimadores.shrinkage import estimar_shrinkage
from portfolioquant.estimadores.factorial import estimar_factorial
from portfolioquant.resultados.exportar import (exportar_resultados_backtest, exportar_resultados_muestra_completa,)

# --- Carga de configuración y universo de activos ---
config = ConfigCartera.desde_json("config.json")
activos = leer_tickers(config.ruta_tickers)

# --- Descarga y almacenamiento de precios ---
precios, excluidos = descargar_universo(activos, config.años_historico_descarga)

inicializar_bd()
guardar_precios(precios)

print(f"\nActivos con datos válidos: {precios['ticker'].nunique()}")
print(f"Filas guardadas en SQLite: {len(precios)}")

if not excluidos.empty:
    print(f"\nActivos excluidos: {len(excluidos)}")
    print(excluidos)

precios_desde_bd = leer_precios()
print(f"\nFilas leídas desde SQLite: {len(precios_desde_bd)}")

# --- Conversión a divisa base ---
precios_convertidos = convertir_a_divisa_base(precios, config.divisa_base)
print("\nPrecios convertidos a divisa base:")
print(precios_convertidos[["ticker", "fecha", "precio_cierre", "divisa_original", "precio_cierre_base"]].head(10))

# --- Tasas libres de riesgo ---
fecha_inicio_rf = calcular_fecha_inicio(config.años_historico_descarga)
tasas_rf = descargar_tasas_libres_riesgo(config.divisa_base, fecha_inicio_rf)

print("\nTasa libre de riesgo — largo plazo (Bund 10Y):")
print(tasas_rf["largo_plazo"].head())

print("\nTasa libre de riesgo — corto plazo (€STR):")
print(tasas_rf["corto_plazo"].head())

# --- Retornos ---
retornos_diarios = calcular_retornos_diarios(precios_convertidos)
retornos_mensuales = calcular_retornos_mensuales(precios_convertidos)

print("\nRetornos diarios (primeras filas):")
print(retornos_diarios.head())

print(f"\nTotal de retornos diarios calculados: {len(retornos_diarios)}")
print(f"Total de retornos mensuales calculados: {len(retornos_mensuales)}")

# --- Estimador histórico ---
resultado_historico = estimar_historico(retornos_diarios)

print("\nMedia histórica de retornos diarios (log):")
print(resultado_historico["media"])

print("\nMatriz de covarianza histórica (primeras filas/columnas):")
print(resultado_historico["covarianza"].iloc[:5, :5])

print(f"\nNúmero de observaciones usadas: {resultado_historico['n_observaciones']}")

# --- Estimador shrinkage (Ledoit-Wolf) ---
resultado_shrinkage = estimar_shrinkage(retornos_diarios)

print(f"\nParámetro de shrinkage estimado: {resultado_shrinkage['shrinkage']:.4f}")
print("\nMatriz de covarianza shrinkage (primeras filas/columnas):")
print(resultado_shrinkage["covarianza"].iloc[:5, :5])

# --- Estimador factorial (S&P 500 para equity, histórico para fixed_income) ---
fecha_inicio_factor = calcular_fecha_inicio(config.años_historico_descarga)
resultado_factorial = estimar_factorial(retornos_diarios, activos, fecha_inicio_factor)

print("\nBetas contra S&P 500 (solo equity):")
print(resultado_factorial["betas"])

print("\nMatriz de covarianza factorial híbrida (primeras filas/columnas):")
print(resultado_factorial["covarianza"].iloc[:5, :5])



# --- Estimador Black-Litterman (prior minima varianza + view momentum) ---
from portfolioquant.estimadores.black_litterman import (
    construir_precios_mensuales,
    estimar_black_litterman,
)

precios_mensuales_bl = construir_precios_mensuales(precios_convertidos)

resultado_bl = estimar_black_litterman(
    Sigma_shrinkage=resultado_shrinkage["covarianza"],
    precios_mensuales=precios_mensuales_bl,
    delta=config.bl_delta_aversion_riesgo,
    ventana_meses=config.bl_ventana_momentum_meses,
    lambda_amortiguacion=config.bl_lambda_amortiguacion,
    tau=config.bl_tau,
)

print(f"\nTercio superior momentum: {resultado_bl['view']['activos_top']}")
print(f"Tercio inferior momentum: {resultado_bl['view']['activos_bottom']}")
print(f"\nPesos minima varianza (prior):")
print(resultado_bl["w_minvar"])
print(f"\nRetornos esperados Black-Litterman (anuales):")
print(resultado_bl["mu_bl_anual"])





# --- Markowitz: rango de volatilidad factible por perfil (para calibrar objetivos) ---
import pandas as pd
from portfolioquant.estimadores.sharpe import obtener_tasa_libre_riesgo_actual
from portfolioquant.optimizacion.markowitz import (
    optimizar_markowitz,
    rango_volatilidad_perfiles,
)

from portfolioquant.optimizacion.universo import detectar_ticker_renta_fija

ticker_renta_fija = detectar_ticker_renta_fija(activos)
print(f"\nActivo de renta fija detectado: {ticker_renta_fija}")

mu_shrinkage = resultado_shrinkage["media"]
sigma_shrinkage = resultado_shrinkage["covarianza"]
rf_anual = obtener_tasa_libre_riesgo_actual(tasas_rf, serie="corto_plazo")

print("\nRango de volatilidad factible por perfil (anual):")
print(rango_volatilidad_perfiles(mu_shrinkage, sigma_shrinkage, ticker_renta_fija).round(4))

resumen = []
resultados_markowitz = {}
for nombre_perfil in ["conservador", "moderado", "agresivo"]:
    r = optimizar_markowitz(
        mu_shrinkage, sigma_shrinkage, nombre_perfil, rf_anual, ticker_renta_fija,
        fraccion_rango=config.fracciones_rango[nombre_perfil],
    )
    resultados_markowitz[nombre_perfil] = r
    for punto in ["minima_varianza", "maximo_sharpe", "punto_perfil"]:
        m = r[punto]
        resumen.append({
            "perfil": nombre_perfil, "punto": punto,
            "retorno": m["retorno"], "volatilidad": m["volatilidad"],
            "sharpe": m["sharpe"], "clase_srri": m["clase_srri"],
        })

print("\nResumen de los tres puntos por perfil (anual):")
print(pd.DataFrame(resumen).round(4).to_string(index=False))

for nombre_perfil, r in resultados_markowitz.items():
    print(f"\n--- {nombre_perfil}: pesos del punto del perfil ---")
    print(r["punto_perfil"]["pesos"].round(3))



# --- 1/N y Risk Parity, comparados con Markowitz (punto del perfil) ---
from portfolioquant.optimizacion.equal_weight import optimizar_equal_weight
from portfolioquant.optimizacion.risk_parity import optimizar_risk_parity

resultado_ew = optimizar_equal_weight(mu_shrinkage, sigma_shrinkage, rf_anual)
comparacion = [{
    "metodo": "1/N", "perfil": "todos",
    "retorno": resultado_ew["retorno"], "volatilidad": resultado_ew["volatilidad"],
    "sharpe": resultado_ew["sharpe"], "clase_srri": resultado_ew["clase_srri"],
    "peso_renta_fija": resultado_ew["pesos"][ticker_renta_fija],
    "desv_paridad": None,
}]

pesos_risk_parity = {}
resultados_risk_parity = {}
for nombre_perfil in ["conservador", "moderado", "agresivo"]:
    rp = optimizar_risk_parity(
        mu_shrinkage, sigma_shrinkage, nombre_perfil, rf_anual, ticker_renta_fija
    )
    pesos_risk_parity[nombre_perfil] = rp["pesos"]
    resultados_risk_parity[nombre_perfil] = rp
    mk = resultados_markowitz[nombre_perfil]["punto_perfil"]
    for metodo, m in [("Risk Parity", rp), ("Markowitz (punto perfil)", mk)]:
        comparacion.append({
            "metodo": metodo, "perfil": nombre_perfil,
            "retorno": m["retorno"], "volatilidad": m["volatilidad"],
            "sharpe": m["sharpe"], "clase_srri": m["clase_srri"],
            "peso_renta_fija": m["pesos"][ticker_renta_fija],
            "desv_paridad": rp["desviacion_max_contribucion"] if metodo == "Risk Parity" else None,
        })

print("\nComparación de métodos (anual):")
print(pd.DataFrame(comparacion).round(4).to_string(index=False))

print("\nPesos Risk Parity por perfil:")
print(pd.DataFrame(pesos_risk_parity).round(3))




# --- Backtesting walk-forward ---
from portfolioquant.backtesting.walk_forward import (
    ejecutar_backtest,
    tabla_sensibilidad_ventana,
)

parametros_bl = {
    "delta": config.bl_delta_aversion_riesgo,
    "ventana_meses": config.bl_ventana_momentum_meses,
    "lambda_amortiguacion": config.bl_lambda_amortiguacion,
    "tau": config.bl_tau,
}

print(f"\nBacktesting walk-forward — estimador: {config.bt_estimador}, "
      f"ventana {config.bt_anios_entrenamiento} años, "
      f"rebalanceo cada {config.bt_meses_rebalanceo} meses")
resultado_bt = ejecutar_backtest(
    retornos_diarios, tasas_rf, ticker_renta_fija,
    estimador=config.bt_estimador,
    precios_mensuales=precios_mensuales_bl,
    anios_entrenamiento=config.bt_anios_entrenamiento,
    meses_rebalanceo=config.bt_meses_rebalanceo,
    fracciones_rango=config.fracciones_rango,
    bl_parametros=parametros_bl,
    costo_transaccion_bps=config.bt_costo_transaccion_bps,
)

inicio_prueba, fin_prueba = resultado_bt["periodo_prueba"]
print(f"\nPeriodo fuera de muestra: {inicio_prueba.date()} a {fin_prueba.date()} "
      f"({len(resultado_bt['fechas_rebalanceo'])} rebalanceos)")
print(resultado_bt["resumen"].round(3).to_string(index=False))

print("\nSensibilidad del Sharpe a la ventana de entrenamiento (mismo periodo de prueba):")
sensibilidad = tabla_sensibilidad_ventana(
    retornos_diarios, tasas_rf, ticker_renta_fija,
    ventanas=tuple(config.bt_ventanas_sensibilidad),
    estimador=config.bt_estimador,
    precios_mensuales=precios_mensuales_bl,
    meses_rebalanceo=config.bt_meses_rebalanceo,
    fracciones_rango=config.fracciones_rango,
    bl_parametros=parametros_bl,
    costo_transaccion_bps=config.bt_costo_transaccion_bps,
)
print(
    sensibilidad.pivot_table(index=["metodo", "perfil"], columns="ventana_anios", values="sharpe")
    .round(3)
)




# --- Comparación de estimadores en el backtesting ---
filas_estimadores = []
for nombre_estimador in ["historico", "shrinkage", "black_litterman"]:
    print(f"\nBacktest con estimador: {nombre_estimador}")
    bt = ejecutar_backtest(
        retornos_diarios, tasas_rf, ticker_renta_fija,
        estimador=nombre_estimador,
        precios_mensuales=precios_mensuales_bl,
        anios_entrenamiento=config.bt_anios_entrenamiento,
        meses_rebalanceo=config.bt_meses_rebalanceo,
        fracciones_rango=config.fracciones_rango,
        bl_parametros=parametros_bl,
        costo_transaccion_bps=config.bt_costo_transaccion_bps,
        verbose=False,
    )
    r = bt["resumen"].copy()
    r.insert(0, "estimador", nombre_estimador)
    filas_estimadores.append(r)

comparacion_estimadores = pd.concat(filas_estimadores, ignore_index=True)
print("\nSharpe fuera de muestra por estimador:")
print(
    comparacion_estimadores[
        comparacion_estimadores["metodo"].isin(["Markowitz perfil", "Risk Parity", "1/N"])
    ]
    .pivot_table(index=["metodo", "perfil"], columns="estimador", values="sharpe")
    .round(3)
)




# --- Comparación de métodos y estimadores fuera de muestra (salida central) ---
from portfolioquant.backtesting.comparacion import comparar_metodos

print("\nComparación de métodos fuera de muestra (3 backtests, uno por estimador):")
comparacion = comparar_metodos(
    retornos_diarios, tasas_rf, ticker_renta_fija, precios_mensuales_bl, parametros_bl,
    anios_entrenamiento=config.bt_anios_entrenamiento,
    meses_rebalanceo=config.bt_meses_rebalanceo,
    fracciones_rango=config.fracciones_rango,
    costo_transaccion_bps=config.bt_costo_transaccion_bps,
)

columnas_ranking = [
    "ranking", "metodo", "estimador", "sharpe", "error_tipico",
    "volatilidad", "retorno_anual", "rotacion_anual", "veredicto_vs_mejor", "vs_1N",
]
for nombre_perfil in ["conservador", "moderado", "agresivo"]:
    print(f"\n--- Ranking fuera de muestra: perfil {nombre_perfil} ---")
    tabla_ranking = comparacion["ranking"]
    print(
        tabla_ranking[tabla_ranking["perfil"] == nombre_perfil][columnas_ranking]
        .round(3).to_string(index=False)
    )




rutas = exportar_resultados_backtest(comparacion, carpeta="resultados")

inicio_prueba_cmp, fin_prueba_cmp = comparacion["periodo_prueba"]
parametros_export = {
    "divisa_base": config.divisa_base,
    "años_historico_descarga": config.años_historico_descarga,
    "ticker_renta_fija": ticker_renta_fija,
    "tasa_libre_riesgo_anual": rf_anual,
    "backtest_anios_entrenamiento": config.bt_anios_entrenamiento,
    "backtest_meses_rebalanceo": config.bt_meses_rebalanceo,
    "backtest_costo_transaccion_bps": config.bt_costo_transaccion_bps,
    "fraccion_rango_conservador": config.fracciones_rango["conservador"],
    "fraccion_rango_moderado": config.fracciones_rango["moderado"],
    "fraccion_rango_agresivo": config.fracciones_rango["agresivo"],
    "bl_delta": config.bl_delta_aversion_riesgo,
    "bl_ventana_momentum_meses": config.bl_ventana_momentum_meses,
    "bl_lambda_amortiguacion": config.bl_lambda_amortiguacion,
    "bl_tau": config.bl_tau,
    "inicio_periodo_prueba": inicio_prueba_cmp.date(),
    "fin_periodo_prueba": fin_prueba_cmp.date(),
    "n_rebalanceos": comparacion["n_rebalanceos"],
}

rutas_muestra = exportar_resultados_muestra_completa(
    resultados_markowitz, resultados_risk_parity, resultado_ew, activos,
    parametros_export, carpeta="resultados",
)