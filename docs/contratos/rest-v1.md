# REST v1 — versión 1.3 — 2026-12-13

Contrato de la API REST del backend (FastAPI). Lo cumplen el backend (`backend/app/api/`) y el frontend (`frontend/src/app/core/services/`).
Este documento cubre el recurso de salud, el control de pruebas (spec 002) y la calibración y la validación rápida (spec 003); el resto de recursos se añadirán en sus specs.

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
 "origen":"simulado","calibracion":"SIMULADO","firmware":"simulador-0.2","contrato_dispositivo":"1.0",
 "contadores":{"recibidas":0,"validas":0,"descartadas":0,"invalidas":0,"fuera_de_orden":0,"duplicadas":0,"perdidas":0,"frecuencia_hz":null}}
```

- `estado`: `activa` | `completada` | `detenida` | `interrumpida` | `fallida`.
- `condicion`: `1` a `4` (ojos abiertos/cerrados × superficie rígida/blanda, según la Constitución).
- `descartadas` = `invalidas` + `fuera_de_orden` + `duplicadas`.
- `frecuencia_hz`: número con 2 decimales, o `null` si aún no hay datos suficientes.
- `calibracion`: la asigna el backend: `SIMULADO` si `origen` es `simulado`, `sin_calibracion` si es `real` (la 003 la sustituirá por la calibración vigente).

### `POST /pruebas`

- **Cuerpo:** `{"condicion": 1..4, "duracion_s": > 0}`. Ambos campos son obligatorios; tipos estrictos (`condicion` entero, `duracion_s` número finito).
- **Éxito:** `201 Created` con `{"prueba": {…objeto prueba, estado "activa"…}}`.

```json
{"prueba":{"id":"3f2c9a1e-7b4d-4e8a-9c1f-2a6d5b8e0f11","condicion":1,"duracion_s":30.0,"estado":"activa",
 "inicio":"2026-12-12T10:00:00.123456+00:00","fin":null,"origen":"simulado","calibracion":"SIMULADO",
 "firmware":"simulador-0.2","contrato_dispositivo":"1.0",
 "contadores":{"recibidas":0,"validas":0,"descartadas":0,"invalidas":0,"fuera_de_orden":0,"duplicadas":0,"perdidas":0,"frecuencia_hz":null}}}
```

Errores: ver la tabla común y los ejemplos de error más abajo. Para este endpoint aplican `422` (validación), `409 dispositivo_no_conectado`, `409 prueba_activa`, `409 operacion_en_curso`, `503 postgres_no_disponible`, `502 dispositivo_rechazo` y `504 dispositivo_sin_respuesta`. Los dos últimos incluyen `prueba_id` del registro, que queda en estado `fallida`. Un `504` llega tras el reenvío del comando (≤ 4 s); después el backend envía `detener` con ese `prueba_id` sin esperar respuesta (enmienda 002, D-014).

### `POST /pruebas/{id}/detener`

- **Parámetro:** `id` debe ser un UUID.
- **Éxito:** `200 OK` con `{"prueba": {…objeto prueba, estado "detenida" y `fin` informado…}, "advertencias": []}`.
- `advertencias` puede contener `dispositivo_sin_confirmar_detener` y/o `registro_no_cerrado`. Son avisos: la prueba se detiene igualmente.

```json
{"prueba":{"id":"3f2c9a1e-7b4d-4e8a-9c1f-2a6d5b8e0f11","condicion":1,"duracion_s":30.0,"estado":"detenida",
 "inicio":"2026-12-12T10:00:00.123456+00:00","fin":"2026-12-12T10:00:12.456789+00:00","origen":"simulado",
 "calibracion":"SIMULADO","firmware":"simulador-0.2","contrato_dispositivo":"1.0",
 "contadores":{"recibidas":120,"validas":118,"descartadas":2,"invalidas":2,"fuera_de_orden":0,"duplicadas":0,"perdidas":0,"frecuencia_hz":9.98}},
 "advertencias":[]}
