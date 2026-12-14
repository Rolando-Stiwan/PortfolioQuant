"""
exportar.py

Exporta los resultados del backtesting y de la optimizacion sobre muestra completa
a CSV para Power BI.
Formato: separador ';', decimal ',', utf-8-sig, tablas en formato largo.
"""

from pathlib import Path

import pandas as pd

from portfolioquant.optimizacion.markowitz import PERFILES

Z_95 = 1.96  # IC95% aproximado: Sharpe +/- 1.96 * error tipico

_NOMBRE_PUNTO_MARKOWITZ = {
    "minima_varianza": "Markowitz min. varianza",
    "maximo_sharpe": "Markowitz max. Sharpe",
    "punto_perfil": "Markowitz perfil",
}


def _guardar_csv(df: pd.DataFrame, carpeta, nombre: str) -> Path:
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{nombre}.csv"
    df.to_csv(ruta, sep=";", decimal=",", encoding="utf-8-sig",
              index=False, date_format="%Y-%m-%d")
    return ruta


def _perfiles_de(perfil: str) -> list:
    """1/N viene con perfil 'todos': se replica en cada perfil para poder compararlo."""
    return list(PERFILES) if perfil == "todos" else [perfil]


# ---------------------------------------------------------------- backtest

def tabla_ranking_metodos(comparacion: dict) -> pd.DataFrame:
    ranking = comparacion["ranking"].copy()
    ranking["sharpe_ic95_inf"] = ranking["sharpe"] - Z_95 * ranking["error_tipico"]
    ranking["sharpe_ic95_sup"] = ranking["sharpe"] + Z_95 * ranking["error_tipico"]
    return ranking


def tabla_valor_acumulado(comparacion: dict) -> pd.DataFrame:
    """Valor de cada estrategia en base 100, partiendo de la fecha del primer rebalanceo."""
    primer_backtest = next(iter(comparacion["backtests"].values()))
    fecha_base = pd.Timestamp(primer_backtest["fechas_rebalanceo"][0])

    partes = []
    for (perfil, metodo, estimador), datos in comparacion["candidatas"].items():
        serie = datos["serie"]
        valor = 100.0 * (1.0 + serie).cumprod()
        fechas = [fecha_base] + list(valor.index)
        valores = [100.0] + list(valor.values)
        for p in _perfiles_de(perfil):
            partes.append(pd.DataFrame({
                "fecha": fechas, "perfil": p, "metodo": metodo,
                "estimador": estimador, "valor": valores,
            }))
    return pd.concat(partes, ignore_index=True)


def tabla_pesos_rebalanceo(comparacion: dict) -> pd.DataFrame:
    """Pesos objetivo por fecha de rebalanceo, en formato largo."""
    partes = []
    for (perfil, metodo, estimador), datos in comparacion["candidatas"].items():
        pesos = datos["pesos"]
        if pesos is None:
            raise ValueError(f"Sin pesos para {(perfil, metodo, estimador)}: "
                             "revisa _extraer_pesos en comparacion.py")
        largo = (pesos.rename_axis("fecha_rebalanceo").reset_index()
                 .melt(id_vars="fecha_rebalanceo", var_name="ticker", value_name="peso"))
        for p in _perfiles_de(perfil):
            parte = largo.copy()
            parte.insert(1, "perfil", p)
            parte.insert(2, "metodo", metodo)
            parte.insert(3, "estimador", estimador)
            partes.append(parte)
    return pd.concat(partes, ignore_index=True)


def exportar_resultados_backtest(comparacion: dict, carpeta="resultados") -> dict:
    """Escribe las tablas que salen de comparar_metodos. Devuelve {nombre: ruta}."""
    tablas = {
        "ranking_metodos": tabla_ranking_metodos(comparacion),
        "valor_acumulado": tabla_valor_acumulado(comparacion),
        "pesos_rebalanceo": tabla_pesos_rebalanceo(comparacion),
    }
    return {nombre: _guardar_csv(df, carpeta, nombre) for nombre, df in tablas.items()}


# ---------------------------------------------------------- muestra completa

def tabla_frontera_eficiente(resultados_markowitz: dict) -> pd.DataFrame:
    partes = []
    for perfil, r in resultados_markowitz.items():
        frontera = r["frontera"][["retorno", "volatilidad", "sharpe"]].copy()
        frontera.insert(0, "perfil", perfil)
        partes.append(frontera)
    return pd.concat(partes, ignore_index=True)


def _fila_punto(perfil: str, metodo: str, m: dict) -> dict:
    return {"perfil": perfil, "metodo": metodo, "retorno": m["retorno"],
            "volatilidad": m["volatilidad"], "sharpe": m["sharpe"],
            "clase_srri": m["clase_srri"]}


def tabla_puntos_muestra_completa(resultados_markowitz: dict, resultados_risk_parity: dict,
                                  resultado_ew: dict) -> pd.DataFrame:
    filas = []
    for perfil in PERFILES:
        for clave, nombre in _NOMBRE_PUNTO_MARKOWITZ.items():
            filas.append(_fila_punto(perfil, nombre, resultados_markowitz[perfil][clave]))
        filas.append(_fila_punto(perfil, "Risk Parity", resultados_risk_parity[perfil]))
        filas.append(_fila_punto(perfil, "1/N", resultado_ew))
    return pd.DataFrame(filas)


def _pesos_largo(pesos: pd.Series, perfil: str, metodo: str) -> pd.DataFrame:
    return pd.DataFrame({"perfil": perfil, "metodo": metodo,
                         "ticker": list(pesos.index), "peso": pesos.values})


def tabla_pesos_muestra_completa(resultados_markowitz: dict, resultados_risk_parity: dict,
                                 resultado_ew: dict) -> pd.DataFrame:
    partes = []
    for perfil in PERFILES:
        for clave, nombre in _NOMBRE_PUNTO_MARKOWITZ.items():
            partes.append(_pesos_largo(resultados_markowitz[perfil][clave]["pesos"],
                                       perfil, nombre))
        partes.append(_pesos_largo(resultados_risk_parity[perfil]["pesos"],
                                   perfil, "Risk Parity"))
        partes.append(_pesos_largo(resultado_ew["pesos"], perfil, "1/N"))
    return pd.concat(partes, ignore_index=True)


def tabla_parametros(parametros: dict) -> pd.DataFrame:
    return pd.DataFrame({"parametro": list(parametros.keys()),
                         "valor": [str(v) for v in parametros.values()]})


def exportar_resultados_muestra_completa(resultados_markowitz: dict,
                                         resultados_risk_parity: dict,
                                         resultado_ew: dict, activos: pd.DataFrame,
                                         parametros: dict, carpeta="resultados") -> dict:
    """Escribe frontera, puntos, pesos, universo y parametros. Devuelve {nombre: ruta}."""
    tablas = {
        "frontera_eficiente": tabla_frontera_eficiente(resultados_markowitz),
        "puntos_muestra_completa": tabla_puntos_muestra_completa(
            resultados_markowitz, resultados_risk_parity, resultado_ew),
        "pesos_muestra_completa": tabla_pesos_muestra_completa(
            resultados_markowitz, resultados_risk_parity, resultado_ew),
        "universo": activos.reset_index(drop=True),
        "parametros": tabla_parametros(parametros),
    }
    return {nombre: _guardar_csv(df, carpeta, nombre) for nombre, df in tablas.items()}