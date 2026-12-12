# Tareas 001 — Infraestructura base

- **Plan:** [plan.md](plan.md)
- Leyenda: `[ ]` pendiente · `[x]` hecha · `[P]` paralelizable
- Reglas generales: comentarios y nombres en español; no tocar `firmware/`; no modificar nada del `.gitignore` salvo lo indicado en T01
  (tiene cambios locales sin commit de la persona: `*.csv`, `circuito/`); no imprimir ni escribir contraseñas reales en ningún archivo.
- Docker no está instalado para el agente: las tareas no ejecutan `docker`. La verificación con Docker está en T16 (la hace la persona).
- Orden: contratos/config (T01–T05) → tests (T06) → implementación backend (T07–T08) → frontend (T09–T12) → contenedores (T13–T15) → verificación (T16).

## T01 — `.env.example` y excepción en `.gitignore`  `[ ]` `[P]`
- **Cubre:** RF-02, RF-03
- **Depende de:** —
- **Archivos:** `.gitignore` (raíz), `.env.example` (raíz, nuevo)
- **Qué hacer:**
  1. En `.gitignore`, usando una edición puntual (NO reescribir el archivo), insertar la línea `!.env.example` inmediatamente después de la línea `.env.*`. No cambiar nada más.
  2. Crear `.env.example` con un comentario por variable y estos valores (sin secretos reales):
     `POSTGRES_USER=swayscan`, `POSTGRES_PASSWORD=cambiar_esto`, `POSTGRES_DB=swayscan`, `MONGO_USER=swayscan`, `MONGO_PASSWORD=cambiar_esto`,
     `MONGO_DB=swayscan`, `BACKEND_PORT=8000`, `FRONTEND_PORT=4200`, `BACKEND_PUBLIC_URL=http://localhost:8000`,
     `CORS_ORIGINS=["http://localhost:4200","http://127.0.0.1:4200"]`.
     Comentarios: indicar que las contraseñas deben cambiarse, que solo se aplican al crear el volumen, que `BACKEND_PUBLIC_URL` debe usar el mismo puerto que `BACKEND_PORT`
     y que `CORS_ORIGINS` debe incluir el origen del frontend (formato JSON).
- **Hecho cuando:** `git check-ignore -v .env.example` no imprime nada (código de salida 1); `git check-ignore -v .env` sí lo ignora; `git status --short` muestra `.env.example` como nuevo y `.gitignore` conserva sus líneas `*.csv` y `circuito/` (`git diff .gitignore` muestra solo `!.env.example` además de los cambios previos de la persona).

## T02 — Contrato REST v1 (salud)  `[ ]` `[P]`
- **Cubre:** RF-06, RF-07
- **Depende de:** —
- **Archivos:** `docs/contratos/rest-v1.md` (nuevo; la carpeta `docs/contratos/` no existe todavía)
- **Qué hacer:** documentar, con encabezado "REST v1 — versión 1.0 — 2026-12-12", el recurso `GET /health` exactamente como en `specs/001-infra-base/plan.md` §3.3: respuesta 200 siempre,
  JSON `{"estado": "ok"|"degradado", "postgres": "disponible"|"no_disponible", "mongo": "disponible"|"no_disponible"}`, reglas de `estado`, sin otros campos, público (sin login por D-006),
  y que el esqueleto previo `{"status":"ok"}` queda reemplazado. Incluir ejemplos: ambas disponibles; mongo caída (`estado: degradado`).
  Añadir sección "Cambios" con la entrada v1.0.
- **Hecho cuando:** el archivo existe y contiene los tres ejemplos de campos exactos (`estado`, `postgres`, `mongo`) y los valores `disponible`/`no_disponible`/`ok`/`degradado`.

## T03 — Dependencias de BD en el backend  `[ ]` `[P]`
- **Cubre:** RF-06, RF-15
- **Depende de:** —
- **Archivos:** `backend/pyproject.toml`, `backend/requirements.txt`
- **Qué hacer:** en `pyproject.toml`, añadir `"psycopg[binary]"` y `"pymongo"` a `dependencies`. Con el venv del backend activado
  (`backend/.venv`; Windows: `backend/.venv/Scripts/python.exe -m pip install "psycopg[binary]" pymongo`), obtener con `pip freeze` las versiones instaladas de `psycopg`,
  `psycopg-binary`, `pymongo` y `dnspython` (si se instaló) y añadir esas líneas `nombre==versión` a `backend/requirements.txt` en orden alfabético con el resto (no reescribir las existentes).
