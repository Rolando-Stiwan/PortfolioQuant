import pandas as pd
from sklearn.covariance import LedoitWolf

from portfolioquant.estimadores.historico import pivotear_retornos, estimar_media_historica


def estimar_shrinkage(retornos_largos: pd.DataFrame) -> dict:
    """
    Calcula la covarianza con shrinkage de Ledoit-Wolf.
    La media se mantiene igual que en el estimador histórico —
    Ledoit-Wolf solo mejora la estimación de la covarianza, no de la media.
    Devuelve {"media": Series, "covarianza": DataFrame, "shrinkage": float, "n_observaciones": int}.
    """
    retornos_anchos = pivotear_retornos(retornos_largos)

    modelo = LedoitWolf()
    modelo.fit(retornos_anchos.values)

    covarianza = pd.DataFrame(
        modelo.covariance_,
        index=retornos_anchos.columns,
        columns=retornos_anchos.columns,
    )

    return {
        "media": estimar_media_historica(retornos_anchos),
        "covarianza": covarianza,
        "shrinkage": modelo.shrinkage_,
        "n_observaciones": len(retornos_anchos),
    }