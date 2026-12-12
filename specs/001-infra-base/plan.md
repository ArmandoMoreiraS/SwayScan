# Plan 001 — Infraestructura base (entorno de contenedores)

- **Spec:** [spec.md](spec.md)
- **Fecha:** 2026-12-12

## 1. Enfoque
- Un `docker-compose.yml` en la raíz (solo modo desarrollo) con 4 servicios: `postgres` (16), `mongo` (7.0), `backend`
  (Python 3.11, uvicorn `--reload`, código montado) y `frontend` (Node 24, `ng serve` con sondeo de archivos, código montado).
- Configuración solo por `.env` (raíz). Compose lo lee para interpolar; las variables obligatorias usan `${VAR:?mensaje}`,
  así compose aborta nombrando la variable (RF-04) sin imprimir valores. El backend repite la comprobación con
  `pydantic-settings` (campos sin valor por defecto) para el modo sin contenedores.
- Aislamiento: `postgres` y `mongo` no tienen `ports:`. `backend` y `frontend` publican `127.0.0.1:<puerto>:<puerto interno>` (RNF-08, D-006).
- Orden de arranque (RF-11): `healthcheck` en ambas BD y `depends_on: condition: service_healthy` para el backend. Además
  el backend no abre conexiones al arrancar: cada `GET /health` abre una conexión nueva con timeout, así que se recupera solo (RF-08).
- Salud (RF-06/07/08, RNF-02/03): `GET /health` ejecuta en paralelo `check_postgres` y `check_mongo` (funciones síncronas con
  timeout de driver 2 s, lanzadas con `asyncio.to_thread`) y las envuelve en `asyncio.wait_for(..., 3.0)`. Cualquier excepción
  o timeout => `no_disponible`. Siempre HTTP 200; el cuerpo no incluye hosts, versiones ni mensajes de error.
- Frontend: `HealthService` consulta `GET {apiUrl}/health` cada 5 s; un componente raíz muestra backend + cada BD (el frontend
  no calcula nada). `apiUrl` sale de `/config.json`, que el entrypoint del contenedor genera desde `BACKEND_PUBLIC_URL`
  (RF-02); si no existe (modo `npm start` local) se usa `environment.apiUrl`.
- Se mantiene el modo sin contenedores (RF-15): `pyproject.toml`/venv y `npm` siguen funcionando.
- Docker **no está disponible** en el entorno de los agentes: todas las verificaciones con Docker las hace la persona (§4).

## 2. Componentes afectados
| Capa | Archivo / módulo | Cambio |
|---|---|---|
| raíz | `.gitignore` | modificar: añadir `!.env.example` justo después de `.env.*` (no tocar nada más; hay cambios locales sin commit de la persona) |
| raíz | `.env.example` | crear |
| raíz | `docker-compose.yml` | crear |
| raíz | `README.md` | modificar: añadir sección "Entorno con Docker" (RF-13) |
| docs | `docs/contratos/rest-v1.md` | crear (contrato REST v1, recurso salud) |
| backend | `backend/pyproject.toml`, `backend/requirements.txt` | modificar: añadir `psycopg[binary]`, `pymongo` |
| backend | `backend/app/config.py` | modificar: campos de BD |
| backend | `backend/app/infra/__init__.py`, `backend/app/infra/db_checks.py` | crear |
| backend | `backend/app/api/health.py` | modificar |
| backend | `backend/tests/conftest.py`, `test_config.py`, `test_health.py` | crear / reescribir |
| backend | `backend/Dockerfile`, `backend/.dockerignore` | crear |
| frontend | `frontend/src/app/core/services/health.service.ts` (+ `.spec.ts`) | crear |
| frontend | `frontend/src/app/app.config.ts` | modificar: `provideHttpClient()` |
| frontend | `frontend/src/app/app.ts`, `app.html`, `app.scss`, `app.spec.ts` | modificar (se elimina la plantilla de Angular) |
| frontend | `frontend/Dockerfile`, `frontend/docker-entrypoint.sh`, `frontend/.dockerignore` | crear |
| frontend | `frontend/.gitignore` | modificar: añadir `/public/config.json` |
| firmware | — | no se toca |

## 3. Contratos

