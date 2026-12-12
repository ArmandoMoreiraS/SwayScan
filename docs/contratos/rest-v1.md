# REST v1 — versión 1.1 — 2026-12-12

Contrato de la API REST del backend (FastAPI). Lo cumplen el backend (`backend/app/api/`) y el frontend (`frontend/src/app/core/services/`).
Este documento solo cubre el recurso de salud y el control de pruebas; el resto de recursos se añadirán en sus specs.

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

## Control de pruebas y dispositivo (v1.1)

Todos estos endpoints son **públicos** mientras rija D-006 (sin inicio de sesión). Las fechas son ISO 8601 en UTC.
El campo `origen` de las respuestas indica si los datos vienen del ESP32 real (`real`) o del simulador (`simulado`); en los ejemplos vale `simulado`.

### Objeto `prueba`

```json
{"id":"<uuid>","condicion":1,"duracion_s":30.0,"estado":"activa","inicio":"2026-12-12T10:00:00.123456+00:00","fin":null,
 "origen":"simulado","calibracion":"SIMULADO","firmware":"simulador-0.1","contrato_dispositivo":"1.0",
 "contadores":{"recibidas":0,"validas":0,"descartadas":0,"invalidas":0,"fuera_de_orden":0,"duplicadas":0,"perdidas":0,"frecuencia_hz":null}}
```

- `estado`: `activa` | `completada` | `detenida` | `interrumpida` | `fallida`.
- `condicion`: `1` a `4` (ojos abiertos/cerrados × superficie rígida/blanda, según la Constitución).
- `descartadas` = `invalidas` + `fuera_de_orden` + `duplicadas`.
- `frecuencia_hz`: número con 2 decimales, o `null` si aún no hay datos suficientes.

### `POST /pruebas`

- **Cuerpo:** `{"condicion": 1..4, "duracion_s": > 0}`. Ambos campos son obligatorios; tipos estrictos (`condicion` entero, `duracion_s` número finito).
- **Éxito:** `201 Created` con `{"prueba": {…objeto prueba, estado "activa"…}}`.

```json
{"prueba":{"id":"3f2c9a1e-7b4d-4e8a-9c1f-2a6d5b8e0f11","condicion":1,"duracion_s":30.0,"estado":"activa",
 "inicio":"2026-12-12T10:00:00.123456+00:00","fin":null,"origen":"simulado","calibracion":"SIMULADO",
 "firmware":"simulador-0.1","contrato_dispositivo":"1.0",
 "contadores":{"recibidas":0,"validas":0,"descartadas":0,"invalidas":0,"fuera_de_orden":0,"duplicadas":0,"perdidas":0,"frecuencia_hz":null}}}
```

Errores: ver la tabla común y los ejemplos de error más abajo. Para este endpoint aplican `422` (validación), `409 dispositivo_no_conectado`, `409 prueba_activa`, `409 operacion_en_curso`, `503 postgres_no_disponible`, `502 dispositivo_rechazo` y `504 dispositivo_sin_respuesta`. Los dos últimos incluyen `prueba_id` del registro, que queda en estado `fallida`.

### `POST /pruebas/{id}/detener`

- **Parámetro:** `id` debe ser un UUID.
- **Éxito:** `200 OK` con `{"prueba": {…objeto prueba, estado "detenida" y `fin` informado…}, "advertencias": []}`.
- `advertencias` puede contener `dispositivo_sin_confirmar_detener` y/o `registro_no_cerrado`. Son avisos: la prueba se detiene igualmente.

```json
{"prueba":{"id":"3f2c9a1e-7b4d-4e8a-9c1f-2a6d5b8e0f11","condicion":1,"duracion_s":30.0,"estado":"detenida",
 "inicio":"2026-12-12T10:00:00.123456+00:00","fin":"2026-12-12T10:00:12.456789+00:00","origen":"simulado",
 "calibracion":"SIMULADO","firmware":"simulador-0.1","contrato_dispositivo":"1.0",
 "contadores":{"recibidas":120,"validas":118,"descartadas":2,"invalidas":2,"fuera_de_orden":0,"duplicadas":0,"perdidas":0,"frecuencia_hz":9.98}},
 "advertencias":[]}
```

Errores: `409 prueba_no_activa` (no hay prueba activa o el `id` no es la activa), `422` (el `id` no es UUID).

### `POST /dispositivo/tarar`

- **Cuerpo:** ninguno.
- **Éxito:** `200 OK` con `{"resultado":"terminado","ultima_tara":"<iso>"}`.

```json
{"resultado":"terminado","ultima_tara":"2026-12-12T10:01:00.000000+00:00"}
```

Errores: `409 dispositivo_no_conectado`, `409 prueba_activa`, `409 operacion_en_curso`, `502 dispositivo_rechazo`, `504 dispositivo_sin_respuesta`.

### `GET /estado`

- **Éxito:** `200 OK` (sin errores de dominio).
- `prueba_activa` es un objeto **prueba** con los contadores en vivo, o `null`.
- `ultima_tara` se conserva mientras el backend viva.