- **Hecho cuando:** `backend/.venv/Scripts/python.exe -c "import psycopg, pymongo"` no falla y `requirements.txt` contiene `psycopg==`, `psycopg-binary==` y `pymongo==`.

## T04 — Settings con variables de BD  `[ ]`
- **Cubre:** RF-02, RF-04, RNF-06
- **Depende de:** —
- **Archivos:** `backend/app/config.py`
- **Qué hacer:** en la clase `Settings` existente (conservar `model_config` y los campos actuales) añadir, con estos nombres y tipos:
  `postgres_host: str = "localhost"`, `postgres_port: int = 5432`, `postgres_user: str`, `postgres_password: str`, `postgres_db: str`,
  `mongo_host: str = "localhost"`, `mongo_port: int = 27017`, `mongo_user: str`, `mongo_password: str`, `mongo_db: str`.
  Los que no llevan valor por defecto son obligatorios. No imprimir ni loguear `settings` en ningún lado. Dejar `settings = Settings()` al final.
- **Hecho cuando:** con las seis variables obligatorias definidas en el entorno, `cd backend && python -c "from app.config import settings; print(settings.postgres_host)"` imprime `localhost`;
  sin ellas, falla con `ValidationError` que menciona `postgres_password` (el nombre del campo, no un valor).

## T05 — Tests de configuración (conftest + test_config)  `[ ]`
- **Cubre:** RF-04, RNF-06
- **Depende de:** T04
- **Archivos:** `backend/tests/conftest.py` (nuevo), `backend/tests/test_config.py` (nuevo)
- **Qué hacer:**
  1. `conftest.py`: al inicio del módulo (antes de que se importe `app`), con `os.environ.setdefault`, definir `POSTGRES_USER=u`, `POSTGRES_PASSWORD=p-test`, `POSTGRES_DB=d`,
     `MONGO_USER=u`, `MONGO_PASSWORD=m-test`, `MONGO_DB=d` (valores de prueba, no reales).
  2. `test_config.py`: importar `Settings` de `app.config`. Test `test_falta_password_postgres`: con `monkeypatch.delenv("POSTGRES_PASSWORD")` y
     `Settings(_env_file=None)` se espera `pydantic.ValidationError`; comprobar que `"postgres_password"` aparece en `str(exc.value)` (o en `exc.value.errors()[*]["loc"]`) y que el texto `"m-test"` NO aparece.
     Test `test_valores_por_defecto`: con las variables de conftest, `Settings(_env_file=None)` tiene `postgres_host == "localhost"` y `mongo_port == 27017`.
- **Hecho cuando:** `cd backend && python -m pytest tests/test_config.py -q` pasa (2 tests).

## T06 — Tests de salud (escritos antes de la implementación)  `[ ]`
- **Cubre:** RF-06, RF-07, RF-08, RNF-02, RNF-03, RNF-06
- **Depende de:** T05
- **Archivos:** `backend/tests/test_health.py` (reescribir; hoy espera `{"status": "ok"}`)
- **Qué hacer:** con `TestClient(app)` y `monkeypatch.setattr(db_checks, "check_postgres", lambda s: ...)` / `check_mongo` (donde `from app.infra import db_checks`), escribir:
  - `test_ambas_disponibles`: ambas True => 200 y `json == {"estado":"ok","postgres":"disponible","mongo":"disponible"}`.
  - `test_mongo_caida`: mongo False => `estado=="degradado"`, `postgres=="disponible"`, `mongo=="no_disponible"`, status 200.
  - `test_postgres_caida`: simétrico.
  - `test_ambas_caidas`: ambas False => `degradado`, ambas `no_disponible`, 200.
  - `test_excepcion_en_check`: un check lanza `RuntimeError("secreto-xyz")` => `no_disponible` y `"secreto-xyz"` no aparece en `r.text`.
  - `test_check_colgado_responde_a_tiempo`: `monkeypatch.setattr("app.api.health.TIMEOUT_S", 0.2)`; el check de mongo hace `time.sleep(1)` y devuelve True; medir con `time.monotonic()`:
    la respuesta tarda `< 0.9` s y `mongo == "no_disponible"`, `postgres == "disponible"`.
  - `test_timeout_maximo_3s`: `from app.api import health; assert health.TIMEOUT_S <= 3`.
  - `test_solo_tres_claves`: `set(json) == {"estado","postgres","mongo"}`.
  Estos tests fallan hasta completar T07–T08 (es lo esperado).