```

Errores: `409 prueba_no_activa` (no hay prueba activa o el `id` no es la activa), `422` (el `id` no es UUID).

### `POST /dispositivo/tarar`

- **Cuerpo:** ninguno.
- **Éxito:** `200 OK` con `{"resultado":"terminado","ultima_tara":"<iso>","vacio_crudo":{"C1":…,"C2":…,"C3":…,"C4":…},"lecturas":n}`.
  `vacio_crudo` es la media de las lecturas crudas del HX711 en cuentas (sin tara ni factor) y `lecturas` el número de lecturas promediadas (lo fija el backend, 30). Ejemplo **SIMULADO**:

```json
{"resultado":"terminado","ultima_tara":"2026-12-12T10:01:00.000000+00:00",
 "vacio_crudo":{"C1":120000.4,"C2":-84999.6,"C3":40000.2,"C4":-15000.1},"lecturas":30}
```

Errores: `409 dispositivo_no_conectado`, `409 prueba_activa`, `409 operacion_en_curso`, `502 dispositivo_rechazo` (también si el dispositivo responde `terminado` sin un vacío válido), `504 dispositivo_sin_respuesta`.

### `GET /estado`

- **Éxito:** `200 OK` (sin errores de dominio).
- `prueba_activa` es un objeto **prueba** con los contadores en vivo, o `null`.
- `dispositivo` no lleva `calibracion` (el dispositivo no conoce la calibración; la calibración se asigna en el objeto `prueba`).
- `dispositivo.ultima_tara` y `dispositivo.ultimo_vacio` son `null` hasta la primera tara. Se conservan mientras el backend viva (también tras desconectarse el dispositivo) y solo cambian con una tara `terminado` válida; una tara rechazada no los modifica.
- `ultimo_vacio` es `{"vacio_crudo":{"C1":…,"C2":…,"C3":…,"C4":…},"lecturas":n}` o `null`.
- `dispositivo.reenvios` es un entero ≥ 0 (desde que arranca el backend) con el número de comandos que el backend reenvió por falta de confirmación (`iniciar`, `detener` o `tarar`, RF-06a de la enmienda 002). Es informativo y va también sin dispositivo conectado.

```json
{"dispositivo":{"conectado":true,"firmware":"simulador-0.2","origen":"simulado","contrato":"1.0",
                "conectado_desde":"2026-12-12T09:59:00.000000+00:00","ultima_tara":"2026-12-12T10:01:00.000000+00:00",
                "ultimo_vacio":{"vacio_crudo":{"C1":120000.4,"C2":-84999.6,"C3":40000.2,"C4":-15000.1},"lecturas":30},
                "reenvios":0},
 "prueba_activa":null,
 "descartadas_sin_prueba":0}
