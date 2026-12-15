# PortfolioQuant: Documento de decisiones técnicas

Versión 1.4 · 15 de diciembre de 2026 · Autor: Rolando Stiwan Rodriguez

## 1. Propósito y alcance

PortfolioQuant es una plataforma de asignación de carteras publicada como aplicación web. El usuario elige, de un catálogo fijo, 15 acciones y 1 activo de renta fija, una divisa base (EUR o USD) y la fecha desde la que se toman los datos. La plataforma compara métodos de estimación y optimización con validación fuera de muestra y muestra qué funciona, y con qué evidencia, para ese conjunto de activos.

El objetivo no es demostrar que el optimizador gana. Es mostrar la realidad de los resultados para el universo que el usuario escoge, sin fijar un método ganador general.

Fuera de alcance: análisis técnico, recomendación de inversión individual y operativa en tiempo real.

Los resultados de la ejecución de ejemplo se documentan por separado (documento de caso de estudio).

## 2. Datos

| Codigo | Decisión | Motivo | Alternativa descartada |
|---|---|---|---|
| D-01 | Precios desde Yahoo Finance y tasas desde FRED, con datos desde el 1 de enero de 2018. El usuario elige la fecha de inicio dentro de ese rango, con un tope: último dato − (años de entrenamiento + 3) | Fuente gratuita y reproducible. El tope garantiza ventana de entrenamiento y al menos 3 años de prueba | Histórico fijo de 8 años |
| D-02 | Si un activo elegido no tiene datos desde la fecha de inicio (tolerancia de 15 días), la selección se rechaza con un mensaje claro. La app lo avisa antes de calcular | El usuario decide qué hacer. No se altera el universo sin que lo sepa | Excluir el activo en silencio, o recortar el histórico de todos |
| D-03 | El catálogo está en catalogo/activos.csv (ticker, clase, nombre). Cada cálculo recibe un tickers.txt (ticker,clase, sin cabecera) que escribe la app a partir del formulario. Clase = equity o fixed_income | Clasificación explícita, sin inferencias | Clasificación automática por código |
| D-04 | El ticker de renta fija se detecta desde la columna clase y es un parámetro del sistema, no un valor fijo | La plataforma sirve con cualquier universo | Activo de renta fija fijo en el código |
| D-05 | La divisa base es un parámetro aparte del archivo de activos. Conversión automática vía USD como pivote | Un mismo archivo sirve para cualquier divisa base | Divisa dentro del archivo de activos |
| D-06 | Todo el catálogo se guarda en un único archivo SQLite (catalogo.db), que se regenera entero cada día. La app solo lee de él | Archivo único y fácil de validar y de publicar | Caché por upsert bajo demanda, descarga en cada cálculo |
| D-07 | Retornos logarítmicos para todo el modelado. El retorno simple se usa solo en la señal de momentum y en el cálculo del valor acumulado | Aditividad en el tiempo para estimación | Retornos simples en todo el modelo |
| D-08 | Tasa libre de riesgo de corto plazo (EONIA empalmado con €STR para EUR, SOFR para USD) | Es la tasa pertinente para el Sharpe | Bund 10Y / DGS10 (se descargan pero no se usan en el Sharpe) |

## 3. Estimadores

| Codigo | Decisión | Motivo |
|---|---|---|
| D-09 | Shrinkage Ledoit-Wolf como estimador de producción por defecto | Con pocos activos frente al número de observaciones el parámetro estimado es bajo. Es el estándar de la práctica cuantitativa |
| D-10 | El estimador histórico se mantiene para comparar, no como valor por defecto | Es el punto de referencia |
| D-11 | Modelo factorial híbrido: el S&P 500 como único factor solo para los activos de renta variable. La renta fija y las covarianzas cruzadas usan covarianza histórica directa. Queda implementado y disponible, pero fuera del backtest y del ranking: no tiene validación fuera de muestra, por decisión de alcance | El factor accionario no explica bien la renta fija. Incorporarlo al walk-forward exigiría cambiar la firma del estimador para recortar los retornos del factor a cada ventana de entrenamiento, y añadiría una candidata más por perfil, con lo que el contraste contra el mejor corregiría aún menos la selección entre candidatas |
| D-12 | Black-Litterman: prior de referencia con los pesos de mínima varianza sin restricciones (no capitalización de mercado), con Σ de shrinkage. Con ese prior todos los activos parten con el mismo retorno esperado, así que las diferencias entre activos vienen solo de la view | No requiere datos de capitalización por activo. Se llama "prior de referencia" y no "equilibrio de mercado" por honestidad metodológica |
| D-13 | Views de Black-Litterman por defecto con una señal de momentum 12-1 (12 meses excluyendo el último), por terciles (grupo superior contra grupo inferior, el medio sin view). La señal se amortigua con λ = 0,5 por defecto. τ = 0,05 por defecto solo afecta a la covarianza posterior, que no se usa en la optimización, así que no cambia los pesos. La ventana y λ son configurables. El analista puede introducir sus propias views en el despliegue | Señal cuantitativa reproducible y con opción manual |
| D-14 | Todo el cálculo de Black-Litterman en base anual (Σ×252), con salida diaria y anual | Evita una inconsistencia de escala entre una covarianza diaria y una view anual |

