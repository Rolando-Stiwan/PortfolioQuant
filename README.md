# PortfolioQuant

Plataforma de construcción de carteras: eliges 15 acciones y 1 activo de renta fija de un catálogo, la divisa base y la fecha de inicio, y compara **1/N**, **Risk Parity** y **Markowitz** con estimadores **histórico**, **shrinkage** y **Black-Litterman**, con backtest walk-forward y bootstrap por bloques.

**App en vivo:** https://portfolioquant.ashyplant-1e73b9d1.italynorth.azurecontainerapps.io/

> La app se apaga cuando nadie la usa para no gastar crédito. La primera visita tras un rato de inactividad puede tardar unos segundos más en cargar.

> **Aviso:** es un backtest histórico, no una recomendación de inversión. Lo ocurrido en el pasado no garantiza resultados futuros.

## Qué hace

- **Entrada:** 15 acciones y 1 de renta fija (del catálogo de 68 activos), divisa base (EUR o USD) y fecha desde la que se toman los datos.
- **Métodos:** 1/N (referencia), Risk Parity y Markowitz (mínima varianza, máximo Sharpe y punto del perfil de riesgo).
- **Perfiles:** conservador, moderado y agresivo, con límites distintos de concentración, posiciones cortas y renta fija.
- **Estimadores:** histórico, shrinkage (Ledoit-Wolf) y Black-Litterman con una señal de momentum.
- **Validación:** backtest walk-forward (en cada rebalanceo solo se usan datos anteriores) y Sharpe fuera de muestra con error típico por bootstrap circular por bloques. Cada estrategia recibe un veredicto frente a la mejor y frente a 1/N.
- **Salida:** seis pestañas en la app: ranking, valor acumulado, pesos, frontera eficiente, universo y parámetros.

El objetivo no es demostrar que el optimizador gana, sino mostrar qué funciona, y con qué evidencia, para el universo que el usuario escoge. No se fija un método ganador general.

El modelo factorial está implementado, pero queda fuera del backtest y del ranking.

## Arquitectura

```
   GitHub Actions (cada día, 05:30 UTC)
   preparar_catalogo.py
   Yahoo Finance + FRED  ──►  valida  ──►  catalogo.db
                                              │  si la validación falla,
                                              │  no se publica nada
                                              ▼
                                    rama "datos" (un solo commit
                                    que se sobrescribe cada día)
                                              │
                                              │ descarga al arrancar
                                              │ y una vez al día
                                              ▼
   GitHub Actions (al cambiar el código)    Azure Container Apps
   construye la imagen Docker ──► GHCR ──►  app Streamlit (1 réplica)
                                              │
                                              │ cada cálculo: subproceso
                                              ▼
                                         scripts/run_app.py
                                         lee el catálogo ► 8 CSV
```

**Datos.** Un workflow diario descarga precios (Yahoo Finance) y tasas libres de riesgo (FRED) desde 2018, valida el resultado (sin tickers fallidos, precios positivos, último dato con menos de 7 días de desfase, tasas presentes) y lo publica como un único archivo SQLite en la rama `datos`. Si la validación falla, el catálogo anterior se mantiene.

**App.** Al arrancar y una vez al día, la app descarga ese archivo a un archivo temporal, comprueba que es válido y solo entonces sustituye el anterior. Si hay un cálculo en marcha, aplaza el cambio.

**Cálculo.** Cada cálculo es un subproceso de `scripts/run_app.py` con un tiempo máximo de 5 minutos. Un candado global en archivo permite un solo cálculo a la vez, algo que solo es válido con una réplica. Los resultados de cada cálculo se guardan en una carpeta propia, enlazada desde la dirección web, y se borran pasada 1 hora.

**Despliegue.** La imagen Docker se publica en GHCR y se ejecuta en Azure Container Apps (plan de consumo, región Italy North, mínimo 0 y máximo 1 réplicas).

## Estructura del repositorio

```
app/                      Interfaz Streamlit, candado, ejecución en segundo plano, descarga del catálogo
catalogo/activos.csv      Catálogo de activos (ticker, clase, nombre)
scripts/
  preparar_catalogo.py    Descarga y valida el catálogo (lo ejecuta el workflow diario)
  run_app.py              Pipeline reducido que usa la app (lee del catálogo)
  run_pipeline.py         Pipeline completo original (descarga y backtests de sensibilidad)
src/portfolioquant/
  data/                   Catálogo, precios, divisas, tasas libres de riesgo, SQLite
  estimadores/            Retornos, histórico, shrinkage, factorial, Black-Litterman, Sharpe
  optimizacion/           Markowitz, Risk Parity, 1/N
  backtesting/            Walk-forward, métricas, comparación con bootstrap
  resultados/             Exportación a CSV
.github/workflows/        Actualización diaria del catálogo y publicación de la imagen
Dockerfile
pyproject.toml
config.json
tickers.txt
```

## Ejecutarlo en local

Requisitos: Python 3.12.

```
python -m venv .venv
.venv\Scripts\activate.bat
pip install -e ".[app]"
```

Para generar el catálogo hace falta una clave de FRED en un archivo `.env` en la raíz:

```
FRED_API_KEY=tu_clave
```

```
python scripts/preparar_catalogo.py
streamlit run app/streamlit_app.py
```

Si el catálogo local ya existe, no hace falta repetir el primer comando. La descarga automática desde GitHub solo se activa si existe la variable de entorno `PORTFOLIOQUANT_CATALOGO_URL`, que el `Dockerfile` ya define. En local no está definida y se usa tu `data/catalogo.db`.

Para el pipeline completo (sin app), desde la raíz: `python scripts\run_pipeline.py`.

> En Windows, `cvxpy` se importa antes que el resto de librerías para evitar un fallo conocido de OSQP.

## Docker

```
docker build -t portfolioquant .
docker run --rm -p 8501:8501 portfolioquant
```

El contenedor descarga el catálogo al arrancar. Después, abre `http://localhost:8501`.

## Salidas del cálculo

Ocho tablas CSV (separador `;`, decimal `,`, UTF-8 con BOM, formato largo): `ranking_metodos`, `valor_acumulado`, `pesos_rebalanceo`, `frontera_eficiente`, `puntos_muestra_completa`, `pesos_muestra_completa`, `universo` y `parametros`. La tabla `parametros` usa punto decimal.

## Limitaciones

- El catálogo es una lista fija de activos que existen hoy: **sesgo de supervivencia** que tiende a favorecer los resultados.
- Los **ADR OTC** se negocian poco y sus precios pueden ser menos fiables. En APNHY, en torno al 38 % de los días el precio no cambia.
- El ranking usa un único periodo de prueba, y el contraste frente al mejor no corrige la selección entre muchas candidatas. "Empate estadístico" significa que no se puede separar, no que sean iguales.
- El prior de Black-Litterman es plano (mismo retorno esperado para todos los activos), no de equilibrio de mercado.
- El coste de transacción es 0 por defecto, lo que favorece a los métodos con más rotación.
- Datos gratuitos de Yahoo Finance, sin garantía. La fecha del último dato se muestra siempre en la app.
- Un solo cálculo a la vez y con un máximo de 5 minutos.

La lista completa y los motivos de cada decisión están en la documentación.

## Documentación

- [Decisiones técnicas](decisiones_técnicas.md): qué se decidió, por qué y qué se descartó.
- [Desarrollo](desarrollo.md): procedimiento y fórmulas.


## Licencia

MIT. Ver el archivo [LICENSE](LICENSE).


## Autor

Rolando Stiwan Rodriguez · [@Rolando-Stiwan](https://github.com/Rolando-Stiwan)