# Estado del proyecto

> Hilo de trabajo. Lo actualizan las skills `/spec`, `/planificar` e `/implementar`.
> Al iniciar sesión, usar `/contexto`.

- **Última actualización:** 2026-12-11
- **Feature activa:** ninguna
- **Fase:** constitución v1.0 cerrada
- **Siguiente paso:** primera `/spec` (propuesta: infraestructura base — compose, Postgres, Mongo, proxy y login).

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
| — | — | — |

## Bloqueos / notas
- —