## 4. Optimización

| Codigo | Decisión | Motivo |
|---|---|---|
| D-15 | Tres métodos sobre el mismo universo: Markowitz, Risk Parity y 1/N como benchmark | Permite una comparación justa |
| D-16 | Markowitz con cvxpy, mostrando tres puntos: mínima varianza, máximo Sharpe (barriendo la frontera) y punto del perfil | Restricciones lineales y problema convexo |
| D-17 | Punto del perfil: máximo retorno con volatilidad menor o igual a un objetivo. El objetivo está a una fracción del rango factible (de la volatilidad mínima a la del portafolio de máximo retorno): 25 % conservador, 50 % moderado, 75 % agresivo, configurables | Funciona con cualquier universo, a diferencia de volatilidades fijas. Se descartó la aversión al riesgo γ |
| D-18 | Posiciones cortas limitadas por perfil, estilo 130/30, con exposición neta siempre al 100 % y límites por activo en largo y en corto | Evita carteras concentradas en pocos activos |
| D-19 | El activo de renta fija está exento del tope por activo, sin posición corta, con mínimo y máximo por perfil | Si no, el mínimo del perfil conservador chocaría con el tope por activo |
| D-20 | El perfil de riesgo es un dato de entrada del sistema, no una versión fija del proyecto | Un mismo universo se evalúa con los tres perfiles |
| D-21 | La clase de riesgo SRRI se muestra solo como dato informativo | Las bandas de volatilidad son aproximadas y deben verificarse antes de citarlas |
| D-22 | Risk Parity con scipy (SLSQP): igual contribución al riesgo, solo largo, sin topes de concentración, con mínimo de renta fija por perfil, activable | Es el método de asignación por riesgo con mayor uso real |
| D-23 | 1/N se calcula una sola vez y se replica en los tres perfiles | Benchmark sin parámetros |

Límites por perfil de riesgo:

| Perfil | Máx. largo/activo | Máx. corto/activo | Máx. bruto en corto | Renta fija (mín. – máx.) |
|---|---|---|---|---|
| Conservador | 15 % | 0 % | 0 % | 30 % – 60 % |
| Moderado | 20 % | 10 % | 15 % | 15 % – 40 % |
| Agresivo | 25 % | 15 % | 30 % | 0 % – 25 % |

## 5. Validación fuera de muestra

| Codigo | Decisión | Motivo |
|---|---|---|
| D-24 | Backtest walk-forward: en cada rebalanceo solo se usan datos anteriores. Ventana móvil de 3 años y rebalanceo trimestral por defecto, configurables | Evita la mirada al futuro |
| D-25 | Las posiciones derivan con los precios entre rebalanceos (buy and hold). El coste de transacción se expresa en puntos básicos sobre la rotación, 0 por defecto | Realismo operativo |
| D-26 | Sensibilidad a la ventana de entrenamiento: 2, 3 y 5 años sobre el mismo periodo de prueba | Comparabilidad entre filas |
| D-27 | Ranking por Sharpe fuera de muestra con error típico por bootstrap circular por bloques (21 días, 1.000 remuestreos, semilla 42, remuestreos compartidos por todas las estrategias para comparación pareada) | Conserva la autocorrelación corta. Cuantifica la incertidumbre |
| D-28 | Veredictos con intervalos al 95 %: "mejor", "empate estadístico" o "peor que el mejor". Y frente a 1/N: "mejor", "indistinguible" o "peor" | Lectura estadística y no solo ordinal |
| D-29 | No se fija un estimador ganador general. La plataforma muestra qué método rinde mejor para el universo que el usuario introduce | El resultado depende del conjunto de activos |

