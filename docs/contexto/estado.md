# Estado del proyecto

> Hilo de trabajo. Lo actualizan las skills `/spec`, `/planificar` e `/implementar`.
> Al iniciar sesión, usar `/contexto`.

- **Última actualización:** 2026-12-13
- **Feature activa:** ninguna (003 implementada; pendiente la primera calibración real)
- **Fase:** 003 implementada (T01–T35); 406 tests pytest; E2E 67/68 (F20 falló una vez por carrera de tiempos; `--solo flujo` 42/42) (2026-12-13)
- **Siguiente paso:** la persona hace la primera calibración real con `scripts/calibrar_plataforma.py` (requiere firmware con crudos, spec 006) o `/spec calculo-cop`. Verificación E2E: `python scripts/verificar_entorno.py` (~13 min).
- **Entorno:** levantado con `docker compose up -d --build` (2026-12-12). Disco C muy justo (~6 GB libres antes del build).
- **Hoja de ruta:** 001 infra-base → 002 adquisicion-control (+ simulador, + enmienda D-009 de lecturas crudas) → 003 calibracion-malla → calculo-cop → plotter-cop → persistencia-series (MongoDB) → firmware-wifi-ws → **login-roles** → **proxy-https** (HTTPS/WSS + modo producción del frontend) → **despliegue-servidor** (servidor propio con `docker compose`, IP pública o dominio y certificado para HTTPS/WSS). Los números se asignan al abrir cada `/spec` (ya existe `specs/003-calibracion-malla/`, creada por la persona).
- **Despliegue (acordado 2026-12-12):** servidor propio con el mismo `docker compose` (como prevé la constitución II/VIII); se descartó AWS. Desarrollo y pruebas siguen en local.

## Hecho
- Gobernanza de IA (`CLAUDE.md`, `GOBERNANZA_IA.md`, `.claude/settings.json`).
- Repositorio git con `main` / `develop`; estructura `firmware/`, `backend/`, `frontend/`.
- Flujo SDD: agentes `spec-writer` (Opus), `planner` (Sonnet), `implementer` (Haiku);
  skills `/spec`, `/planificar`, `/implementar`, `/contexto`.
- Andamiaje: Angular 21 LTS (`frontend/`, proyecto `swayscan-web`) y FastAPI (`backend/app/`, venv + pip,
  Python 3.11). Solo esqueletos con `# TODO(spec)`; sin BD, Docker ni auth todavía.

## Bloqueos / notas técnicas
- Angular 22 requiere Node ≥ 24.15 (instalado 24.14.0): actualizar Node y `ng update` si se quiere.
- `uv` no está instalado; el backend usa `python -m venv backend/.venv` + `pyproject.toml`.

## Specs
| NNN | Título | Estado |
|---|---|---|
| 001 | Infraestructura base (compose, Postgres, Mongo, salud) | Implementada (2026-12-12) |
| 003 | Calibración por software con malla de 9 posiciones | Implementada (2026-12-13) |
| 002 | Adquisición y control (contrato ESP32↔backend, REST, simulador, verificación e2e) | Implementada (2026-12-12), con enmienda D-009 (lecturas crudas) |

## Verificación T16 (spec 001) — 2026-12-12, parcial (Claude)
- ✅ #1 `docker compose config`: sin errores.
- ✅ #2 (parcial) variable vacía → compose aborta nombrando `POSTGRES_PASSWORD`, sin imprimir valores.
- ✅ #3 (parcial) `docker compose up -d --build` exit 0; postgres y mongo *healthy*; backend y frontend arrancan (tiempo no medido).
- ✅ #5 postgres/mongo sin puertos publicados (`docker compose port` vacío).
- ✅ #6 (parcial) backend y frontend publicados solo en `127.0.0.1` (falta prueba desde otro equipo).
- ✅ #9 la persona confirma en `localhost:4200`: Backend alcanzable, PostgreSQL y MongoDB disponibles.
- ✅ #7 (MongoDB) la persona confirma: con mongo parado `/health` da `degradado` / `mongo: no_disponible`; al arrancarlo vuelve a `ok` sin reiniciar el backend.
- ✅ T01: `.env.example` creado y versionable.
- ✅ #7 (PostgreSQL), #8, #10, #11, #13: la persona confirma que todo funciona.
- ⏳ No verificadas (opcionales): #4, #12, #14, #15, #16 y RNF-07 en Linux.

## Bloqueos / notas
- F20 (spec 002) es intermitente: a veces cuenta 1 válida menos que el simulador (muestra en tránsito al terminar la prueba). Revisar si se repite.
- El test de rendimiento de la conversión (RNF-01, < 10 ms) puede fallar en Windows con el equipo cargado.
- Disco C: ~5 GB libres tras limpieza de la persona (2026-12-12); vigilar antes de la spec de persistencia en MongoDB.
- Firmware actual envía a 5 Hz (`INTERVALO_MS = 200`), no 10 Hz: resolver en la 006.
- Backend publicado solo en 127.0.0.1: un ESP32 real por WiFi no podrá conectarse (resolver en 006 o spec del proxy).
- `.gitignore` regla `.env.*` ignora `.env.example`: corregir en la 001 (RF-03).
