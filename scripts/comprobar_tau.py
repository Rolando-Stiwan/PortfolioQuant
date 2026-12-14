import numpy as np
import pandas as pd

from portfolioquant.estimadores.black_litterman import estimar_black_litterman

rng = np.random.default_rng(1)
p = 16
tickers = [f"A{i}" for i in range(p)]

# Covarianza diaria sintetica (definida positiva)
A = rng.normal(size=(p, p))
Sigma_diaria = pd.DataFrame(
    (A @ A.T) / p * 1e-4 + np.eye(p) * 1e-4, index=tickers, columns=tickers
)

# Precios mensuales sinteticos (60 meses)
fechas = pd.date_range("2018-01-31", periods=60, freq="30D")
precios = pd.DataFrame(
    100 * np.exp(np.cumsum(rng.normal(0.005, 0.05, size=(60, p)), axis=0)),
    index=fechas, columns=tickers,
)

resultados = {}
for tau in (0.01, 0.05, 0.5):
    resultados[tau] = estimar_black_litterman(
        Sigma_diaria, precios, delta=2.5, ventana_meses=12,
        lambda_amortiguacion=0.5, tau=tau,
    )

ref = resultados[0.05]
print("Comparacion contra tau = 0.05")
for tau, r in resultados.items():
    dif_mu = float((r["mu_bl_anual"] - ref["mu_bl_anual"]).abs().max())
    dif_sigma = float((r["Sigma_bl_anual"] - ref["Sigma_bl_anual"]).abs().max().max())
    print(f"  tau={tau}: dif max mu_bl_anual = {dif_mu:.2e} | dif max Sigma_bl_anual = {dif_sigma:.2e}")

print("\nPrior plano (desviacion tipica de pi entre activos):",
      f"{float(ref['pi_anual'].std()):.2e}")

P = ref["view"]["P"]
Q = ref["view"]["Q"]
print("P @ mu_bl_anual =", float((P @ ref["mu_bl_anual"].values)[0]),
      "| Q / 2 =", float(Q[0] / 2))