- **Hecho cuando:** el archivo existe y `python -m pytest tests/test_health.py -q` colecta 8 tests (fallan por falta de `app.infra`; se verifica en T08).

## T07 — Comprobaciones de BD  `[ ]`
- **Cubre:** RF-06, RF-07, RF-08, RNF-03, RNF-06
- **Depende de:** T03, T04
- **Archivos:** `backend/app/infra/__init__.py` (vacío), `backend/app/infra/db_checks.py` (nuevo)
- **Qué hacer:** implementar dos funciones síncronas con las firmas de plan §3.4:
  `check_postgres(s: Settings) -> bool`: `psycopg.connect(host=s.postgres_host, port=s.postgres_port, user=s.postgres_user, password=s.postgres_password, dbname=s.postgres_db, connect_timeout=2)`
  en un `with`, ejecuta `SELECT 1`, devuelve True; `except Exception: return False`.
  `check_mongo(s: Settings) -> bool`: `pymongo.MongoClient(host=s.mongo_host, port=s.mongo_port, username=s.mongo_user, password=s.mongo_password, authSource="admin", serverSelectionTimeoutMS=2000)`,
  `client[s.mongo_db].command("ping")`, cierra el cliente en `finally`, devuelve True; `except Exception: return False`.
  Usar argumentos con nombre (no URL con contraseña). No registrar en logs ni imprimir la excepción ni credenciales.
- **Hecho cuando:** `cd backend && python -c "from app.infra import db_checks; from app.config import settings; print(db_checks.check_postgres(settings), db_checks.check_mongo(settings))"` (con variables de prueba y sin BD local) imprime `False False` en ≲ 5 s sin traza ni credenciales.

## T08 — Endpoint `/health`  `[ ]`
- **Cubre:** RF-06, RF-07, RF-08, RF-14, RNF-02, RNF-03
- **Depende de:** T06, T07
- **Archivos:** `backend/app/api/health.py`
- **Qué hacer:** reemplazar el contenido por: `TIMEOUT_S: float = 3.0`; `async def _comprobar(fn, *args) -> bool` que hace `await asyncio.wait_for(asyncio.to_thread(fn, *args), TIMEOUT_S)`
  y devuelve False ante cualquier excepción (incluida `TimeoutError`) — debe leer `TIMEOUT_S` en cada llamada (variable global del módulo) para que el test pueda cambiarla;
  endpoint `@router.get("/health")` `async def health() -> dict` que lanza ambas comprobaciones con `asyncio.gather` llamando a `db_checks.check_postgres` y `db_checks.check_mongo`
  (`from app.infra import db_checks`, `from app.config import settings`) y devuelve `{"estado": "ok" | "degradado", "postgres": "disponible" | "no_disponible", "mongo": ...}`
  (`ok` solo si ambas True). No importar `serial_reader` ni abrir puertos serie (RF-14).
- **Hecho cuando:** `cd backend && python -m pytest -q` pasa completo (config + health, incluido el test del check colgado) y `ruff check app tests` sin errores.

## T09 — Tests del servicio de salud (frontend)  `[ ]` `[P]`
- **Cubre:** RF-10, RF-02
- **Depende de:** —
- **Archivos:** `frontend/src/app/core/services/health.service.spec.ts` (nuevo)
- **Qué hacer:** con `provideHttpClient()`, `provideHttpClientTesting()` y `HttpTestingController` (vitest, estilo de `app.spec.ts`), escribir tests sobre `HealthService.consultar()` (contrato plan §3.5):
  1) `config.json` responde `{apiUrl:"http://x:9"}` y `GET http://x:9/health` responde `{estado:"ok",postgres:"disponible",mongo:"disponible"}` => emite `{alcanzable:true, salud:{...}}`.
  2) `config.json` falla (404) => se usa `environment.apiUrl` (importar `environment` de `../../../environments/environment`) para pedir `/health`.
  3) `/health` falla con error de red (`req.error(new ProgressEvent('error'))`) => emite `{alcanzable:false}` y no lanza error.
  4) respuesta degradada (`mongo:"no_disponible"`) se transmite tal cual en `salud`.
