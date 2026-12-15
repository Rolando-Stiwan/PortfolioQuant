# PortfolioQuant: Documento de desarrollo

**Versión 1.2** · 15 de diciembre de 2026 · Autor: Rolando Stiwan Rodriguez

---

## 1. Propósito

Este documento describe el procedimiento y las fórmulas de PortfolioQuant, una plataforma que recibe 15 activos de renta variable y 1 de renta fija elegidos de un catálogo, y compara métodos de estimación y optimización con validación fuera de muestra.
Las decisiones y sus motivos están en el documento de decisiones técnicas. Los resultados de un caso concreto están en el documento de caso de estudio.

---

## 2. Flujo general

Hay dos flujos independientes.

**A. Preparación diaria del catálogo (GitHub Actions)**

1. Leer el catálogo de activos (ticker, clase, nombre).
2. Descargar precios (Yahoo Finance) desde 2018-01-01, tipos de cambio y tasas libres de riesgo de corto y largo plazo (FRED) para EUR y USD.
3. Validar los datos. Si fallan, no se sustituye el catálogo anterior.
4. Escribir un único archivo SQLite y publicarlo en la rama datos.

**B. Cálculo bajo demanda (app)**

1. La app descarga el catálogo si el local no es del día.
2. El usuario elige 15 acciones, 1 de renta fija, divisa base y fecha de inicio.
3. La app valida la selección (clases, cobertura de datos desde la fecha elegida) y lanza el cálculo en segundo plano.
4. Se leen precios, tipos de cambio y tasas del catálogo, se convierten los precios a la divisa base y se calculan retornos logarítmicos diarios.
5. Se estiman media y covarianza y se construyen las carteras de cada método y perfil, con todos los datos y en el backtest walk-forward.
6. Se mide el rendimiento fuera de muestra y su incertidumbre.
7. Se exportan las ocho tablas y la app las muestra.

---

## 3. Datos y retornos

**Notación.** $p$ es el número de activos (16), $i$ indexa los activos y $t$ los días de negociación.

Retorno logarítmico diario del activo $i$:

$$
r_{i,t} = \ln\!\left(\frac{P_{i,t}}{P_{i,t-1}}\right)
$$

Retorno simple, usado solo para simular la cartera y para la señal de momentum:

$$
R_{i,t} = e^{\,r_{i,t}} - 1
$$

**Conversión a la divisa base.** Cada precio se multiplica por el tipo de cambio de su divisa original, usando el dólar como pivote.

**Anualización**, con 252 días de negociación por año:

$$
\mu^{a} = 252\,\mu, \qquad \Sigma^{a} = 252\,\Sigma, \qquad \sigma^{a} = \sqrt{252\,\sigma^{2}}
$$

**Sharpe** de una cartera con retorno anual $\mu_p$, volatilidad anual $\sigma_p$ y tasa libre de riesgo anual $r_f$:

$$
\text{Sharpe} = \frac{\mu_p - r_f}{\sigma_p}
$$

---

## 4. Estimadores

Todos devuelven la media diaria $\mu$ y la covarianza diaria $\Sigma$, calculadas solo con las fechas en las que todos los activos tienen dato.

### 4.1 Histórico

Media y covarianza muestrales de los retornos logarítmicos diarios. Se denota $S$ a la covarianza muestral.

### 4.2 Shrinkage de Ledoit-Wolf

Mezcla la covarianza muestral con una matriz objetivo escalar:

$$
\Sigma_{\text{shrink}} = (1-\kappa)\,S + \kappa\,\frac{\operatorname{tr}(S)}{p}\,I
$$

donde $I$ es la identidad y $\kappa \in [0,1]$ es la intensidad de contracción, que se estima con los datos. La media es la histórica.

### 4.3 Black-Litterman

Combina un prior de referencia con una view de momentum. Todo el cálculo interno se hace en base anual, con $\Sigma = 252\,\Sigma_{\text{shrink}}$, porque el momentum es un retorno anual. El resultado se devuelve también en base diaria (dividiendo entre 252).

