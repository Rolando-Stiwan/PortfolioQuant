"""
run_app.py

Pipeline reducido para la app: lee precios, tipos de cambio y tasas del catálogo
(data/catalogo.db) en lugar de descargarlos, y escribe los 8 CSV de resultados en la
carpeta indicada. No hace los backtests repetidos ni el estimador factorial de
run_pipeline.py: solo lo necesario para esos 8 CSV.

Uso (desde la raíz del proyecto, con el .venv activado):
    python scripts/run_app.py --config RUTA/config.json --tickers RUTA/tickers.txt \
        --fecha-inicio 2019-06-03 --salida RUTA/resultados

El config.json lleva los parámetros del usuario (divisa_base, fracciones_rango, bl_*, bt_*...)
y debe incluir años_ventana_covarianza, como tu config.json actual. run_app fija
ruta_tickers y años_historico_descarga a partir de los argumentos.

Código de salida: 0 = correcto; 1 = error (el mensaje queda en la última línea de stderr).
"""
import cvxpy  # noqa: F401  (cargarlo primero evita un crash de OSQP en Windows)

import argparse
import json
import math
import sys
import time
from dataclasses import fields
from datetime import date, timedelta

from portfolioquant.backtesting.comparacion import comparar_metodos
from portfolioquant.config import ConfigCartera
from portfolioquant.data.catalogo import (
    RUTA_CATALOGO_DEFAULT,
    leer_activos_catalogo,
    leer_fx_catalogo,
    leer_metadatos_catalogo,
    leer_precios_catalogo,
    leer_tasas_catalogo,
    seleccionar_activos,
)
from portfolioquant.data.conversion_fx import convertir_a_divisa_base
from portfolioquant.data.tickers import leer_tickers
from portfolioquant.estimadores.black_litterman import construir_precios_mensuales
from portfolioquant.estimadores.retornos import calcular_retornos_diarios
from portfolioquant.estimadores.sharpe import obtener_tasa_libre_riesgo_actual
from portfolioquant.estimadores.shrinkage import estimar_shrinkage
from portfolioquant.optimizacion.equal_weight import optimizar_equal_weight
from portfolioquant.optimizacion.markowitz import PERFILES, optimizar_markowitz
from portfolioquant.optimizacion.risk_parity import optimizar_risk_parity
from portfolioquant.optimizacion.universo import detectar_ticker_renta_fija
from portfolioquant.resultados.exportar import (
    exportar_resultados_backtest,
    exportar_resultados_muestra_completa,
)

ANIOS_PRUEBA_MINIMOS = 3  # años de prueba fuera de muestra, además de los de entrenamiento


def cargar_config(ruta_config: str, ruta_tickers: str, fecha_inicio: date,
                  ultima_fecha: date) -> ConfigCartera:
    with open(ruta_config, "r", encoding="utf-8") as f:
        datos = json.load(f)

    por_defecto = {campo.name: campo.default for campo in fields(ConfigCartera)}
    entrenamiento = datos.get("bt_anios_entrenamiento", por_defecto["bt_anios_entrenamiento"])
    minimo = entrenamiento + ANIOS_PRUEBA_MINIMOS
    limite = ultima_fecha - timedelta(days=round(minimo * 365.25))
    if fecha_inicio > limite:
        raise ValueError(
            f"La fecha de inicio {fecha_inicio} es demasiado tardía: con {entrenamiento} años de "
            f"entrenamiento y al menos {ANIOS_PRUEBA_MINIMOS} de prueba, debe ser {limite} o anterior."
        )
    anios_datos = (ultima_fecha - fecha_inicio).days / 365.25

    datos["ruta_tickers"] = ruta_tickers
    datos["años_historico_descarga"] = math.ceil(anios_datos)
    return ConfigCartera(**datos)