- **Hecho cuando:** el archivo existe (los tests fallarán hasta T10; se verifica allí).

## T10 — `HealthService`  `[ ]`
- **Cubre:** RF-10, RF-02
- **Depende de:** T09
- **Archivos:** `frontend/src/app/core/services/health.service.ts` (nuevo), `frontend/src/app/app.config.ts`
- **Qué hacer:** crear el servicio `@Injectable({providedIn:'root'})` con los tipos `EstadoBd`, `Salud`, `EstadoBackend` exportados exactamente como en plan §3.5 y el método `consultar(): Observable<EstadoBackend>`:
  obtiene `apiUrl` con `HttpClient.get<{apiUrl:string}>('/config.json')` (catchError => `of({apiUrl: environment.apiUrl})`, `shareReplay(1)`), luego
  `switchMap` a `http.get<Salud>(`${apiUrl}/health`).pipe(timeout(5000), map(salud => ({alcanzable:true, salud})), catchError(() => of({alcanzable:false})))`.
  En `app.config.ts` añadir `provideHttpClient()` a `providers` (importar de `@angular/common/http`).
- **Hecho cuando:** `cd frontend && npx ng test --no-watch` pasa los 4 tests de `health.service.spec.ts`.

## T11 — Componente raíz con estado del backend  `[ ]`
- **Cubre:** RF-09, RF-10
- **Depende de:** T10
- **Archivos:** `frontend/src/app/app.ts`, `app.html`, `app.scss`, `app.spec.ts`
- **Qué hacer:** quitar por completo la plantilla de bienvenida de Angular de `app.html` (reemplazar el archivo) y de `app.scss` (dejar estilos mínimos propios).
  `App` inyecta `HealthService` y mantiene un `signal<EstadoBackend | null>(null)` actualizado con `timer(0, 5000).pipe(switchMap(() => health.consultar()))`
  (suscripción limpiada con `takeUntilDestroyed`). `app.html` muestra: título "SwayScan"; una línea "Backend: alcanzable / no alcanzable" (mientras `null`: "consultando...");
  si es alcanzable, dos líneas "PostgreSQL: disponible|no disponible" y "MongoDB: disponible|no disponible" (usar `@if`); y un pie fijo:
  "Herramienta de investigación y apoyo; sus resultados no constituyen un diagnóstico médico." Mantener `<router-outlet />`.
  Actualizar `app.spec.ts`: `should create the app` se conserva; reemplazar el test del `h1` "Hello, swayscan-web" por uno que provea `provideHttpClient()` + `provideHttpClientTesting()`
  y compruebe que el texto contiene "SwayScan" y que (tras responder `config.json` y `/health` simulados con `HttpTestingController`) aparece "PostgreSQL: disponible" y, con `mongo:"no_disponible"`, "MongoDB: no disponible"; y otro con error de red que muestra "no alcanzable".
- **Hecho cuando:** `cd frontend && npx ng test --no-watch` pasa todos los tests y `npm run build` termina sin errores.

## T12 — Entrypoint y Dockerfile del frontend  `[ ]` `[P]`
- **Cubre:** RF-02, RF-09, RNF-05
- **Depende de:** —
- **Archivos:** `frontend/Dockerfile`, `frontend/docker-entrypoint.sh`, `frontend/.dockerignore`, `frontend/.gitignore`
- **Qué hacer:**
  - `Dockerfile`: `FROM node:24-bookworm-slim`; `WORKDIR /app`; `COPY package.json package-lock.json ./`; `RUN npm ci`; `COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh`;
    `RUN chmod +x /usr/local/bin/docker-entrypoint.sh`; `EXPOSE 4200`; `ENTRYPOINT ["docker-entrypoint.sh"]`. (El código llega por volumen montado en `/app`.)
  - `docker-entrypoint.sh` (`#!/bin/sh`, `set -e`, **finales de línea LF**): escribir en `/app/public/config.json` el JSON `{"apiUrl": "${BACKEND_PUBLIC_URL:-http://localhost:8000}"}` (con `printf`),
    luego `exec npx ng serve --host 0.0.0.0 --port 4200 --poll 2000`. No imprimir variables de entorno.
  - `.dockerignore`: `node_modules`, `.angular`, `dist`, `public/config.json`.
  - `frontend/.gitignore`: añadir al final la línea `/public/config.json`.