```

Sin dispositivo conectado, `dispositivo` vale `{"conectado":false,"firmware":null,"origen":null,"contrato":null,"conectado_desde":null,"ultima_tara":null,"ultimo_vacio":null,"reenvios":0}` (o el último `ultimo_vacio` conservado, si lo hubo, y el contador de `reenvios`).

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
| `dispositivo_rechazo` | 502 | El ESP32 respondió con un error al comando, o respondió `terminado` a `tarar` sin un vacío válido. En `POST /pruebas` incluye `prueba_id` (registro `fallida`). | `POST /pruebas`, `POST /dispositivo/tarar` |
| `dispositivo_sin_respuesta` | 504 | El ESP32 no respondió a tiempo, ni al reenvío del comando: ≤ 4 s en `iniciar`, ≤ 10 s en `tarar`. En `POST /pruebas` incluye `prueba_id` (registro `fallida`). | `POST /pruebas`, `POST /dispositivo/tarar` |
| `prueba_no_activa` | 409 | No hay prueba activa, o el `id` no corresponde a la activa. | `POST /pruebas/{id}/detener` |
| `sin_calibracion_vigente` | 409 | No hay calibración vigente para el origen del dispositivo. | `POST /pruebas`, `POST /validaciones-rapidas` |
| `calibracion_en_duda` | 409 | La calibración vigente está en duda tras una validación rápida fallida. | `POST /pruebas` |
| `validacion_rapida_requerida` | 409 | Falta una validación rápida válida (menos de 12 h). | `POST /pruebas` |
| `cero_desactualizado` | 409 | El cero de origen `real` tiene más de 300 s de antigüedad. Solo aplica al origen `real`. | `POST /pruebas` |
| `procedimiento_en_curso` | 409 | Ya hay un procedimiento de calibración o validación en curso. | `POST /calibraciones`, `POST /validaciones-rapidas`, `POST /pruebas`, `POST /dispositivo/tarar`, `POST /pruebas/{id}/vacio` |
| `procedimiento_no_activo` | 409 | El procedimiento está incompleto o terminado y no se reanuda. | `POST .../capturas`, `POST .../abandonar` |
| `paso_inesperado` | 409 | El paso enviado no es el siguiente. Incluye `esperado`. | `POST .../capturas` |
| `calibracion_no_vigente` | 409 | La calibración no está vigente. | `POST /calibraciones/{id}/retirar` |
| `calibracion_no_aceptada` | 409 | Solo servicio interno (RF-22): una calibración no aceptada no puede marcarse como vigente. No se expone por la API. | — |
| `prueba_sin_cero` | 409 | La prueba no tiene cero asociado. | `POST /pruebas/{id}/vacio` |
| `vacio_ya_registrado` | 409 | La prueba ya tiene su vacío posterior registrado. | `POST /pruebas/{id}/vacio` |
| `procedimiento_no_encontrado` | 404 | No existe el procedimiento indicado. | `POST .../capturas` |
| `calibracion_no_encontrada` | 404 | No existe la calibración indicada. | `GET /calibraciones/{id}`, `POST /calibraciones/{id}/abandonar`, `POST /calibraciones/{id}/retirar` |
| `validacion_no_encontrada` | 404 | No existe la validación indicada. | `GET /validaciones-rapidas/{id}`, `POST /validaciones-rapidas/{id}/abandonar` |
| `prueba_no_encontrada` | 404 | No existe la prueba indicada. | `POST /pruebas/{id}/vacio` |
| `peso_referencia_requerido` | 422 | En el paso `P:carga` falta `peso_referencia_kg`. | `POST /calibraciones/{id}/capturas` |
| `calibracion_no_guardada` | 503 | La calibración terminó pero PostgreSQL falló; se reintenta y aparece en `GET /estado`, `pendientes_de_guardar`. | `POST /calibraciones/{id}/capturas` |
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

## Calibración y validación rápida (v1.2)

Aditivo sobre v1.1. Estos endpoints son **públicos** mientras rija D-006 (sin inicio de sesión). Las fechas son ISO 8601 en UTC.
Todos los ejemplos de este apartado usan valores **SIMULADOS** (inventados para ilustrar la forma, no son mediciones).

### Cambios en recursos existentes

- **`POST /dispositivo/tarar`:** además de `resultado`, `ultima_tara`, `vacio_crudo` y `lecturas`, devuelve `cero_id` (UUID del cero registrado en PostgreSQL). Si PostgreSQL no puede guardar el cero: `503 postgres_no_disponible` (la tara no se da por válida). Error nuevo: `409 procedimiento_en_curso`.
- **`GET /estado`:** añade dos claves de primer nivel (las existentes no cambian): `calibracion` y `cero`.

```json
"calibracion": {"disponible": true,
  "vigente": {"real": null,
              "simulado": {"id":"<uuid>","version":3,"origen":"simulado","creada_en":"<iso>","en_duda":false,
                           "validacion_rapida":{"id":"<uuid>","resultado":"pasa","fecha":"<iso>","valida_hasta":"<iso>","vigente":true}}},
  "en_curso": null,
  "pendientes_de_guardar": []},
"cero": {"real": null, "simulado": {"id":"<uuid>","creado_en":"<iso>","antiguedad_s":42.1,"fuente":"tara"}}
```

  - `en_curso` vale `{"tipo":"calibracion"|"validacion_rapida","id":"<uuid>","siguiente_paso":"A3:carga"}` o `null`.
  - `validacion_rapida` es `null` si no hay ninguna para esa calibración; `vigente` es `true` si pasó hace menos de 12 h.
  - `pendientes_de_guardar` lista los ids de calibraciones terminadas que PostgreSQL no pudo guardar (se reintenta).
  - Si PostgreSQL no responde en 1 s: `"calibracion": {"disponible": false}` y `"cero": null`.
- **Objeto `prueba` (aditivo):** `calibracion` pasa a ser una etiqueta: `"SIMULADO"`, `"sin_calibracion"` o `"cal-<versión>"`. Se añaden `calibracion_id` (UUID o `null`), `cero_id` (UUID o `null`) y `cero_usado` (`"anterior"` | `"promedio"` | `null`).
- **`POST /pruebas`:** nuevos `409`, en este orden de comprobación: `sin_calibracion_vigente`, `calibracion_en_duda`, `validacion_rapida_requerida`, `cero_desactualizado` (solo para el origen `real`) y `procedimiento_en_curso`.

### Medición del vacío posterior

**`POST /pruebas/{id}/vacio`** (RF-04, sin cuerpo): mide el vacío con el comando `tarar` del dispositivo (30 lecturas), lo registra como cero con `fuente = "posterior_prueba"` y lo asocia a la prueba (`cero_usado = "promedio"`).

- **Éxito:** `200 OK` con `{"prueba": {…}, "cero_id": "<uuid>", "vacio_crudo": {…}, "lecturas": 30}`.

```json
{"prueba":{"id":"3f2c9a1e-7b4d-4e8a-9c1f-2a6d5b8e0f11","condicion":1,"duracion_s":30.0,"estado":"detenida",
 "calibracion":"cal-3","calibracion_id":"7d1e0b2a-4c3f-4a5b-8e6d-9f0a1b2c3d4e","cero_id":"a1b2c3d4-0000-4000-8000-000000000001","cero_usado":"promedio"},
 "cero_id":"b2c3d4e5-0000-4000-8000-000000000002",
 "vacio_crudo":{"C1":120010.2,"C2":-84990.8,"C3":40005.6,"C4":-15002.3},"lecturas":30}
