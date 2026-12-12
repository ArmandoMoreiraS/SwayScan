# Estado del proyecto

> Hilo de trabajo. Lo actualizan las skills `/spec`, `/planificar` e `/implementar`.
> Al iniciar sesión, usar `/contexto`.

- **Última actualización:** 2026-12-12
- **Feature activa:** 001 infra-base
- **Fase:** implementación (T01–T15 hechas; T16 en curso)
- **Siguiente paso:** la persona completa T16 (ver abajo); luego marcar spec 001 `Implementada` y `/spec` de la 002.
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
| 001 | Infraestructura base (compose, Postgres, Mongo, salud) | En implementación |

## Verificación T16 (spec 001) — 2026-12-12, parcial (Claude)
- ✅ #1 `docker compose config`: sin errores.
- ✅ #2 (parcial) variable vacía → compose aborta nombrando `POSTGRES_PASSWORD`, sin imprimir valores.
- ✅ #3 (parcial) `docker compose up -d --build` exit 0; postgres y mongo *healthy*; backend y frontend arrancan (tiempo no medido).
- ✅ #5 postgres/mongo sin puertos publicados (`docker compose port` vacío).
- ✅ #6 (parcial) backend y frontend publicados solo en `127.0.0.1` (falta prueba desde otro equipo).
- ✅ #9 la persona confirma en `localhost:4200`: Backend alcanzable, PostgreSQL y MongoDB disponibles.
- ✅ T01: `.env.example` creado y versionable.
- ⏳ Pendiente de la persona: #4, #7, #8, #10, #11–#16.

## Bloqueos / notas
- `.gitignore` regla `.env.*` ignora `.env.example`: corregir en la 001 (RF-03).