- **Hecho cuando:** `git check-ignore frontend/public/config.json` lo ignora; `file frontend/docker-entrypoint.sh` (o `grep -c $'\r'`) confirma que no tiene `\r`; `sh -n frontend/docker-entrypoint.sh` sin errores. (El arranque real se verifica en T16.)

## T13 — Dockerfile del backend  `[ ]` `[P]`
- **Cubre:** RF-01, RF-14, RNF-05
- **Depende de:** T03
- **Archivos:** `backend/Dockerfile`, `backend/.dockerignore`
- **Qué hacer:**
  - `Dockerfile`: `FROM python:3.11-slim-bookworm`; `ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app`; `WORKDIR /app`; `COPY requirements.txt .`;
    `RUN pip install --no-cache-dir -r requirements.txt`; `EXPOSE 8000`; `CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]`. (El código llega por volumen montado en `/app`; sin instalar el paquete.)
  - `.dockerignore`: `.venv`, `__pycache__`, `.pytest_cache`, `.ruff_cache`, `.env`, `*.egg-info`.
- **Hecho cuando:** los archivos existen; `grep -n "latest" backend/Dockerfile` sin resultados. (La construcción real se verifica en T16.)

## T14 — `docker-compose.yml`  `[ ]`
- **Cubre:** RF-01, RF-02, RF-04, RF-05, RF-11, RF-12, RF-14, RNF-05, RNF-08
- **Depende de:** T01, T12, T13
- **Archivos:** `docker-compose.yml` (raíz)
- **Qué hacer:** definir (sin clave `version`, sin `latest`):
  - `postgres`: `image: postgres:16`; environment `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` con la forma `${POSTGRES_PASSWORD:?Falta POSTGRES_PASSWORD en .env (copiar .env.example)}` (un mensaje análogo para cada una);
    `volumes: [pgdata:/var/lib/postgresql/data]`; healthcheck `["CMD-SHELL","pg_isready -U $$POSTGRES_USER -d $$POSTGRES_DB"]` interval 3s, timeout 3s, retries 20. **Sin `ports:`**.
  - `mongo`: `image: mongo:7.0`; `MONGO_INITDB_ROOT_USERNAME=${MONGO_USER:?...}`, `MONGO_INITDB_ROOT_PASSWORD=${MONGO_PASSWORD:?...}`, `MONGO_INITDB_DATABASE=${MONGO_DB:?...}`; volumen `mongodata:/data/db`;
    healthcheck `["CMD","mongosh","--quiet","--eval","db.adminCommand('ping').ok"]` interval 5s, timeout 5s, retries 20, start_period 10s. **Sin `ports:`**.
  - `backend`: `build: ./backend`; environment: `POSTGRES_HOST=postgres`, `POSTGRES_PORT=5432`, `POSTGRES_USER/PASSWORD/DB` y `MONGO_HOST=mongo`, `MONGO_PORT=27017`, `MONGO_USER/PASSWORD/DB` (los seis con `${VAR:?...}`),
    `CORS_ORIGINS=${CORS_ORIGINS:-["http://localhost:4200","http://127.0.0.1:4200"]}`, `WATCHFILES_FORCE_POLLING=true`; `volumes: [./backend:/app]`;
    `ports: ["127.0.0.1:${BACKEND_PORT:-8000}:8000"]`; `depends_on` de `postgres` y `mongo` con `condition: service_healthy`; `restart: unless-stopped`.
  - `frontend`: `build: ./frontend`; environment `BACKEND_PUBLIC_URL=${BACKEND_PUBLIC_URL:-http://localhost:8000}`; `volumes: [./frontend:/app, frontend_node_modules:/app/node_modules]`;
    `ports: ["127.0.0.1:${FRONTEND_PORT:-4200}:4200"]`; `depends_on: [backend]`.
  - `volumes:` declarar `pgdata`, `mongodata`, `frontend_node_modules`.
  Comentarios breves en español sobre cada decisión (puertos en 127.0.0.1 hasta la spec del proxy, D-006).