## 6. Limitaciones

1. El ranking usa un único periodo de prueba. El resultado depende de esa trayectoria.
2. El contraste frente al mejor no corrige la selección entre muchas candidatas. El ganador tiende a parecer mejor de lo que es. "Empate estadístico" significa que no se puede separar, no que sean iguales.
3. El IC95 del Sharpe que se muestra en el panel es una aproximación: Sharpe ± 1,96 × error típico.
4. El prior de Black-Litterman no es el de mercado: es plano (mismo retorno esperado para todos los activos). Las views de momentum son una señal simple y la media posterior depende de ellas.
5. La frontera y los puntos con toda la muestra usan medias esperadas estimadas. Describen el riesgo y el retorno previstos, no el obtenido.
6. El coste de transacción es 0 por defecto, lo que favorece a los métodos con mayor rotación.
7. Las bandas SRRI son aproximadas.
8. El modelo factorial no se evalúa fuera de muestra, así que no hay evidencia de si rinde mejor o peor que los otros tres estimadores.
9. La implementación del modelo factorial toma el S&P 500 en dólares sin convertirlo a la divisa base de los activos, y mezcla bloques de covarianza de origen distinto, por lo que no se garantiza que la matriz sea semidefinida positiva.
10. El catálogo es una lista fija de activos que existen hoy. No incluye los que desaparecieron (sesgo de supervivencia), lo que tiende a favorecer los resultados.
11. Los ADR OTC se negocian poco y sus precios pueden ser menos fiables. En APNHY, en torno al 38 % de los días el precio no cambia, lo que puede distorsionar volatilidad y correlaciones.
12. Los datos de Yahoo Finance son gratuitos y sin garantía. La validación detecta desfases y errores gruesos, no todos los errores posibles.
13. Los datos pueden llevar hasta un día de retraso. La fecha del último dato se muestra siempre en la app.
14. Solo se calcula una cartera a la vez y con un máximo de 5 minutos. Si la app está ocupada, hay que esperar.
15. Con mínimo 0 réplicas, la primera visita tras un rato sin uso tarda más en cargar.
16. Los resultados son un backtest histórico y no una recomendación de inversión.

## 7. Arquitectura de salida

