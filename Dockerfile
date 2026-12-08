FROM python:3.12-slim
WORKDIR /app
COPY . /app
RUN pip install --no-cache-dir -r requirements-lock.txt
RUN useradd --create-home riego && mkdir -p /app/datos && chown riego:riego /app/datos
USER riego
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RIEGO_DB=/app/datos/ejecuciones.sqlite3
EXPOSE 8765
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/estado',timeout=2)"
CMD ["python", "servidor.py", "--host", "0.0.0.0", "--port", "8765"]