- **Hecho cuando (estático):** `grep -n "ports:" -A1 docker-compose.yml` muestra `127.0.0.1:` en cada puerto publicado y solo en `backend` y `frontend`; ningún `ports:` bajo `postgres`/`mongo`; `grep -in latest docker-compose.yml` sin resultados;
  `python -c "import yaml; yaml.safe_load(open('docker-compose.yml'))"` (PyYAML está en el venv) no falla. (`docker compose config` lo ejecuta la persona en T16.)

## T15 — README: entorno con Docker  `[ ]`
- **Cubre:** RF-13, RF-12, RF-15
- **Depende de:** T14
- **Archivos:** `README.md` (raíz; añadir sección, no reescribir el resto)
- **Qué hacer:** añadir sección "Entorno con Docker (desarrollo)" con: requisitos previos (Docker Desktop con compose v2; Windows 11 o Linux); crear `.env`
  (`copy .env.example .env` / `cp`) y cambiar las contraseñas; arrancar `docker compose up -d --build`; URLs (`http://localhost:4200`, `http://localhost:8000/health`) y ejemplo de respuesta de salud;
  parar `docker compose down`; borrar datos `docker compose down -v` (advertir: borra PostgreSQL y MongoDB); ver logs `docker compose logs -f backend`;
  advertencias: las credenciales solo se aplican al crear el volumen (si se cambian, `down -v`); si cambia `frontend/package-lock.json` ejecutar `docker compose build frontend` y borrar el volumen `frontend_node_modules`
  (`docker compose down` y `docker volume rm <proyecto>_frontend_node_modules`); `BACKEND_PUBLIC_URL`/`CORS_ORIGINS` deben ser coherentes con los puertos;
  puertos publicados solo en 127.0.0.1 y sin TLS ni login (D-006: no usar datos reales de pacientes); BD no expuestas; desarrollo sin contenedores (venv + `backend/.env` con las seis variables obligatorias, `npm start` en `frontend/`) sigue soportado;
  enlace al contrato `docs/contratos/rest-v1.md`.
- **Hecho cuando:** la sección existe y menciona literalmente los comandos `docker compose up -d --build`, `docker compose down` y `docker compose down -v`.