def ejecutar(args) -> None:
    fecha_inicio = date.fromisoformat(args.fecha_inicio)
    metadatos = leer_metadatos_catalogo(args.catalogo)
    ultima_fecha = date.fromisoformat(metadatos["ultima_fecha_datos"])

    config = cargar_config(args.config, args.tickers, fecha_inicio, ultima_fecha)

    # --- Universo: validación contra el catálogo ---
    activos = seleccionar_activos(
        leer_tickers(args.tickers), leer_activos_catalogo(args.catalogo), fecha_inicio
    )
    ticker_renta_fija = detectar_ticker_renta_fija(activos)
    print(f"Universo: {len(activos)} activos, datos del {fecha_inicio} al {ultima_fecha}")

    # --- Datos del catálogo ---
    precios = leer_precios_catalogo(activos["ticker"].tolist(), fecha_inicio, args.catalogo)
    divisas = set(precios["divisa_original"]) | {config.divisa_base}
    fx = leer_fx_catalogo(divisas, fecha_inicio, args.catalogo)
    precios_convertidos = convertir_a_divisa_base(precios, config.divisa_base, tasas_fx=fx)
    tasas_rf = leer_tasas_catalogo(config.divisa_base, fecha_inicio, args.catalogo)

    retornos_diarios = calcular_retornos_diarios(precios_convertidos)
    precios_mensuales_bl = construir_precios_mensuales(precios_convertidos)

    # --- Muestra completa: Markowitz, Risk Parity y 1/N (estimador shrinkage) ---
    resultado_shrinkage = estimar_shrinkage(retornos_diarios)
    mu_shrinkage = resultado_shrinkage["media"]
    sigma_shrinkage = resultado_shrinkage["covarianza"]
    rf_anual = obtener_tasa_libre_riesgo_actual(tasas_rf, serie="corto_plazo")

    resultados_markowitz, resultados_risk_parity = {}, {}
    for perfil in PERFILES:
        resultados_markowitz[perfil] = optimizar_markowitz(
            mu_shrinkage, sigma_shrinkage, perfil, rf_anual, ticker_renta_fija,
            fraccion_rango=config.fracciones_rango[perfil],
        )
        resultados_risk_parity[perfil] = optimizar_risk_parity(
            mu_shrinkage, sigma_shrinkage, perfil, rf_anual, ticker_renta_fija
        )
    resultado_ew = optimizar_equal_weight(mu_shrinkage, sigma_shrinkage, rf_anual)

    # --- Backtesting walk-forward: métodos x estimadores ---
    parametros_bl = {
        "delta": config.bl_delta_aversion_riesgo,
        "ventana_meses": config.bl_ventana_momentum_meses,
        "lambda_amortiguacion": config.bl_lambda_amortiguacion,
        "tau": config.bl_tau,
    }
    print("Backtesting walk-forward...")
    comparacion = comparar_metodos(
        retornos_diarios, tasas_rf, ticker_renta_fija, precios_mensuales_bl, parametros_bl,
        anios_entrenamiento=config.bt_anios_entrenamiento,
        meses_rebalanceo=config.bt_meses_rebalanceo,
        fracciones_rango=config.fracciones_rango,
        costo_transaccion_bps=config.bt_costo_transaccion_bps,
    )

    # --- Exportación ---
    inicio_prueba, fin_prueba = comparacion["periodo_prueba"]
    parametros_export = {
        "divisa_base": config.divisa_base,
        "fecha_inicio_datos": fecha_inicio,
        "fecha_fin_datos": ultima_fecha,
        "catalogo_fecha_actualizacion": metadatos["fecha_actualizacion"],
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
        "inicio_periodo_prueba": inicio_prueba.date(),
        "fin_periodo_prueba": fin_prueba.date(),
        "n_rebalanceos": comparacion["n_rebalanceos"],
    }
    exportar_resultados_backtest(comparacion, carpeta=args.salida)
    exportar_resultados_muestra_completa(
        resultados_markowitz, resultados_risk_parity, resultado_ew, activos,
        parametros_export, carpeta=args.salida,
    )
    print(f"Resultados escritos en {args.salida}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Pipeline reducido para la app (lee del catálogo).")
    parser.add_argument("--config", required=True, help="config.json con los parámetros del usuario")
    parser.add_argument("--tickers", required=True, help="tickers.txt (ticker,clase)")
    parser.add_argument("--fecha-inicio", required=True, help="AAAA-MM-DD, desde cuándo se toman los datos")
    parser.add_argument("--salida", required=True, help="carpeta donde se escriben los CSV")
    parser.add_argument("--catalogo", default=RUTA_CATALOGO_DEFAULT, help="ruta del catalogo.db")
    args = parser.parse_args()

    inicio = time.perf_counter()
    try:
        ejecutar(args)
    except (ValueError, FileNotFoundError, KeyError, json.JSONDecodeError, TypeError) as e:
        sys.exit(f"ERROR: {type(e).__name__}: {e}")
    print(f"Tiempo total: {time.perf_counter() - inicio:.1f} s")


if __name__ == "__main__":
    main()