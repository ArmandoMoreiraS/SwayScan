# Imagen de desarrollo del frontend (Angular).
# Versión de Node fijada por minor (sin etiqueta flotante): D-007.
FROM node:24-bookworm-slim

WORKDIR /app

# Las dependencias se instalan en la imagen; el código llega por volumen montado en /app
# (en compose, node_modules va en un volumen con nombre para no mezclar binarios de Windows).
COPY package.json package-lock.json ./
RUN npm ci

COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

EXPOSE 4200

ENTRYPOINT ["docker-entrypoint.sh"]
