# PortfolioQuant: Documento de decisiones técnicas

Versión 1.3 · 21 de octubre de 2026 · Autor: Rolando Stiwan Rodriguez

## 1. Propósito y alcance

PortfolioQuant es una plataforma general de asignación de carteras. El usuario introduce un universo de 16 activos (15 de renta variable y 1 de renta fija) y una divisa base. La plataforma compara métodos de estimación y optimización con validación fuera de muestra y muestra qué funciona, y con qué evidencia, para ese conjunto de activos.

El objetivo no es demostrar que el optimizador gana. Es mostrar la realidad de los resultados para el universo que el usuario escoge, sin fijar un método ganador general.

Fuera de alcance: análisis técnico, recomendación de inversión individual y operativa en tiempo real.

Los resultados de la ejecución de ejemplo se documentan por separado (documento de caso de estudio).

## 2. Datos

| Codigo | Decisión | Motivo | Alternativa descartada |
|---|---|---|---|
| D-01 | Precios desde Yahoo Finance, 8 años de histórico | Fuente gratuita y reproducible. 8 años evitan que la ventana quede justo en el borde de la pandemia | 6 años |
| D-02 | Los tickers sin cobertura completa se excluyen automáticamente, con aviso | No distorsiona el histórico del resto | Recortar todo el histórico o rellenar datos |
| D-03 | Archivo de entrada CSV plano (ticker,clase), clase = equity o fixed_income | Clasificación explícita del usuario, sin inferencias | Clasificación automática por código |
| D-04 | El ticker de renta fija se detecta desde la columna clase y es un parámetro del sistema, no un valor fijo | La plataforma sirve con cualquier universo | Activo de renta fija fijo en el código |
| D-05 | La divisa base es un parámetro aparte del archivo de activos. Conversión automática vía USD como pivote | Un mismo archivo sirve para cualquier divisa base | Divisa dentro del archivo de activos |
| D-06 | Almacenamiento en SQLite con caché por upsert bajo demanda | El análisis es puntual por cartera, no diario | Actualización diaria programada |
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

## 7. Arquitectura de salida

| Codigo | Decisión | Motivo |
|---|---|---|
| D-30 | El cómputo genera ocho tablas CSV (separador ";", decimal ",", UTF-8 con BOM, formato largo): ranking, valor acumulado, pesos por rebalanceo, frontera eficiente, puntos y pesos con toda la muestra, universo y parámetros | Entrada directa para Power BI |
| D-31 | Power BI Desktop como panel local sencillo, de cinco páginas: universo y parámetros, ranking con barras de error, evolución del valor acumulado, riesgo-retorno con frontera y composición de pesos | "Publicar en la Web" gratis tiene limitaciones y no sirve como cara pública |
| D-32 | La cara pública será una app propia en Azure: Container Apps (escala a cero) para servir resultados. El cómputo pesado del walk-forward corre en GitHub Actions y no en Azure | Coste mínimo y cómputo reproducible |
| D-33 | Desarrollo y pruebas en local primero. Azure solo entra al desplegar | Reduce el riesgo |

## 8. Control de cambios y reproducibilidad

- Semilla fija del bootstrap (42) y parámetros versionados en config.json.
- Ejecución siempre desde la raíz del repositorio: python scripts\run_pipeline.py.
- Cada ejecución sobrescribe las ocho tablas de resultados/.
- Cambios que invalidan los resultados y exigen volver a ejecutar el pipeline: universo de activos, divisa base, ventana, frecuencia de rebalanceo, parámetros de Black-Litterman, fracciones de rango y límites por perfil.

## 9. Puntos pendientes de confirmar

1. Incorporar el modelo factorial al backtest en una iteración futura. Requiere pasar al estimador los retornos del factor recortados a cada ventana de entrenamiento.
2. Definir cómo recibirá la app de Azure los resultados generados por GitHub Actions.