## T16 — Verificación con Docker real (la hace la persona)  `[ ]`
- **Cubre:** RF-01, RF-02, RF-04, RF-05, RF-07, RF-08, RF-09, RF-10, RF-11, RF-12, RF-14, RNF-01, RNF-02, RNF-03, RNF-06, RNF-07, RNF-08
- **Depende de:** T01–T15
- **Archivos:** ninguno (se registra el resultado en `estado.md`)
- **Qué hacer / criterios** (PowerShell en la raíz del repo, tras `copy .env.example .env`):
  | # | Comprobación | Pasa si |
  |---|---|---|
  | 1 | `docker compose config` | no da error; (RF-02) |
  | 2 | Borrar `.env` y `docker compose up` / luego con `.env` sin `POSTGRES_PASSWORD` | falla nombrando la variable; sin imprimir contraseñas (RF-04) |
  | 3 | `Measure-Command { docker compose up -d }` con imágenes ya construidas, luego sondear `curl http://localhost:8000/health` | `estado:ok` en ≤ 120 s (RNF-01, RF-01, RF-11) |
  | 4 | `curl.exe -w "%{time_total}" http://localhost:8000/health` con todo arriba | < 1 s (RNF-02) |
  | 5 | `docker compose ps` y `docker compose port postgres 5432` / `mongo 27017`; `Test-NetConnection localhost -Port 5432` y `27017` (si tienes un Postgres local en 5432, fíate de `docker compose ps`) | postgres y mongo sin puertos publicados; conexión rechazada (RF-05) |
  | 6 | `docker compose ps` / `docker port` de backend y frontend; probar desde otro equipo de la red a `http://<IP-del-host>:8000/health` | solo `127.0.0.1:...` publicado; desde otro equipo rechaza (RNF-08) |
  | 7 | `docker compose stop mongo` y consultar salud (también midiendo tiempo); luego `docker compose start mongo` y consultar de nuevo sin reiniciar backend; repetir con `postgres` | `degradado` con la base marcada `no_disponible` y respuesta ≤ 3 s; vuelve a `ok` sin reiniciar backend (RF-07, RF-08, RNF-03) |
  | 8 | Detener ambas bases a la vez y consultar salud | responde ≤ ~3 s, ambas `no_disponible` (RNF-03) |
  | 9 | Abrir `http://localhost:4200` | carga la app, muestra backend y ambas BD disponibles, sin errores en la consola (RF-09, RF-10) |
  | 10 | `docker compose stop backend` con la página abierta | en ≤ ~10 s muestra "no alcanzable"; el frontend sigue sirviéndose (RF-10) |
  | 11 | Editar un archivo de `backend/app` y de `frontend/src/app` | ambos recargan solos (decisión §9.1 y §9.3) |
  | 12 | Cambiar `BACKEND_PORT` (y `BACKEND_PUBLIC_URL`/`CORS_ORIGINS`) en `.env` y `docker compose up -d` | el sistema usa el nuevo puerto sin editar archivos versionados (RF-02) |
  | 13 | Crear dato en cada BD (`docker compose exec postgres psql -U <user> -d <db> -c "create table t(x int); insert into t values(1);"`, y `docker compose exec mongo mongosh -u <user> -p <pass> --authenticationDatabase admin <db> --eval "db.t.insertOne({x:1})"`), `docker compose down`, `docker compose up -d`, comprobar que siguen; luego borrar la tabla/colección; `docker compose down -v` borra todo | datos persisten; `-v` los elimina (RF-12) |
  | 14 | `docker compose logs backend postgres mongo frontend` buscando (`Select-String`) los valores reales de `POSTGRES_PASSWORD` y `MONGO_PASSWORD`; igual en `curl /health` y `git grep` | 0 coincidencias (RNF-06) |
  | 15 | Sin ESP32 conectado, los pasos anteriores funcionan | backend arranca sin Serial (RF-14) |
  | 16 | `git clone` limpio + seguir solo el README | llega a ver la salud en el frontend (RF-13, escenario 5) |
  RNF-07 (Linux): se comprueba cuando exista el servidor definitivo; queda anotado como pendiente.
- **Hecho cuando:** la persona marca cada fila como correcta (o abre incidencia) y lo anota en `docs/contexto/estado.md`.

## Matriz RF / RNF → tareas
| Requisito | Tareas |
|---|---|
| RF-01 | T13, T14, T16 |
| RF-02 | T01, T04, T05, T09, T10, T12, T14, T16 |
| RF-03 | T01 |
| RF-04 | T04, T05, T14, T16 |
| RF-05 | T14, T16 |
| RF-06 | T02, T03, T06, T07, T08 |
| RF-07 | T02, T06, T07, T08, T16 |
| RF-08 | T06, T07, T08, T16 |
| RF-09 | T11, T12, T16 |
| RF-10 | T09, T10, T11, T16 |
| RF-11 | T14, T16 |
| RF-12 | T14, T15, T16 |
| RF-13 | T15, T16 |
| RF-14 | T08, T13, T14, T16 |
| RF-15 | T03, T08 (pytest en venv), T11 (`npm run build`), T15 |
| RNF-01 | T16 (#3) |
| RNF-02 | T06, T08, T16 (#4) |
| RNF-03 | T06, T07, T08, T16 (#7, #8) |
| RNF-04 | T12, T13, T14 (solo imágenes/librerías libres: Postgres, Mongo Community, psycopg LGPL, PyMongo Apache-2.0) |
| RNF-05 | T12, T13, T14 (verificación estática con grep `latest`) |
| RNF-06 | T04, T05, T06, T07, T16 (#14) |
| RNF-07 | T16 (Windows ahora; Linux pendiente) |
| RNF-08 | T14, T16 (#6) |
