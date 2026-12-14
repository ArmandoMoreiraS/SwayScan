# WebSocket backend → frontend — `ws-stream` versión 1.0 — 2026-12-13

Contrato del canal por el que el backend (`backend/app/ws/stream.py`, `backend/app/ws/difusor.py`, `backend/app/domain/mensajes_stream.py`)
envía el estado, las pruebas y el COP en tiempo real al frontend (`frontend/`). Es un canal **solo de salida**.

Aviso: SwayScan es una herramienta de investigación y apoyo; sus resultados no constituyen un diagnóstico médico.
El stream no lleva datos personales del paciente ni secretos. Los ejemplos marcados **SIMULADO** son mensajes de prueba inventados.

## 1. Transporte

- **Endpoint:** `ws://<backend>/ws/stream` (en producción, `wss://` a través del proxy HTTPS).
- **Formato:** cada mensaje es un objeto JSON en una trama de **texto**. Todo mensaje tiene el campo `"tipo"` (string).
- **Solo salida:** el backend envía; los mensajes que llegan del cliente se leen y se **ignoran** (cualquier trama, incluida la binaria).
- **Codificación:** UTF-8. Fechas en ISO 8601 UTC.

## 2. Secuencia y orden por cliente

1. Al conectar, el backend envía **`estado` como primer mensaje**. Contiene el dispositivo y la prueba activa, si la hay.
   No se envía historial: un cliente que se conecta a mitad de una prueba recibe `estado` con `prueba` no nula y a partir de ahí las `muestra`.
2. Después, los mensajes se envían en el orden en que se generan:
   `prueba_iniciada` → `muestra` (una o más) → `prueba_terminada`.
3. Las `muestra` de una prueba solo aparecen entre su `prueba_iniciada` (o el `estado` que la incluye) y su `prueba_terminada`.
4. Al desconectarse el dispositivo con una prueba activa: `prueba_terminada` con `estado: "interrumpida"` y después `dispositivo` con `conectado: false`.
5. `dispositivo` se envía cuando cambia la conexión del dispositivo.

## 3. Mensajes

Los nombres de campo son exactos y en `snake_case`. Un cliente debe ignorar los campos y los `tipo` que no conozca (sección 7).

### 3.1 `estado`

| Campo | Tipo | Unidad | Regla / nulos |
|---|---|---|---|
| `tipo` | string | — | `"estado"` |
| `contrato` | string | — | `"1.0"` (`CONTRATO_STREAM`) |
| `dispositivo` | objeto | — | `{conectado: bool, origen: "real"\|"simulado"\|null, firmware: string\|null}`; `origen` y `firmware` son `null` si `conectado` es `false` |
| `prueba` | objeto \| null | — | Objeto de `prueba_iniciada` sin el campo `tipo`; `null` si no hay prueba activa |

### 3.2 `dispositivo`

| Campo | Tipo | Unidad | Regla / nulos |
|---|---|---|---|
| `tipo` | string | — | `"dispositivo"` |
| `conectado` | bool | — | Siempre presente |
| `origen` | string \| null | — | `"real"` o `"simulado"`; `null` si `conectado` es `false` |
| `firmware` | string \| null | — | Versión informada por el dispositivo; `null` si `conectado` es `false` |

### 3.3 `prueba_iniciada`

| Campo | Tipo | Unidad | Regla / nulos |
|---|---|---|---|
| `tipo` | string | — | `"prueba_iniciada"` |
| `prueba_id` | string (UUID) | — | Generado en PostgreSQL; nunca nulo |
| `condicion` | int | — | 1–4 (ojos abiertos/cerrados × superficie rígida/blanda, ver constitución) |
| `duracion_s` | número | s | Duración configurada |
| `inicio` | string | ISO 8601 UTC | Instante de inicio |
| `origen` | string | — | `"real"` o `"simulado"` |
| `calibracion` | string | — | `"cal-<n>"`, `"SIMULADO"` o `"sin_calibracion"` |
| `conversion` | string | — | `"calibrada"` o `"sin_calibracion"` |

### 3.4 `muestra`

| Campo | Tipo | Unidad | Regla / nulos |
|---|---|---|---|
| `tipo` | string | — | `"muestra"` |
| `prueba_id` | string (UUID) | — | Prueba a la que pertenece |
| `seq` | int | — | ≥ 0; crece dentro de la prueba |
| `t_ms` | int | ms | Tiempo tal como lo marca el dispositivo |
| `t_s` | número | s | 3 decimales. Tiempo relativo a la primera muestra válida de la prueba; la primera vale `0` |
| `origen` | string | — | `"real"` o `"simulado"` |
| `conversion` | string | — | `"calibrada"` o `"sin_calibracion"` |
| `peso_kg` | número \| null | kg | 3 decimales. `null` si `conversion` es `sin_calibracion` |
| `cop_x_mm` | número \| null | mm | 1 decimal. `null` si no hay COP (ver sección 4) |
| `cop_y_mm` | número \| null | mm | 1 decimal. `null` si no hay COP (ver sección 4) |
| `cop_estado` | string | — | `"ok"`, `"carga_insuficiente"` o `"sin_calibracion"` |
| `saturada` | bool | — | Siempre presente |
| `celdas_saturadas` | lista de string | — | Siempre presente; subconjunto de `"C1"`..`"C4"`, en ese orden. Vacía si no hay saturación |
| `crudo` | objeto \| null | cuentas HX711 | `{"C1".."C4": int}`; solo con `conversion: "sin_calibracion"`; si no, `null` |
| `neto` | objeto \| null | cuentas | `{"C1".."C4": número}` = crudo − último vacío conocido al iniciar la prueba, 1 decimal. `null` si la conversión es `calibrada` o si no hubo tara |

