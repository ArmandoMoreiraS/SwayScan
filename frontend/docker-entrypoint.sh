#!/bin/sh
# Entrypoint del contenedor del frontend (modo desarrollo).
# Se ejecuta en cada arranque del contenedor, así que cambiar BACKEND_PUBLIC_URL
# en .env no obliga a reconstruir la imagen.
set -e

# Genera public/config.json con la URL pública del backend.
# La app lo lee al arrancar (HealthService). No se imprime ninguna variable de entorno.
printf '{"apiUrl": "%s"}\n' "${BACKEND_PUBLIC_URL:-http://localhost:8000}" > /app/public/config.json

# Sustituye el proceso del shell por ng serve (recibe las señales de parada del contenedor).
# --poll: los cambios de archivo llegan a través de volúmenes montados desde Windows.
exec npx ng serve --host 0.0.0.0 --port 4200 --poll 2000
