# Estado del proyecto

> Hilo de trabajo. Lo actualizan las skills `/spec`, `/planificar` e `/implementar`.
> Al iniciar sesión, usar `/contexto`.

- **Última actualización:** 2026-12-12
- **Feature activa:** 002 adquisicion-control
- **Fase:** implementación 002 (T01–T30 hechas; T31 pendiente)
- **Siguiente paso:** liberar disco C (≥ 3–5 GB), autorizar `python scripts/verificar_entorno.py` y ejecutar T31.
- **Entorno:** levantado con `docker compose up -d --build` (2026-12-12). Disco C muy justo (~6 GB libres antes del build).
- **Hoja de ruta:** 001 infra-base → 002 adquisicion-control (+ simulador) → 003 calculo-cop → 004 plotter-cop → 005 persistencia-series → 006 firmware-wifi-ws. Después: login/roles, proxy TLS (ver D-006).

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
| 002 | Adquisición y control (contrato ESP32↔backend, REST, simulador, verificación e2e) | En implementación (T31 pendiente) |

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
- Disco C con ~0.5 GB libres (2026-12-12): riesgo para Docker/PostgreSQL; bloquea T31.
- Firmware actual envía a 5 Hz (`INTERVALO_MS = 200`), no 10 Hz: resolver en la 006.
- Backend publicado solo en 127.0.0.1: un ESP32 real por WiFi no podrá conectarse (resolver en 006 o spec del proxy).
- `.gitignore` regla `.env.*` ignora `.env.example`: corregir en la 001 (RF-03).
