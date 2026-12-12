# Estado del proyecto

> Hilo de trabajo. Lo actualizan las skills `/spec`, `/planificar` e `/implementar`.
> Al iniciar sesión, usar `/contexto`.

- **Última actualización:** 2026-12-12
- **Feature activa:** 001 infra-base
- **Fase:** plan aprobado (D-007)
- **Siguiente paso:** `/implementar 001` (T01–T15; T16 la verifica la persona con Docker).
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
| 001 | Infraestructura base (compose, Postgres, Mongo, salud) | Plan aprobado (2026-12-12) |

## Bloqueos / notas
- `.gitignore` regla `.env.*` ignora `.env.example`: corregir en la 001 (RF-03).
