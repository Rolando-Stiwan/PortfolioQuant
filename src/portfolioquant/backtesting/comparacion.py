"""
comparacion.py

Compara, para un universo de activos dado, todos los metodos y estimadores en el
backtesting walk-forward. Para cada perfil devuelve un ranking por Sharpe fuera de
muestra con su error tipico y una lectura estadistica:
- si cada alternativa se distingue o no del mejor,
- si supera, empata o pierde frente a 1/N (el benchmark).

La incertidumbre se mide con bootstrap por bloques sobre los retornos diarios en
exceso de la tasa libre de riesgo, con los mismos remuestreos para todas las
estrategias (comparacion pareada).
"""

import numpy as np
import pandas as pd

from portfolioquant.backtesting.metricas import DIAS_ANUALES
from portfolioquant.backtesting.walk_forward import ejecutar_backtest
from portfolioquant.optimizacion.markowitz import PERFILES

ESTIMADORES_POR_DEFECTO = ("historico", "shrinkage", "black_litterman")
_NOMBRE_ESTIMADOR = {
    "historico": "histórico", "shrinkage": "shrinkage", "black_litterman": "Black-Litterman",
}


def _etiqueta_estimador(metodo: str, estimador: str) -> str:
    """1/N, Risk Parity y minima varianza no usan las medias: solo importa la covarianza."""
    if metodo == "1/N":
        return "—"
    if metodo in ("Risk Parity", "Markowitz min. varianza"):
        return "cov. histórica" if estimador == "historico" else "cov. shrinkage"
    return _NOMBRE_ESTIMADOR[estimador]


def _extraer_pesos(res: dict, metodo: str, perfil: str):
    """
    Pesos por rebalanceo de (metodo, perfil) dentro del resultado de ejecutar_backtest.
    Punto unico a adaptar segun como walk_forward.py devuelva los pesos.
    Supone res["pesos"] como dict con clave (metodo, perfil); si no existe, devuelve None.
    """
    pesos = res.get("pesos")
    if isinstance(pesos, dict):
        return pesos.get((metodo, perfil))
    return None


def _indices_bootstrap(n_dias: int, longitud_bloque: int, n_remuestreos: int, rng) -> np.ndarray:
    """Indices de un bootstrap circular por bloques (preserva la autocorrelacion corta)."""
    n_bloques = int(np.ceil(n_dias / longitud_bloque))
    inicios = rng.integers(0, n_dias, size=(n_remuestreos, n_bloques))
    indices = (inicios[:, :, None] + np.arange(longitud_bloque)[None, None, :]) % n_dias
    return indices.reshape(n_remuestreos, -1)[:, :n_dias]


def _sharpes(exceso: np.ndarray) -> np.ndarray:
    """Sharpe anualizado de cada columna de una matriz (dias x estrategias)."""
    return exceso.mean(axis=0) / exceso.std(axis=0, ddof=1) * np.sqrt(DIAS_ANUALES)


def sharpes_bootstrap(exceso: np.ndarray, indices: np.ndarray) -> np.ndarray:
    """Matriz (remuestreos x estrategias) de Sharpes sobre los remuestreos."""
    return np.vstack([_sharpes(exceso[idx]) for idx in indices])