### 3.1 Variables de entorno (`.env` / `.env.example`)
| Variable | Obligatoria | Ejemplo | Quién la lee |
|---|---|---|---|
| `POSTGRES_USER` | sí | `swayscan` | compose (postgres, backend) |
| `POSTGRES_PASSWORD` | sí | `cambiar_esto` | ídem |
| `POSTGRES_DB` | sí | `swayscan` | ídem |
| `MONGO_USER` | sí | `swayscan` | compose (mongo, backend) |
| `MONGO_PASSWORD` | sí | `cambiar_esto` | ídem |
| `MONGO_DB` | sí | `swayscan` | ídem |
| `BACKEND_PORT` | no (8000) | `8000` | compose (puerto del host) |
| `FRONTEND_PORT` | no (4200) | `4200` | compose (puerto del host) |
| `BACKEND_PUBLIC_URL` | no (`http://localhost:8000`) | `http://localhost:8000` | frontend (entrypoint); debe usar el mismo puerto que `BACKEND_PORT` |
| `CORS_ORIGINS` | no | `["http://localhost:4200","http://127.0.0.1:4200"]` | backend (JSON, formato de pydantic-settings para `list[str]`) |

Dentro de compose, el backend recibe además `POSTGRES_HOST=postgres`, `POSTGRES_PORT=5432`, `MONGO_HOST=mongo`, `MONGO_PORT=27017`
(fijos en el compose, no van en `.env`). Sin contenedores, el backend usa por defecto `localhost`.
Cada variable leída por algún servicio debe estar en `.env.example` (RF-03), salvo las fijas anteriores.

### 3.2 `Settings` (backend/app/config.py)
Campos nuevos: `postgres_host: str = "localhost"`, `postgres_port: int = 5432`, `postgres_user: str`, `postgres_password: str`,
`postgres_db: str`, `mongo_host: str = "localhost"`, `mongo_port: int = 27017`, `mongo_user: str`, `mongo_password: str`,
`mongo_db: str` (los sin valor son obligatorios). Se conservan los campos existentes. `settings = Settings()` sigue a nivel de módulo.

### 3.3 REST v1 — `GET /health` (público, sin login hasta la spec de login)
Respuesta 200 siempre:
```json
{ "estado": "ok", "postgres": "disponible", "mongo": "disponible" }
```
- `estado`: `"ok"` si ambas BD `disponible`; `"degradado"` en cualquier otro caso (incluye ambas caídas).
- `postgres`, `mongo`: `"disponible"` | `"no_disponible"`.
- Sin otros campos (no hosts, versiones ni errores). Reemplaza al `{"status": "ok"}` del esqueleto (v0, sin consumidores).
- Si el backend no responde, el frontend lo interpreta como "backend no alcanzable" (no es parte del cuerpo).

### 3.4 Funciones internas
```python
# backend/app/infra/db_checks.py
def check_postgres(s: Settings) -> bool   # psycopg.connect(..., connect_timeout=2); SELECT 1; True si ok, cualquier excepción -> False
def check_mongo(s: Settings) -> bool      # MongoClient(host,port,username,password,authSource="admin",serverSelectionTimeoutMS=2000); client[db].command("ping"); cierra el cliente; excepción -> False

# backend/app/api/health.py
TIMEOUT_S: float = 3.0
async def _comprobar(fn, *args) -> bool   # asyncio.wait_for(asyncio.to_thread(fn, *args), TIMEOUT_S); TimeoutError/Exception -> False
```
`health.py` importa `check_postgres`/`check_mongo` como `from app.infra import db_checks` y las llama como `db_checks.check_postgres`
(para poder usar `monkeypatch.setattr` en los tests).

### 3.5 Frontend
```ts
export type EstadoBd = 'disponible' | 'no_disponible';
export interface Salud { estado: 'ok' | 'degradado'; postgres: EstadoBd; mongo: EstadoBd; }
export type EstadoBackend = { alcanzable: true; salud: Salud } | { alcanzable: false };
// HealthService (providedIn: 'root'): consultar(): Observable<EstadoBackend>
//   1) GET '/config.json' -> {apiUrl: string}; si falla -> environment.apiUrl (resultado cacheado con shareReplay(1))
//   2) GET `${apiUrl}/health` con timeout(5000); si falla -> {alcanzable:false}. Nunca propaga error.
```
`/config.json` (generado por el entrypoint, no versionado): `{"apiUrl": "<BACKEND_PUBLIC_URL>"}`.

