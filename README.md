# SwayScan

Plataforma de 4 celdas de carga con ESP32 para medir peso y validar el centro de presión (COP).

## Estructura

| Carpeta | Contenido |
|---|---|
| `firmware/` | Código del ESP32 (Arduino) |
| `backend/` | Adquisición y procesamiento de datos |
| `frontend/` | Interfaz de usuario |

## Entorno con Docker (desarrollo)

Levanta backend, frontend, PostgreSQL y MongoDB con un solo comando. Es solo para desarrollo (sin TLS ni inicio de sesión todavía).

### Requisitos previos
- Docker Desktop con Compose v2 (`docker compose version` debe responder).
- Windows 11 o Linux.

### Primera vez: configurar `.env`
1. Copiar la plantilla y crear el archivo `.env` en la raíz del repositorio:
   - Windows (PowerShell o cmd): `copy .env.example .env`
   - Linux: `cp .env.example .env`
2. Editar `.env` y **cambiar** `POSTGRES_PASSWORD` y `MONGO_PASSWORD` por contraseñas propias.
   El archivo `.env` no se sube al repositorio (está en `.gitignore`).

### Arrancar
```bash
docker compose up -d --build
```

Cuando los contenedores estén arriba (puede tardar la primera vez mientras se descargan imágenes):

- Frontend: `http://localhost:4200`
- Salud del backend: `http://localhost:8000/health`

Respuesta de ejemplo con ambas bases disponibles:

```json
{ "estado": "ok", "postgres": "disponible", "mongo": "disponible" }
```

Si una base está caída, `estado` vale `degradado` y esa base aparece como `no_disponible`. El contrato completo está en [docs/contratos/rest-v1.md](docs/contratos/rest-v1.md).

### Parar y borrar datos
- Parar los contenedores (los datos se conservan):
  ```bash
  docker compose down
  ```
- Borrar también los datos de PostgreSQL y MongoDB:
  ```bash
  docker compose down -v
  ```
  **Atención:** `down -v` borra de forma irreversible todas las bases de datos del entorno.

### Ver logs
```bash
docker compose logs -f backend
```

### Advertencias
- **Credenciales:** las variables `POSTGRES_*` y `MONGO_*` solo se aplican al crear los volúmenes por primera vez.
  Si cambias una contraseña con datos ya creados, la autenticación falla. En ese caso, haz `docker compose down -v` (borra los datos) y vuelve a arrancar.
- **Cambios en `frontend/package-lock.json`:** reconstruir la imagen y borrar el volumen de dependencias:
  ```bash
  docker compose down
  docker compose build frontend
  docker volume rm <proyecto>_frontend_node_modules
  docker compose up -d
  ```
  `<proyecto>` es el nombre del proyecto de compose (por defecto, el nombre de la carpeta en minúsculas).
- **Puertos:** `BACKEND_PORT` y `FRONTEND_PORT` cambian los puertos del host. `BACKEND_PUBLIC_URL` y `CORS_ORIGINS` deben ser coherentes con esos puertos
  (`BACKEND_PUBLIC_URL` debe usar el mismo puerto que `BACKEND_PORT`, y `CORS_ORIGINS` debe incluir el origen del frontend en formato JSON).
- **Exposición:** los puertos publicados solo escuchan en `127.0.0.1`. PostgreSQL y MongoDB no publican ningún puerto al host.
  No hay TLS ni inicio de sesión todavía (decisión D-006): **no uses datos reales de pacientes** en este entorno.

### Desarrollo sin contenedores
Sigue siendo posible: con el venv del backend (`backend/.venv`) y un `backend/.env` que defina las seis variables obligatorias
(`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `MONGO_USER`, `MONGO_PASSWORD`, `MONGO_DB`), y con `npm start` dentro de `frontend/`.
