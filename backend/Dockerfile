# Imagen de desarrollo del backend (FastAPI).
# Versión de Python fijada por minor (sin etiqueta flotante): D-007.
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

# Dependencias con versiones fijadas en requirements.txt.
# El código llega por volumen montado en /app (en compose), así que el paquete no se instala.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8000

# --reload: recarga al cambiar el código montado (en Windows requiere WATCHFILES_FORCE_POLLING, ver compose).
# Ping del WebSocket cada 2 s con timeout de 2 s: detecta la caída del ESP32 en ≤ 4 s (RNF-05).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--ws-ping-interval", "2", "--ws-ping-timeout", "2"]