```

- **Errores:** `404 prueba_no_encontrada`; `409 prueba_activa` (la prueba sigue activa o hay otra); `409 prueba_sin_cero` (la prueba no tiene cero asociado); `409 vacio_ya_registrado`; y los de `POST /dispositivo/tarar` (`dispositivo_no_conectado`, `procedimiento_en_curso`, `operacion_en_curso`, `502 dispositivo_rechazo`, `504 dispositivo_sin_respuesta`, `503 postgres_no_disponible`).

### Calibración

| Recurso | Cuerpo / éxito | Errores |
|---|---|---|
| `GET /calibraciones/procedimiento` | `200` `{"coordenadas":{…texto y apoyos…},"captura_s":4.0,"posiciones":{"ajuste":[{"id":"A1","x_mm":-200,"y_mm":200,"pesa":"20lb"},…],"validacion":[…],"rapida":["A5","A3","A7"]},"pesas":["20lb","10lb"],"umbrales":{…},"modelo":"polinomio_posicion_v1"}` | — |
| `POST /calibraciones` | Cuerpo `{"sensibilidad_aprox":{"C1":21000,"C2":-19500,"C3":22500,"C4":-20500},"pesas":{"20lb":9.072,"10lb":4.536}}` (4 números finitos distintos de 0; masas finitas y > 0). `201 {"procedimiento": {…}}` | `422`; `409 dispositivo_no_conectado`; `409 prueba_activa`; `409 procedimiento_en_curso`; `409 operacion_en_curso`; `503 postgres_no_disponible` |
| `POST /calibraciones/{id}/capturas` | Cuerpo `{"paso":"A1:carga","peso_referencia_kg":70.0,"incertidumbre_kg":0.1}` (los dos últimos solo en el paso `P:carga`; la incertidumbre por defecto es 0.1). `200 {"captura":{…},"procedimiento":{…},"resultado":null\|{…calibración…}}`. Dura unos 4 s; en la última captura el servidor ajusta y `resultado` trae la calibración terminada | `404 procedimiento_no_encontrado`; `409 procedimiento_no_activo` (incompleta o terminada; **no se reanuda**); `409 paso_inesperado` (incluye `esperado`); `422 peso_referencia_requerido`; `409 dispositivo_no_conectado`; `502`/`504` (el paso queda pendiente); `503 calibracion_no_guardada` (terminó pero PostgreSQL falló; se reintenta y `GET /estado` la lista en `pendientes_de_guardar`) |
| `POST /calibraciones/{id}/abandonar` | Cuerpo `{"motivo":"texto"}` (opcional). `200 {"calibracion": {…estado "incompleta"…}}` | `404 calibracion_no_encontrada`; `409 procedimiento_no_activo` |
| `GET /calibraciones` | `200 {"calibraciones":[{"id","version","creada_en","origen","estado","vigente","en_duda","reemplazada","metricas_resumen"}…]}` (más reciente primero) | `503` |
| `GET /calibraciones/{id}?incluir_crudos=false` | `200 {"calibracion":{…ficha completa…}}`. Con `incluir_crudos=true` añade las lecturas individuales de cada captura | `404 calibracion_no_encontrada` |
| `POST /calibraciones/{id}/retirar` | Cuerpo `{"motivo":"texto no vacío"}`. `200 {"calibracion":{…vigente false, retirada_en, motivo_retirada…}}` | `404 calibracion_no_encontrada`; `409 calibracion_no_vigente`; `422` |

Ejemplo de `201 POST /calibraciones` (**SIMULADO**):

```json
{"procedimiento":{"id":"8e9f0a1b-2c3d-4e5f-8a6b-7c8d9e0f1a2b","tipo":"calibracion","estado":"en_curso","completados":0,"total":45,
 "siguiente_paso":{"id":"A1:vacio_ant","tipo":"vacio_ant","posicion":null,"pesa":null,"indicacion":"Deja la plataforma libre de carga."}}}