**Prior de referencia.** Pesos de mínima varianza sin restricciones (solución cerrada), con $\mathbf{1}$ el vector de unos, y $\delta$ la aversión al riesgo:

$$
w_{mv} = \frac{\Sigma^{-1}\mathbf{1}}{\mathbf{1}^{\top}\Sigma^{-1}\mathbf{1}}
\qquad
\pi = \delta\,\Sigma\,w_{mv}
$$

**View de momentum.** Se usan los precios del último día de cada mes. Con $V$ meses de ventana (12 por defecto) y excluyendo el mes en curso, el momentum del activo $i$ es:

$$
R_i = \frac{P_{i,\,t-1}}{P_{i,\,t-1-V}} - 1
$$

donde $t-1$ es el último cierre mensual completo. Los activos se ordenan por $R_i$ y se forman dos grupos de $k = \lfloor p/3 \rfloor$ activos: el superior $T$ y el inferior $B$. El tercio medio no entra en la view.

$$
P_i = \begin{cases} \;\;\,1/k & i \in T \\ -1/k & i \in B \\ \;\;\,0 & \text{en otro caso} \end{cases}
\qquad
Q = \lambda\left(\bar{R}_T - \bar{R}_B\right)
\qquad
\Omega = \tau\,P\,\Sigma\,P^{\top}
$$

donde $P$ es un vector fila, $\bar{R}_T$ y $\bar{R}_B$ son los momentum medios de cada grupo y $\lambda$ amortigua la view.

**Posterior:**

$$
\mu_{BL} = \Big[(\tau\Sigma)^{-1} + P^{\top}\Omega^{-1}P\Big]^{-1}\Big[(\tau\Sigma)^{-1}\pi + P^{\top}\Omega^{-1}Q\Big]
$$

$$
\Sigma_{BL} = \Sigma + \Big[(\tau\Sigma)^{-1} + P^{\top}\Omega^{-1}P\Big]^{-1}
$$

**Uso en el sistema.** El backtest y Markowitz usan $\mu_{BL}$ junto con la covarianza de shrinkage. La covarianza posterior $\Sigma_{BL}$ se calcula pero no entra en la optimización.

**Parámetros configurables:** $\delta$, la ventana del momentum, $\lambda$ (0,5 por defecto) y $\tau$ (0,05 por defecto). El analista puede sustituir la view automática por la suya.

**Propiedades de la implementación.** Se derivan directamente de las fórmulas anteriores:

1. Como $\Sigma\,w_{mv} = \sigma^{2}_{mv}\,\mathbf{1}$, el prior es un vector constante: $\pi = \delta\,\sigma^{2}_{mv}\,\mathbf{1}$, con $\sigma^{2}_{mv}$ la varianza de la cartera de mínima varianza. Todos los activos tienen el mismo retorno esperado a priori, así que las diferencias entre activos en $\mu_{BL}$ provienen de la view y de la covarianza.
2. Como $P\mathbf{1} = 0$, se cumple $P\pi = 0$.
3. Como $\Omega$ es proporcional a $\tau$, este se cancela en la media posterior. Con $s = P\Sigma P^{\top}$:

$$
\mu_{BL} = \pi + \frac{Q}{2s}\,\Sigma P^{\top}
$$

   Por tanto $\tau$ solo afecta a $\Sigma_{BL}$, que no se usa en la optimización.
4. El retorno esperado posterior del diferencial largo-corto es la mitad de $Q$: $P\mu_{BL} = Q/2 = \tfrac{\lambda}{2}\left(\bar{R}_T - \bar{R}_B\right)$.


### 4.4 Modelo factorial híbrido

Disponible, pero **no validado fuera de muestra** (no entra en el backtest). El factor $m$ es el S&P 500, con retornos logarítmicos diarios. Para cada activo de renta variable se estima por mínimos cuadrados:

$$
r_{i,t} = \alpha_i + \beta_i\,r_{m,t} + \varepsilon_{i,t}
$$

Solo se usan las fechas en las que hay dato del factor y de los activos.

**Media.** Para renta variable, $\mu_i = \alpha_i + \beta_i\,\bar{r}_m$. Para renta fija, la media histórica.

