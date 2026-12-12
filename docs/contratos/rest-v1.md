# REST v1 — versión 1.0 — 2026-12-12

Contrato de la API REST del backend (FastAPI). Lo cumplen el backend (`backend/app/api/`) y el frontend (`frontend/src/app/core/services/`).
Este documento solo cubre el recurso de salud; el resto de recursos se añadirán en sus specs.

## `GET /health`

Comprueba el estado del backend y de sus dos bases de datos.

- **Acceso:** público, sin inicio de sesión (decisión D-006 de la spec 001; se revisará al crear la spec de login).
- **Respuesta:** siempre **HTTP 200**, también cuando una base de datos no está disponible. El estado se expresa en el cuerpo.
- **Cuerpo:** JSON con exactamente estas tres claves y nada más (no incluye hosts, puertos, versiones ni mensajes de error):

| Campo | Valores posibles | Significado |
|---|---|---|
| `estado` | `ok` \| `degradado` | `ok` si PostgreSQL y MongoDB están `disponible`; `degradado` en cualquier otro caso (incluido que ambas estén caídas). |
| `postgres` | `disponible` \| `no_disponible` | Resultado de la comprobación de PostgreSQL (`SELECT 1` con timeout de 2 s). |
| `mongo` | `disponible` \| `no_disponible` | Resultado de la comprobación de MongoDB (`ping` con timeout de 2 s). |

- Las comprobaciones se ejecutan en paralelo y el endpoint responde en un máximo de 3 s. Si una comprobación falla, excede el tiempo o lanza una excepción, su campo vale `no_disponible`.
- Si el backend no responde (no hay conexión o error de red), el cliente debe interpretarlo como "backend no alcanzable". Esa situación no tiene cuerpo JSON.

### Ejemplo 1: ambas bases de datos disponibles

Respuesta `200 OK`:

```json
{
  "estado": "ok",
  "postgres": "disponible",
  "mongo": "disponible"
}
```

### Ejemplo 2: MongoDB caída (estado degradado)

Respuesta `200 OK`:

```json
{
  "estado": "degradado",
  "postgres": "disponible",
  "mongo": "no_disponible"
}
```

### Sustitución del esqueleto previo

La versión de desarrollo anterior devolvía `{"status": "ok"}`. Esa forma queda **reemplazada** por el cuerpo descrito arriba. No había consumidores de la versión anterior.

## Cambios

- **1.0 (2026-12-12):** primera versión del contrato. Define `GET /health` con los campos `estado`, `postgres` y `mongo`. Sustituye al `{"status": "ok"}` del esqueleto.