```json
{"dispositivo":{"conectado":true,"firmware":"simulador-0.1","origen":"simulado","calibracion":"SIMULADO","contrato":"1.0",
                "conectado_desde":"2026-12-12T09:59:00.000000+00:00","ultima_tara":null},
 "prueba_activa":null,
 "descartadas_sin_prueba":0}
```

Sin dispositivo conectado, `dispositivo` vale `{"conectado":false,"firmware":null,"origen":null,"calibracion":null,"contrato":null,"conectado_desde":null,"ultima_tara":null}`.

### Errores

Los errores de dominio (todos salvo `422`) usan este formato:

```json
{"error":{"codigo":"prueba_activa","mensaje":"Ya hay una prueba en curso.","prueba_id":"3f2c9a1e-7b4d-4e8a-9c1f-2a6d5b8e0f11"}}
```

`prueba_id` aparece solo cuando aplica. `mensaje` es texto en español para mostrar al usuario; el contrato fija `codigo` y el código HTTP, no el texto.
La validación de entrada (`422`) usa el formato estándar de FastAPI `{"detail":[…]}`.

| `codigo` | HTTP | Significado | Endpoints |
|---|---|---|---|
| `dispositivo_no_conectado` | 409 | El ESP32 no está conectado al backend. | `POST /pruebas`, `POST /dispositivo/tarar` |
| `prueba_activa` | 409 | Ya hay una prueba iniciada. Incluye `prueba_id`. | `POST /pruebas`, `POST /dispositivo/tarar` |
| `operacion_en_curso` | 409 | Otra operación de control (iniciar, detener o tarar) está en marcha. | `POST /pruebas`, `POST /dispositivo/tarar` |
| `postgres_no_disponible` | 503 | No se puede registrar la prueba en PostgreSQL. | `POST /pruebas` |
| `dispositivo_rechazo` | 502 | El ESP32 respondió con un error al comando. En `POST /pruebas` incluye `prueba_id` (registro `fallida`). | `POST /pruebas`, `POST /dispositivo/tarar` |
| `dispositivo_sin_respuesta` | 504 | El ESP32 no respondió a tiempo. En `POST /pruebas` incluye `prueba_id` (registro `fallida`). | `POST /pruebas`, `POST /dispositivo/tarar` |
| `prueba_no_activa` | 409 | No hay prueba activa, o el `id` no corresponde a la activa. | `POST /pruebas/{id}/detener` |
| (validación) | 422 | Cuerpo o parámetros no válidos (formato FastAPI `{"detail":[…]}`). | Todos los endpoints con entrada |

### Ejemplos de error

Ejemplo de `409 dispositivo_no_conectado` (`POST /pruebas` o `POST /dispositivo/tarar`):

```json
{"error":{"codigo":"dispositivo_no_conectado","mensaje":"El dispositivo no está conectado."}}
```

Ejemplo de `409 prueba_activa` (`POST /pruebas`):

```json
{"error":{"codigo":"prueba_activa","mensaje":"Ya hay una prueba en curso.","prueba_id":"3f2c9a1e-7b4d-4e8a-9c1f-2a6d5b8e0f11"}}
```

Ejemplo de `409 operacion_en_curso` (`POST /dispositivo/tarar`):

```json
{"error":{"codigo":"operacion_en_curso","mensaje":"Hay otra operación de control en curso."}}
```

Ejemplo de `503 postgres_no_disponible` (`POST /pruebas`):

```json
{"error":{"codigo":"postgres_no_disponible","mensaje":"No se pudo registrar la prueba en la base de datos."}}
```

Ejemplo de `502 dispositivo_rechazo` (`POST /pruebas`):

```json
{"error":{"codigo":"dispositivo_rechazo","mensaje":"El dispositivo rechazó el comando.","prueba_id":"3f2c9a1e-7b4d-4e8a-9c1f-2a6d5b8e0f11"}}
```

Ejemplo de `504 dispositivo_sin_respuesta` (`POST /dispositivo/tarar`):

```json
{"error":{"codigo":"dispositivo_sin_respuesta","mensaje":"El dispositivo no respondió a tiempo."}}
```

Ejemplo de `409 prueba_no_activa` (`POST /pruebas/{id}/detener`):

```json
{"error":{"codigo":"prueba_no_activa","mensaje":"No hay ninguna prueba activa con ese identificador."}}
```

Ejemplo de `422` por validación (`POST /pruebas` con `condicion` fuera de rango; formato estándar de FastAPI, los campos concretos los genera FastAPI):

```json
{"detail":[{"type":"less_than_equal","loc":["body","condicion"],"msg":"Input should be less than or equal to 4","input":5}]}
```

## Cambios

- **1.1 (2026-12-12):** aditivo. Añade `POST /pruebas`, `POST /pruebas/{id}/detener`, `POST /dispositivo/tarar` y `GET /estado`, con el objeto `prueba`, el formato de error `{"error":{...}}` y los 8 códigos de error descritos. `GET /health` no cambia. Ajusta la frase inicial del documento.
- **1.0 (2026-12-12):** primera versión del contrato. Define `GET /health` con los campos `estado`, `postgres` y `mongo`. Sustituye al `{"status": "ok"}` del esqueleto.