| Codigo | Decisión | Motivo |
|---|---|---|
| D-30 | El cómputo genera ocho tablas CSV (separador ";", decimal ",", UTF-8 con BOM, formato largo): ranking, valor acumulado, pesos por rebalanceo, frontera eficiente, puntos y pesos con toda la muestra, universo y parámetros | Entrada directa para Power BI |
| D-31 | La cara pública es una app Streamlit de seis pestañas: ranking, valor acumulado, pesos, frontera eficiente, universo y parámetros. Power BI Desktop queda como panel local de prototipo | Una app propia permite elegir el universo y recalcular, cosa que un panel con datos fijos no hace |
| D-32 | La app se despliega en Azure Container Apps y el cálculo corre dentro de ella, en segundo plano. GitHub Actions solo actualiza los datos | El usuario elige el universo y la fecha, así que los resultados no se pueden precalcular | Cómputo del walk-forward en GitHub Actions |
| D-33 | Desarrollo y pruebas en local primero, incluida la imagen Docker. Azure solo entra al desplegar | Reduce el riesgo |
| D-34 | Catálogo fijo de 68 activos (60 acciones y 8 de renta fija) | Resultados reproducibles y datos validables antes de publicarse | Tickers libres, sin validar y con descarga de Yahoo en cada cálculo |
| D-35 | La selección es exactamente 15 acciones y 1 de renta fija | Es la estructura sobre la que están calibrados los límites por perfil | Número de activos libre |
| D-36 | Un workflow de GitHub Actions ejecuta cada día a las 05:30 UTC scripts/preparar_catalogo.py, que descarga todo desde 2018 y valida: ningún ticker fallido (por defecto), precios positivos, desfase de último dato de 7 días como máximo, tasas presentes. Los saltos diarios superiores al 50 % solo generan aviso. Si la validación falla, no se publica nada y sigue el catálogo anterior | El catálogo nunca se corrompe por un mal día de Yahoo | Actualización manual |
| D-37 | El catálogo se publica en una rama aparte (datos) con un único commit que se sobrescribe cada día | El archivo pesa unos 9,4 MB. En la rama principal el repositorio crecería unos 3,4 GB al año | Versionar el .db en main |
| D-38 | La app descarga el catálogo al arrancar y una vez al día (a partir de las 06:15 UTC, por posibles retrasos del cron). Baja a un archivo temporal, comprueba integridad y metadatos y solo entonces sustituye el anterior. Si falla, conserva el anterior y lo avisa. Si hay un cálculo en curso, aplaza la sustitución. Si el catálogo local ya es del día, no descarga. Reintenta como máximo cada hora | Nunca se queda sin datos ni cambia el catálogo a mitad de un cálculo | Descarga en cada visita |
| D-39 | El cálculo es un subproceso de scripts/run_app.py, un pipeline reducido que lee del catálogo. No incluye los backtests de sensibilidad ni el modelo factorial. Tiempo máximo: 5 minutos | Solo se calcula lo necesario para las ocho tablas | Ejecutar run_pipeline.py completo |
| D-40 | Candado global en archivo: un solo cálculo a la vez, creación atómica y caducidad a los 6 minutos. Solo es válido con una réplica | Protege la capacidad de cómputo | Cola de cálculos, o varios a la vez |
| D-41 | Cada cálculo guarda sus resultados en una carpeta propia, con identificador en la dirección web (?calculo=). Se borran pasada 1 hora | Si el usuario recarga la página, recupera su cálculo | Resultados solo en memoria |
| D-42 | Parámetros expuestos en la app: fracciones de rango, parámetros de Black-Litterman (aversión al riesgo, tau, amortiguación, ventana de momentum), años de entrenamiento, meses de rebalanceo y coste de transacción. No se exponen: años_ventana_covarianza (fijo en 2), bt_estimador ni bt_ventanas_sensibilidad (fijada al valor de los años de entrenamiento), porque no afectan a las ocho tablas | Formulario sencillo | Exponer todos los parámetros |
| D-43 | Azure Container Apps, plan de consumo, región Italy North, 1 CPU y 2 GiB, mínimo 0 y máximo 1 réplicas. La imagen Docker se publica en GHCR (pública) con un workflow de GitHub Actions. Se actualiza a mano apuntando a la etiqueta con el código del commit | La cuenta de Azure for Students solo permite ciertas regiones, y Germany West Central falló por cupo de entornos. Mínimo 0 evita coste cuando nadie usa la app | Azure Container Registry (cuota fija); mínimo 1 réplica (coste); varias réplicas (invalidan el candado) |
| D-44 | Presupuesto mensual de 20 USD en Azure, con alertas al 50 % y al 80 % | Protege el crédito de estudiante | Sin alertas |
| D-45 | La app muestra siempre: fecha del último dato, que es un backtest histórico y no una recomendación, el sesgo de supervivencia del catálogo y la baja liquidez de los ADR OTC. Para APNHY se avisa de que en torno al 38 % de sus días el precio no cambia | Transparencia sobre los límites de los datos | Avisos solo en la documentación |
| D-46 | .env y data/ fuera del repositorio (FRED_API_KEY como secreto de GitHub). Las reglas del .gitignore están ancladas a la raíz (/data/, /resultados/) | Una regla sin anclar excluía también src/portfolioquant/data y src/portfolioquant/resultados | Reglas sin anclar |

## 8. Control de cambios y reproducibilidad

- Semilla fija del bootstrap (42) y parámetros versionados en config.json.
- El pipeline completo se ejecuta desde la raíz con python scripts\run_pipeline.py. La app usa python scripts/run_app.py, que lee del catálogo. En la app, cada cálculo escribe las ocho tablas en su propia carpeta.
- Cada ejecución sobrescribe las ocho tablas de resultados/.
- Cambios que invalidan los resultados y exigen volver a ejecutar el pipeline: universo de activos, divisa base, ventana, frecuencia de rebalanceo, parámetros de Black-Litterman, fracciones de rango y límites por perfil.

## 9. Puntos pendientes de confirmar

1. Incorporar el modelo factorial al backtest en una iteración futura. Requiere pasar al estimador los retornos del factor recortados a cada ventana de entrenamiento.
2. Vigilar que el workflow diario siga activo: GitHub puede desactivar los programados tras 60 días sin actividad en el repositorio. No está comprobado si los envíos a la rama datos cuentan como actividad.
3. La actualización de la imagen en Azure es manual. Valorar automatizarla.