def comparar_metodos(retornos_diarios: pd.DataFrame, tasas_rf: dict,
                     ticker_renta_fija: str, precios_mensuales: pd.DataFrame,
                     bl_parametros: dict, anios_entrenamiento: int = 3,
                     meses_rebalanceo: int = 3, fracciones_rango: dict = None,
                     costo_transaccion_bps: float = 0.0,
                     estimadores=ESTIMADORES_POR_DEFECTO, longitud_bloque: int = 21,
                     n_remuestreos: int = 1000, nivel_confianza: float = 0.95,
                     semilla: int = 42, verbose: bool = True) -> dict:
    """
    Ejecuta el backtest con cada estimador y arma, por perfil, el ranking de todas
    las estrategias candidatas (1/N, Risk Parity, y los puntos de Markowitz).

    Columnas del ranking: perfil, ranking, metodo, estimador, sharpe, error_tipico
    (bootstrap), retorno_anual, volatilidad, max_drawdown, rotacion_anual,
    veredicto_vs_mejor ("mejor" / "empate estadistico" / "peor que el mejor") y
    vs_1N ("benchmark" / "mejor que 1/N" / "indistinguible de 1/N" / "peor que 1/N").

    Devuelve ademas "candidatas": dict {(perfil, metodo, etiqueta_estimador): {"serie",
    "metricas", "pesos"}} con los retornos diarios, las metricas y los pesos por
    rebalanceo de cada estrategia (insumo del modulo de exportacion).

    Limites: el ranking usa un unico periodo de prueba, y el contraste contra "el mejor"
    no corrige la seleccion entre muchas candidatas (el ganador tiende a parecer mejor
    de lo que es): "empate estadistico" significa que no se puede separar, no que sean iguales.
    """
    backtests = {}
    for est in estimadores:
        if verbose:
            print(f"  Backtest con estimador: {est}")
        backtests[est] = ejecutar_backtest(
            retornos_diarios, tasas_rf, ticker_renta_fija, estimador=est,
            precios_mensuales=precios_mensuales, anios_entrenamiento=anios_entrenamiento,
            meses_rebalanceo=meses_rebalanceo, fracciones_rango=fracciones_rango,
            bl_parametros=bl_parametros, costo_transaccion_bps=costo_transaccion_bps,
            verbose=False,
        )

    # Candidatas unicas: (perfil, metodo, etiqueta de estimador)
    candidatas = {}
    for est, res in backtests.items():
        resumen = res["resumen"].set_index(["metodo", "perfil"])
        for (metodo, perfil) in res["retornos"].columns:
            clave = (perfil, metodo, _etiqueta_estimador(metodo, est))
            if clave in candidatas:
                continue
            candidatas[clave] = {
                "serie": res["retornos"][(metodo, perfil)],
                "metricas": resumen.loc[(metodo, perfil)],
                "pesos": _extraer_pesos(res, metodo, perfil),
            }

    # Tasa libre de riesgo diaria en el periodo de prueba
    dias = next(iter(candidatas.values()))["serie"].index
    rf_df = tasas_rf["corto_plazo"]
    rf_serie = pd.Series(rf_df["tasa_decimal"].values,
                         index=pd.to_datetime(rf_df["fecha"])).sort_index()
    rf_diaria = (rf_serie.reindex(rf_serie.index.union(dias)).ffill()
                 .reindex(dias).fillna(0.0) / DIAS_ANUALES)

    rng = np.random.default_rng(semilla)
    indices = _indices_bootstrap(len(dias), longitud_bloque, n_remuestreos, rng)
    alfa = 1.0 - nivel_confianza

    filas = []
    for perfil in PERFILES:
        grupo = [(k, v) for k, v in candidatas.items() if k[0] in (perfil, "todos")]
        exceso = np.column_stack([(v["serie"] - rf_diaria).values for _, v in grupo])
        sharpe = _sharpes(exceso)
        boot = sharpes_bootstrap(exceso, indices)
        error_tipico = boot.std(axis=0, ddof=1)

        i_mejor = int(np.argmax(sharpe))
        i_1n = next(i for i, (k, _) in enumerate(grupo) if k[1] == "1/N")
        dif_mejor_inf = np.quantile(boot[:, [i_mejor]] - boot, alfa / 2, axis=0)
        dif_1n = boot - boot[:, [i_1n]]
        dif_1n_inf = np.quantile(dif_1n, alfa / 2, axis=0)
        dif_1n_sup = np.quantile(dif_1n, 1 - alfa / 2, axis=0)

        orden = np.argsort(-sharpe)
        for posicion, i in enumerate(orden, start=1):
            (_, metodo, etiqueta), datos = grupo[i]
            if i == i_mejor:
                veredicto = "mejor"
            elif dif_mejor_inf[i] > 0:
                veredicto = "peor que el mejor"
            else:
                veredicto = "empate estadistico"
            if i == i_1n:
                vs_1n = "benchmark"
            elif dif_1n_inf[i] > 0:
                vs_1n = "mejor que 1/N"
            elif dif_1n_sup[i] < 0:
                vs_1n = "peor que 1/N"
            else:
                vs_1n = "indistinguible de 1/N"
            m = datos["metricas"]
            filas.append({
                "perfil": perfil, "ranking": posicion, "metodo": metodo,
                "estimador": etiqueta, "sharpe": float(sharpe[i]),
                "error_tipico": float(error_tipico[i]),
                "retorno_anual": float(m["retorno_anual"]),
                "volatilidad": float(m["volatilidad"]),
                "max_drawdown": float(m["max_drawdown"]),
                "rotacion_anual": float(m["rotacion_anual"]),
                "veredicto_vs_mejor": veredicto, "vs_1N": vs_1n,
            })

    return {
        "ranking": pd.DataFrame(filas),
        "candidatas": candidatas,
        "backtests": backtests,
        "periodo_prueba": next(iter(backtests.values()))["periodo_prueba"],
        "n_rebalanceos": len(next(iter(backtests.values()))["fechas_rebalanceo"]),
    }