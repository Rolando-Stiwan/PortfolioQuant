import numpy as np
import pandas as pd
import yfinance as yf

from portfolioquant.estimadores.historico import pivotear_retornos


def descargar_retornos_factor(fecha_inicio, fecha_fin=None) -> pd.DataFrame:
    ticker_factor = "^GSPC"
    hist = yf.Ticker(ticker_factor).history(start=fecha_inicio.isoformat(), auto_adjust=True)
    if hist.empty:
        raise ValueError(f"yfinance no devolvió datos para el factor {ticker_factor}")

    df = hist[["Close"]].reset_index()
    df.columns = ["fecha", "precio_factor"]
    df["fecha"] = df["fecha"].dt.date
    df["retorno_factor"] = np.log(df["precio_factor"] / df["precio_factor"].shift(1))

    return df.dropna(subset=["retorno_factor"])[["fecha", "retorno_factor"]]


def estimar_factorial(retornos_largos: pd.DataFrame, activos: pd.DataFrame, fecha_inicio) -> dict:
    retornos_anchos = pivotear_retornos(retornos_largos)
    retornos_factor = descargar_retornos_factor(fecha_inicio)

    tickers_equity = activos.loc[activos["clase"] == "equity", "ticker"].tolist()
    tickers_fixed_income = activos.loc[activos["clase"] == "fixed_income", "ticker"].tolist()

    datos = retornos_anchos.reset_index().merge(retornos_factor, on="fecha", how="inner")
    factor = datos["retorno_factor"].values
    var_factor = np.var(factor, ddof=1)

    betas = {}
    alfas = {}
    varianzas_residuo = {}

    for ticker in tickers_equity:
        y = datos[ticker].values
        beta, alfa = np.polyfit(factor, y, 1)
        residuos = y - (alfa + beta * factor)
        betas[ticker] = beta
        alfas[ticker] = alfa
        varianzas_residuo[ticker] = np.var(residuos, ddof=1)

    covarianza_historica = retornos_anchos.cov()

    tickers = list(retornos_anchos.columns)
    covarianza = pd.DataFrame(0.0, index=tickers, columns=tickers)

    for ticker_i in tickers:
        for ticker_j in tickers:
            es_equity_i = ticker_i in tickers_equity
            es_equity_j = ticker_j in tickers_equity

            if es_equity_i and es_equity_j:
                valor = betas[ticker_i] * betas[ticker_j] * var_factor
                if ticker_i == ticker_j:
                    valor = valor + varianzas_residuo[ticker_i]
                covarianza.loc[ticker_i, ticker_j] = valor
            else:
                covarianza.loc[ticker_i, ticker_j] = covarianza_historica.loc[ticker_i, ticker_j]

    media_equity = {}
    for t in tickers_equity:
        media_equity[t] = alfas[t] + betas[t] * np.mean(factor)

    media_fixed_income = {}
    for t in tickers_fixed_income:
        media_fixed_income[t] = retornos_anchos[t].mean()

    media_dict = {}
    media_dict.update(media_equity)
    media_dict.update(media_fixed_income)
    media = pd.Series(media_dict)

    resultado = {}
    resultado["media"] = media
    resultado["covarianza"] = covarianza
    resultado["betas"] = pd.Series(betas)
    resultado["n_observaciones"] = len(datos)

    return resultado