## 4. Estrategia de pruebas
- **Unitarias backend (pytest, sin Docker):** `test_config.py` (variable obligatoria ausente => `ValidationError` que nombra el campo y no contiene
  valores de contraseña); `test_health.py` con `monkeypatch` sobre `db_checks`: ambas ok, mongo caída, postgres caída, ambas caídas, comprobación colgada
  (se reduce `TIMEOUT_S` a 0.2 y la respuesta llega a tiempo con `no_disponible`), excepción en un check, y que el cuerpo tenga exactamente las 3 claves.
  Un test comprueba además `TIMEOUT_S <= 3`.
- **Unitarias frontend (vitest vía `ng test`):** `health.service.spec.ts` con `HttpTestingController` (éxito, error de red => `alcanzable:false`,
  fallback de `config.json`); `app.spec.ts` actualizado.
- **Build:** `cd frontend && npm run build` sin errores (RF-15, constitución VII); `python -m py_compile` / pytest en venv local (RF-15).
- **Verificación estática (agente):** `git check-ignore` para `.env`/`.env.example` (RF-03); grep de que `docker-compose.yml` no tiene `ports:` en
  `postgres`/`mongo` y que ningún puerto publicado omite `127.0.0.1` (RF-05, RNF-08); grep de que no hay `latest` (RNF-05).
- **Verificación con Docker real — la hace la persona (T14, tabla en `tasks.md`):** RF-01, 02, 04 (compose), 05, 07, 08, 09, 10, 11, 12, 13, 14, RNF-01,
  02, 03, 06, 07, 08. No requiere hardware ESP32.

## 5. Riesgos y mitigaciones
- **Recarga en Windows con volúmenes montados:** los eventos de archivo no llegan al contenedor. Mitigación: `WATCHFILES_FORCE_POLLING=true`
  (uvicorn) y `ng serve --poll 2000`.
- **`node_modules` del host (Windows) rompería binarios nativos en Linux:** se monta un volumen con nombre sobre `/app/node_modules`
  (poblado por `npm ci` en la imagen). Si cambia `package-lock.json`, hay que reconstruir y borrar ese volumen (se documenta en el README).
- **Credenciales aplicadas solo al inicializar el volumen:** si se cambian en `.env` con datos ya creados, falla la autenticación; README indica `docker compose down -v`.
- **Pydantic muestra `input_value` en errores de valor inválido:** solo se prueba el caso "falta variable" (no expone valores); el backend nunca imprime `settings`.
- **MongoDB crea la base de forma perezosa:** "bases vacías" en Mongo significa instancia + usuario; la BD aparece al primer escritor (spec 005).
- **Frontend alcanzando `localhost:8000` tras cambiar `BACKEND_PORT`:** `BACKEND_PUBLIC_URL` y `CORS_ORIGINS` deben coherer con los puertos; el README lo advierte.
- **Tiempos (RNF-01):** primera construcción de imágenes (descarga de `onnxruntime`, `npm ci`) no cuenta; se mide con imágenes construidas.
- **Python 3.11 fijado por minor, no por patch** (`python:3.11-slim-bookworm`, `node:24-bookworm-slim`, `postgres:16`, `mongo:7.0`): cumple "sin latest"; los parches pueden variar.

## 6. Decisiones propuestas (para `docs/contexto/decisiones.md`)
**D-007 — Entorno de desarrollo en contenedores y conexión a bases (propuesta):**
1. PostgreSQL con **psycopg 3** (`psycopg[binary]`) y MongoDB con **PyMongo** síncrono, ambos usados desde hilos (`asyncio.to_thread`) para no bloquear el bucle.
   Sin ORM ni Motor por ahora (YAGNI; el ORM/migraciones se deciden en la 002).
2. Contrato REST v1 de salud: `{estado: ok|degradado, postgres|mongo: disponible|no_disponible}`, siempre 200, público y sin detalles internos; nombres en español.
3. Configuración del frontend en tiempo de ejecución mediante `/config.json` generado desde `BACKEND_PUBLIC_URL` (evita reconstruir la imagen al cambiar la URL).
4. Imágenes: `python:3.11-slim-bookworm`, `node:24-bookworm-slim`, `postgres:16`, `mongo:7.0`; backend instalado desde `requirements.txt` (pins) y código montado; `ng serve --poll`.
5. Variables obligatorias validadas por compose (`${VAR:?}`) y por `pydantic-settings`.