**Covarianza.** Entre dos activos de renta variable $i$ y $j$, con $\sigma^{2}_{m}$ la varianza del factor y $\sigma^{2}_{\varepsilon,i}$ la varianza del residuo:

$$
\Sigma_{ij} = \beta_i\,\beta_j\,\sigma^{2}_{m} + \mathbb{1}[i=j]\,\sigma^{2}_{\varepsilon,i}
$$

La varianza del activo de renta fija y todas las covarianzas cruzadas con él se toman de la covarianza histórica directa.

**Limitaciones conocidas:**

- El factor se toma tal cual, en dólares, sin convertirlo a la divisa base de los activos.
- La matriz resultante mezcla bloques de origen distinto y no se garantiza que sea semidefinida positiva.

---

## 5. Optimización

Sean $w$ el vector de pesos y $\mu^{a}$, $\Sigma^{a}$ la media y la covarianza anualizadas. El conjunto de carteras factibles de un perfil es:

$$
\mathcal{W} = \left\{\, w \;:\;
\sum_{i} w_i = 1,\;\;
L_i \le w_i \le U_i,\;\;
\sum_{i} \max(-w_i,\,0) \le B,\;\;
m_{rf} \le w_{rf} \le M_{rf}
\,\right\}
$$

con los parámetros del perfil $U_i$ (tope en largo por activo), $L_i$ (tope en corto por activo), $B$ (máximo bruto en corto), y $m_{rf}$ y $M_{rf}$ (mínimo y máximo de renta fija). La renta fija queda exenta del tope por activo y no se vende en corto ($m_{rf} \ge 0$). El mínimo de renta fija es activable.

### 5.1 Mínima varianza

$$
\min_{w \in \mathcal{W}} \; w^{\top}\Sigma^{a}\,w
$$

### 5.2 Máximo retorno

$$
\max_{w \in \mathcal{W}} \; \mu^{a\top} w
$$

### 5.3 Frontera eficiente

Se toman $K$ retornos objetivo $m_k$ igualmente espaciados entre el retorno de la cartera de mínima varianza y el de la de máximo retorno. Para cada $m_k$:

$$
\min_{w \in \mathcal{W}} \; w^{\top}\Sigma^{a}\,w
\qquad \text{sujeto a} \qquad
\mu^{a\top} w \ge m_k
$$

### 5.4 Punto de máximo Sharpe

El punto de mayor Sharpe entre los puntos de la frontera.

### 5.5 Punto del perfil

Sean $\sigma_{\min}$ la volatilidad de la cartera de mínima varianza, $\sigma_{\max}$ la de la cartera de máximo retorno y $f$ la fracción de rango del perfil (25 % conservador, 50 % moderado, 75 % agresivo). La volatilidad objetivo es:

$$
\sigma_{\text{obj}} = \sigma_{\min} + f\,\left(\sigma_{\max} - \sigma_{\min}\right)
$$

y la cartera del perfil resuelve:

$$
\max_{w \in \mathcal{W}} \; \mu^{a\top} w
\qquad \text{sujeto a} \qquad
w^{\top}\Sigma^{a}\,w \le \sigma_{\text{obj}}^{2}
$$

Si el problema no es factible, se usa la cartera de mínima varianza y se marca como no factible.

### 5.6 Risk Parity

Contribución del activo $i$ al riesgo de la cartera:

$$
RC_i = \frac{w_i\,\left(\Sigma^{a} w\right)_i}{\sigma_p}
$$

Se buscan los pesos que igualan las contribuciones:

$$
RC_i = \frac{\sigma_p}{p} \quad \text{para todo } i
$$

solo en largo, con suma uno y el mínimo de renta fija del perfil, resolviendo el problema numéricamente. Se informa la desviación máxima de las contribuciones respecto de la igualdad.

### 5.7 Equal Weight (1/N)

$$
w_i = \frac{1}{p}
$$

Se calcula una sola vez y se replica en los tres perfiles.

### 5.8 Clase de riesgo SRRI

Valor de 1 a 7 según bandas aproximadas de volatilidad anual. Es solo informativa.