```

**Objeto *procedimiento*:** `{"id","tipo":"calibracion"|"validacion_rapida","estado":"en_curso"|"incompleta"|"terminado","completados":3,"total":45,"siguiente_paso":{"id":"A2:vacio_ant","tipo":"vacio_ant","posicion":{"id":"A2","x_mm":0,"y_mm":200}|null,"pesa":"20lb"|null,"indicacion":"texto en español"}|null}`.

**Objeto *captura*:** `{"paso":"A1:carga","valida":true,"motivos":[],"lecturas":40,"media":{"C1":…},"desviacion":{"C1":…},"dispersion_kg":0.003,"deriva_kg":null}`. Con `valida:false` y `motivos` distinto de `[]` la captura se rechaza: la respuesta sigue siendo `200` (no es un error) y el paso se repite. Límite de `dispersion_kg`: 0.05 kg con pesa; en `P:carga`, 0.5 % del `peso_referencia_kg` (D-010).

### Validación rápida

| Recurso | Cuerpo / éxito | Errores |
|---|---|---|
| `POST /validaciones-rapidas` | Sin cuerpo. Usa la calibración vigente del origen del dispositivo y su masa verificada de `20lb`. `201 {"procedimiento":{…tipo "validacion_rapida", total 9…}}` | `409 sin_calibracion_vigente`; los de `POST /calibraciones` |
| `POST /validaciones-rapidas/{id}/capturas` | Cuerpo `{"paso":"A5:vacio_ant"}`. `200 {"captura":{…},"procedimiento":{…},"resultado":null\|{…validación…}}` | Los de calibración |
| `POST /validaciones-rapidas/{id}/abandonar` | `200 {"validacion":{…estado "incompleta"…}}` | `404 validacion_no_encontrada`; `409 procedimiento_no_activo` |
| `GET /validaciones-rapidas` | `200 {"validaciones":[…]}` | `503` |
| `GET /validaciones-rapidas/{id}` | `200 {"validacion":{…}}` | `404 validacion_no_encontrada` |

**Objeto *validación*:** `id`, `creada_en`, `terminada_en`, `calibracion_id`, `origen`, `estado` (`en_curso`|`incompleta`|`terminada`), `resultado` (`pasa`|`falla`|`null`), `posiciones` (ids y coordenadas usadas), `capturas`, `errores` (por posición: `error_kg`, `error_pct`, `error_cop_mm`), `umbrales` (`peso_pct`, `cop_mm`), `valida_hasta` (si pasa: `terminada_en` + 12 h).
Efecto sobre la calibración: `falla` → `en_duda = true`; `pasa` → `en_duda = false`.

### Sistema de coordenadas del COP

- Los 4 apoyos forman un **cuadrado de 500 mm de lado** (separación C1–C2 y C1–C4 = 500 mm).
- **Origen** en el centro de los 4 apoyos. Montaje vista superior: `C3 C2 / C4 C1`.
- **+x** hacia C1/C2 (derecha) y **+y** hacia C2/C3 (arriba), en mm.
- Apoyos: C1 (+250, −250), C2 (+250, +250), C3 (−250, +250), C4 (−250, −250).
- La persona mira hacia el lado C2–C3 (+y): **AP = eje y** (+ anterior) y **ML = eje x** (+ derecha de la persona).
- Malla de ajuste (3×3, marcada físicamente, tolerancia de colocación ±5 mm): `A1 (−200, 200)`, `A2 (0, 200)`, `A3 (200, 200)`, `A4 (200, 0)`, `A5 (0, 0)`, `A6 (−200, 0)`, `A7 (−200, −200)`, `A8 (0, −200)`, `A9 (200, −200)`, con pesa `20lb`.
- Validación: `V1 (−100, 100)`, `V2 (100, 100)`, `V3 (100, −100)`, `V4 (−100, −100)` con `20lb`; `V5 (0, 0)` con `10lb`.
- Validación rápida: `A5`, `A3` y `A7` con `20lb`.
- Pesas nominales (referencia; la masa **verificada** la entrega la persona al crear la calibración): `20lb` = 9.072 kg, `10lb` = 4.536 kg.

### Ficha de la calibración

Objeto devuelto en `GET /calibraciones/{id}` (y en los `resultado` de las capturas terminadas). Campos:
`id`, `version`, `creada_en`, `terminada_en`, `origen` (`real` | `simulado`; las simuladas son **SIMULADA** de forma permanente, RF-16), `firmware`, `estado` (`en_curso` | `incompleta` | `aceptada` | `rechazada`), `motivo`, `vigente`, `en_duda`, `reemplazada`, `retirada_en`, `motivo_retirada`, `coordenadas` (texto de RF-06 y apoyos), `posiciones` (ajuste y validación con su pesa), `pesas` (`{"20lb":{"masa_verificada_kg":…}}`), `tolerancia_colocacion_mm`, `sensibilidad_aprox`, `modelo` (`tipo`, `parametros`, `software_ajuste`), `umbrales`, `metricas`, `criterios_fallidos`, `persona` (`peso_referencia_kg`, `incertidumbre_kg`; sin identidad), `rechazos`, `repetibilidad_referencia_pct`, `capturas` (por captura: `paso`, `posicion`, `pesa`, `masa_verificada_kg`, `media`, `desviacion`, `lecturas`; con `incluir_crudos=true`, además `muestras` por celda), `duracion_ajuste_s`.

- **Modelo `polinomio_posicion_v1`:** `parametros` contiene `sensibilidad` (por celda, en cuentas por kg), `coef_peso` (6 términos), `coef_x` y `coef_y` (3 términos cada uno). Con `u = clamp(x̂/250, −1.2, 1.2)` y `v = clamp(ŷ/250, −1.2, 1.2)`:
  `peso_kg = Q·(cw0 + cw1·u + cw2·v + cw3·u² + cw4·v² + cw5·u·v)`, `cop_x = cx0 + cx1·u + cx2·v` y `cop_y = cy0 + cy1·u + cy2·v` (mm).
  `Q` es la suma de kg equivalentes por celda; si `peso_kg` < 2 kg el COP no está definido (`null`).
- **`repetibilidad_referencia_pct`** (`0.5`): referencia documental de la repetibilidad observada con cero antes y después (RNF-06). Los umbrales de RF-20 deben ser mayores que esta cifra; **no es un criterio de aceptación**.

## Cambios

- **1.3 (2026-12-13): aditivo.** `dispositivo.reenvios` en `GET /estado` y tiempos del `504 dispositivo_sin_respuesta` con el reenvío de la enmienda 002 (D-014): fallo en ≤ 4 s (`iniciar`) y ≤ 10 s (`tarar`). El contrato ESP32↔backend sigue en 1.0 (nota en su sección "Cambios").
- **1.2 (2026-12-13): aditivo.** Recursos nuevos de calibración, validación rápida y vacío posterior; claves nuevas `calibracion` y `cero` en `GET /estado`; campos nuevos del objeto `prueba`; `cero_id` en `POST /dispositivo/tarar`; nuevos `409`. El contrato ESP32↔backend no cambia.
- **1.1 (2026-12-12):** aditivo. Añade `POST /pruebas`, `POST /pruebas/{id}/detener`, `POST /dispositivo/tarar` y `GET /estado`, con el objeto `prueba`, el formato de error `{"error":{...}}` y los 8 códigos de error descritos. `GET /health` no cambia. Ajusta la frase inicial del documento.
- **1.1 (2026-12-12, ajustada antes de su integración por la enmienda de la spec 003, D-009):** `POST /dispositivo/tarar` devuelve `vacio_crudo` y `lecturas`; `GET /estado` elimina `dispositivo.calibracion` y añade `dispositivo.ultimo_vacio`.
- **1.0 (2026-12-12):** primera versión del contrato. Define `GET /health` con los campos `estado`, `postgres` y `mongo`. Sustituye al `{"status": "ok"}` del esqueleto.
