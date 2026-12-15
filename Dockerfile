FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PORTFOLIOQUANT_CATALOGO_URL=https://raw.githubusercontent.com/Rolando-Stiwan/PortfolioQuant/datos/catalogo.db

WORKDIR /app

# Primero lo que cambia poco (dependencias), para aprovechar la caché de Docker
COPY pyproject.toml ./
COPY src ./src
RUN pip install ".[app]"

# Después el resto del código
COPY app ./app
COPY scripts ./scripts
COPY catalogo ./catalogo

# Usuario sin permisos de administrador; carpetas donde la app escribe
RUN useradd --create-home appuser \
    && mkdir -p /app/data /app/resultados \
    && chown -R appuser:appuser /app/data /app/resultados
USER appuser

EXPOSE 8501

CMD ["streamlit", "run", "app/streamlit_app.py", \
     "--server.port=8501", "--server.address=0.0.0.0", \
     "--server.headless=true", "--browser.gatherUsageStats=false"]