---

## 6. Backtesting walk-forward

Con ventana de entrenamiento de $V$ años y rebalanceo cada $M$ meses:

1. **Fechas.** La primera fecha de rebalanceo es la que completa la ventana de entrenamiento. Las siguientes, una cada $M$ meses.
2. **Estimación.** En cada fecha $t$ se estiman $\mu$ y $\Sigma$ solo con los datos de la ventana $(t - V\text{ años},\; t]$ y se calculan los pesos objetivo de cada método y perfil.
3. **Deriva.** Entre rebalanceos las posiciones se mueven con los precios (buy and hold). Con $x_{i,d}$ la posición del activo $i$ en el día $d$:

$$
x_{i,d} = x_{i,d-1}\,\left(1 + R_{i,d}\right)
\qquad
R^{p}_{d} = \frac{\sum_i x_{i,d}}{\sum_i x_{i,d-1}} - 1
$$

4. **Rotación y coste de transacción.** Con $w$ los pesos objetivo, $w^{\text{d}}$ los pesos derivados justo antes de rebalancear y $c$ el coste en puntos básicos:

$$
\text{rot} = \sum_i \left| w_i - w^{\text{d}}_i \right|
\qquad
x_i = w_i\left(1 - \frac{c}{10^{4}}\,\text{rot}\right)
$$

El coste se descuenta el primer día tras cada rebalanceo.

5. **Rotación anual.** Suma de las rotaciones de los rebalanceos (sin contar la compra inicial) dividida entre los años del periodo de prueba:

$$
\text{rot}_{\text{anual}} = \frac{\sum_k \text{rot}_k}{\text{años}}
$$

**Sharpe fuera de muestra.** Con el exceso diario sobre la tasa libre de riesgo:

$$
e_d = R^{p}_{d} - \frac{r_{f,d}}{252}
\qquad
\text{Sharpe} = \frac{\bar{e}}{s_e}\,\sqrt{252}
$$

donde $\bar{e}$ y $s_e$ son la media y la desviación típica muestral de $e_d$.

**Otras métricas por estrategia.** Sobre los retornos diarios simples $R^{p}_{d}$ del periodo de prueba, con $n$ días y $\text{años} = n/252$, y $V_d = \prod_{s \le d}(1 + R^{p}_{s})$ (base 1):

$$
\text{retorno anual} = V_n^{\,1/\text{años}} - 1
\qquad
\text{volatilidad} = s\!\left(R^{p}\right)\sqrt{252}
\qquad
\text{máxima caída} = \min_d\left(\frac{V_d}{\max_{s \le d} V_s} - 1\right)
$$

La volatilidad se calcula sobre los retornos de la cartera, sin restar la tasa libre de riesgo. En el exceso diario $e_d$ de la fórmula del Sharpe, la tasa se alinea por fecha con relleno hacia adelante y vale cero donde falta.

**Valor acumulado**, en base 100 en la fecha del primer rebalanceo:

$$
V_d = 100 \prod_{s \le d}\left(1 + R^{p}_{s}\right)
$$

**Sensibilidad a la ventana.** Se repite el backtest con ventanas de 2, 3 y 5 años sobre el mismo periodo de prueba, el que permite la ventana más larga.

La app no calcula la sensibilidad a la ventana ni el modelo factorial. Solo los incluye el pipeline completo (run_pipeline.py).

---

## 7. Incertidumbre y comparación

Bootstrap circular por bloques sobre los excesos diarios, con longitud de bloque $L = 21$ días y $B_r = 1000$ remuestreos.

1. Para cada remuestreo se eligen $\lceil n / L \rceil$ inicios al azar entre $0$ y $n-1$, siendo $n$ el número de días. Cada bloque toma $L$ días consecutivos, volviendo al principio al pasar del final. Se recortan a $n$ días.
2. Se calcula el Sharpe de cada estrategia en cada remuestreo, $S^{*}_{j}$. Los mismos remuestreos se aplican a todas las estrategias (comparación pareada) y la semilla es fija.
3. **Error típico** del Sharpe: la desviación típica de los $B_r$ Sharpes remuestreados.
4. **IC95 aproximado** que se muestra en el panel:

