FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATA_DIR=/app/data \
    DB_PATH=/app/data/electricity.db \
    BILLS_DIR=/app/data/bills

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py db.py calculations.py charts.py excel_export.py sample_data.py docker-entrypoint.sh ./

# The entrypoint starts as root only to fix ownership of the bind-mounted
# /app/data volume, then drops to the non-root appuser to run the app.
RUN useradd --create-home appuser \
    && mkdir -p /app/data/bills \
    && chown -R appuser:appuser /app \
    && chmod +x /app/docker-entrypoint.sh
ENTRYPOINT ["/app/docker-entrypoint.sh"]

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')" || exit 1

CMD ["streamlit", "run", "app.py", \
     "--server.port=8501", \
     "--server.address=0.0.0.0", \
     "--server.headless=true", \
     "--browser.gatherUsageStats=false"]