### 3.5 `prueba_terminada`

| Campo | Tipo | Unidad | Regla / nulos |
|---|---|---|---|
| `tipo` | string | — | `"prueba_terminada"` |
| `prueba_id` | string (UUID) | — | Prueba que termina |
| `estado` | string | — | `"completada"`, `"detenida"` o `"interrumpida"` |
| `fin` | string | ISO 8601 UTC | Instante de fin |
| `contadores` | objeto | — | Mismo objeto que `prueba.contadores` de REST: `recibidas`, `validas`, `descartadas`, `invalidas`, `fuera_de_orden`, `duplicadas`, `perdidas`, `frecuencia_hz` |

## 4. Reglas de contenido de `muestra`

- **Conversión `calibrada`:** con peso ≥ 2 kg, `cop_estado = "ok"` y COP numérico. Con peso < 2 kg o `Q ≤ 0`, `cop_estado = "carga_insuficiente"`, COP `null` y peso numérico.
- **Conversión `sin_calibracion`:** `peso_kg`, `cop_x_mm` y `cop_y_mm` son `null`; `cop_estado = "sin_calibracion"`; `crudo` y `neto` van informados.
  **Nunca se envía un COP ni un peso estimado sin calibración.**
- **Saturación:** `saturada` y `celdas_saturadas` salen de la función `saturadas` de la spec 003 sobre el crudo (celdas en el extremo del rango del HX711).
- **Precisión:** `peso_kg` a 3 decimales; `cop_x_mm`, `cop_y_mm` y `neto` a 1 decimal.
- **Sin kg por celda:** el stream no envía el peso de cada celda; solo el total.

## 5. Sistema de coordenadas

Mismo sistema que la spec 003 (cuadrado de 500 mm, origen en el centro de los 4 apoyos).

- Montaje (vista superior): `C3 C2 / C4 C1`.
- Apoyos: C1 (+250, −250), C2 (+250, +250), C3 (−250, +250), C4 (−250, −250), en mm.
- **x** = ML: positivo hacia la derecha (hacia C1/C2).
- **y** = AP: positivo hacia anterior (hacia C2/C3).
- Las coordenadas del COP se dan en mm respecto al centro.

## 6. Descarte y clientes lentos

- Cada cliente tiene una cola de **50 muestras** pendientes como máximo.
- Si llega una muestra nueva con la cola llena, se descarta la **más antigua pendiente de ese cliente**. Otros clientes no se ven afectados.
- Solo se descartan `muestra`. `estado`, `dispositivo`, `prueba_iniciada` y `prueba_terminada` **nunca** se descartan.
- Un cliente que no consume no bloquea al backend ni a otros clientes.
- Los descartes se registran en el log del backend como resumen; no se informan en el stream.

## 7. Política de versiones

- `contrato` del `estado` tiene el formato `"MAYOR.MENOR"`.
- **Menor** (`1.1`, `1.2`…): solo añade campos o tipos de mensaje. Un cliente `1.0` **ignora** campos y `tipo` desconocidos.
- **Mayor** distinta de `1`: incompatible. El cliente debe avisar y no interpretar el stream.
- Quitar o renombrar un campo, o cambiar su unidad, exige una nueva mayor.

## 8. Ejemplos (SIMULADO)

```json
{"tipo":"estado","contrato":"1.0","dispositivo":{"conectado":true,"origen":"simulado","firmware":"simulador-0.2"},"prueba":null}
{"tipo":"prueba_iniciada","prueba_id":"3f2b…","condicion":2,"duracion_s":10.0,"inicio":"2026-12-13T15:00:00+00:00","origen":"simulado","calibracion":"cal-3","conversion":"calibrada"}
{"tipo":"muestra","prueba_id":"3f2b…","seq":12,"t_ms":1200,"t_s":1.2,"origen":"simulado","conversion":"calibrada","peso_kg":70.012,"cop_x_mm":12.3,"cop_y_mm":-4.8,"cop_estado":"ok","saturada":false,"celdas_saturadas":[],"crudo":null,"neto":null}
{"tipo":"muestra","prueba_id":"7a10…","seq":3,"t_ms":300,"t_s":0.3,"origen":"simulado","conversion":"sin_calibracion","peso_kg":null,"cop_x_mm":null,"cop_y_mm":null,"cop_estado":"sin_calibracion","saturada":false,"celdas_saturadas":[],"crudo":{"C1":120500,"C2":-84800,"C3":40300,"C4":-14900},"neto":{"C1":99.6,"C2":199.6,"C3":299.8,"C4":100.1}}
{"tipo":"prueba_terminada","prueba_id":"3f2b…","estado":"completada","fin":"2026-12-13T15:00:10+00:00","contadores":{"recibidas":100,"validas":100,"descartadas":0,"invalidas":0,"fuera_de_orden":0,"duplicadas":0,"perdidas":0,"frecuencia_hz":10.0}}
```

## 9. Cambios

- **1.0 (2026-12-13):** primera versión. Spec 005 (COP en tiempo real y plotter).