$$
\text{Sharpe} \pm 1{,}96 \cdot \text{error típico}
$$

### Veredicto frente al mejor

Sea $D^{*} = S^{*}_{\text{mejor}} - S^{*}_{i}$ la diferencia en cada remuestreo y $q_{2,5}(D^{*})$ su percentil 2,5:

- Si $q_{2,5}(D^{*}) > 0$: **"peor que el mejor"**.
- En otro caso: **"empate estadístico"**.

### Veredicto frente a 1/N

Sea $D^{*} = S^{*}_{i} - S^{*}_{1/N}$:

- Si $q_{2,5}(D^{*}) > 0$: **"mejor que 1/N"**.
- Si $q_{97,5}(D^{*}) < 0$: **"peor que 1/N"**.
- En otro caso: **"indistinguible de 1/N"**.

### Ranking

El ranking ordena las estrategias de cada perfil por Sharpe fuera de muestra. Cada estrategia combina un método con un estimador. En los métodos que no usan las medias (1/N, Risk Parity y mínima varianza), el estimador solo indica la covarianza usada.

---

## 8. Salidas

Ocho tablas CSV (separador `;`, decimal `,`, UTF-8 con BOM, formato largo). En el pipeline completo van a `resultados/`. En la app, cada cálculo las escribe en su propia carpeta. El archivo `parametros` usa punto decimal.

| Tabla | Contenido |
|---|---|
| `ranking_metodos` | Ranking por perfil con Sharpe, error típico, IC95, retorno, volatilidad, máxima caída, rotación y veredictos |
| `valor_acumulado` | Valor diario de cada estrategia en base 100 |
| `pesos_rebalanceo` | Pesos objetivo por fecha de rebalanceo, método, perfil y estimador |
| `frontera_eficiente` | Puntos de la frontera de cada perfil (retorno, volatilidad, Sharpe) |
| `puntos_muestra_completa` | Cinco puntos por perfil con toda la muestra (1/N, Risk Parity y los tres de Markowitz) |
| `pesos_muestra_completa` | Pesos de esos puntos |
| `universo` | Activos elegidos: ticker, clase, nombre y divisa original |
| `parametros` | Divisa base, fechas de datos y del periodo de prueba, fecha de actualización del catálogo, ticker de renta fija, tasa libre de riesgo, parámetros de backtest y de Black-Litterman, fracciones de rango y número de rebalanceos |

El panel de Power BI Desktop tiene cinco páginas: universo y parámetros, ranking con barras de error, evolución del valor acumulado, riesgo-retorno con la frontera y composición de pesos.

---

## 9. Ejecución y módulos

El pipeline completo se ejecuta desde la raíz del repositorio con `python scripts\run_pipeline.py`. La app se arranca con `streamlit run app/streamlit_app.py` y lanza `scripts/run_app.py` para cada cálculo.

| Módulo | Función |
|---|---|
| `data/` | Lectura y validación del catálogo, descarga de precios, almacenamiento SQLite, conversión de divisa, tasas libres de riesgo |
| `estimadores/` | Retornos, histórico, shrinkage, factorial, Black-Litterman, Sharpe |
| `optimizacion/` | Markowitz, Risk Parity, 1/N, detección de la renta fija |
| `backtesting/` | Walk-forward, métricas, comparación con bootstrap |
| `resultados/` | Exportación a CSV |
| `scripts/` | run_pipeline.py (completo), run_app.py (reducido para la app), preparar_catalogo.py (catálogo diario) |
| `app/` | Interfaz Streamlit, candado global, ejecución en segundo plano, descarga del catálogo |
| `.github/workflows/` | Actualización diaria del catálogo y publicación de la imagen Docker |

Los parámetros están en `config.json`. En la app los escribe el formulario en un `config.json` propio de cada cálculo.

---

## 10. Alcance y limitaciones

Las limitaciones metodológicas y las decisiones de alcance, incluido que el modelo factorial no se valida fuera de muestra, están en el documento de decisiones técnicas.