# ESP32 ↔ backend — versión 1.0 — 2026-12-12

Contrato del canal entre el ESP32 (cliente WebSocket) y el backend FastAPI (`backend/app/`). Lo cumplen el backend
(`backend/app/acquisition/`, `backend/app/api/`) y el firmware (cuando la spec 006 lo sustituya; hoy el firmware
habla el Serial v1 a 5 Hz con kg, que es solo de depuración y no es este contrato; la 006 enviará crudos a 10 Hz). El simulador de `scripts/simulador_esp32.py`
también lo cumple y es la referencia para pruebas sin hardware.

Los ejemplos de este documento que llevan la marca **SIMULADO** son mensajes de prueba: no representan a una persona
ni derivan de mediciones reales.

## 1. Transporte

- **Endpoint:** `ws://<backend>/ws/dispositivo` (en producción, `wss://` a través del proxy HTTPS).
- **Conexión:** la abre siempre el dispositivo (el backend no conecta). Una sola conexión a la vez.
- **Formato:** cada mensaje es un objeto JSON en una trama de **texto**. Todo mensaje tiene el campo `"tipo"` (string).
- **Campos desconocidos:** se ignoran (política de versiones, sección 7).
- **Sin broker intermedio:** el mismo canal lleva muestras (dispositivo → backend) y comandos (backend → dispositivo).
- Etapa 1 (USB): los mensajes viajan por Serial mediante el puente; ver [transporte-usb-v1.md](transporte-usb-v1.md). El contrato no cambia.

## 2. Secuencia

1. El dispositivo abre la conexión WebSocket.
2. El dispositivo envía `presentacion` como **primer mensaje**, en un máximo de **5 s** tras conectar.
   Si no se presenta a tiempo, o la presentación no es válida, el backend cierra con código `4003`.
3. A partir de ahí, el dispositivo puede recibir comandos (`iniciar`, `detener`, `tarar`) y responder con `respuesta`.
4. El dispositivo **arranca sin prueba** en cada conexión. Solo envía `muestra` entre un `iniciar` aceptado y su `detener`
   (o el fin de la prueba).

## 3. Mensajes del dispositivo al backend

### 3.1 `presentacion`

Obligatorio, primer mensaje de cada conexión.

| Campo | Tipo | Regla |
|---|---|---|
| `tipo` | string | Valor fijo `"presentacion"`. |
| `contrato` | string | Versión del contrato que implementa el dispositivo, formato `"MAYOR.MENOR"` (sección 7). |
| `firmware` | string | No vacío. Identifica la versión del firmware o del simulador. |
| `origen` | string | `"real"` o `"simulado"`. Se repite en cada `muestra`. |

El dispositivo no calibra ni conoce la calibración; la asigna el backend. Si envía `calibracion`, se ignora.

Ejemplo **SIMULADO**:

```json
{"tipo":"presentacion","contrato":"1.0","firmware":"simulador-0.2","origen":"simulado"}
```

### 3.2 `muestra`

Solo se envía durante una prueba activa (entre un `iniciar` aceptado y su `detener`).

| Campo | Tipo | Regla |
|---|---|---|
| `tipo` | string | Valor fijo `"muestra"`. |
| `prueba_id` | string (UUID) | El recibido en el comando `iniciar`. |
| `seq` | int ≥ 0 | Número de secuencia. **Empieza en 0** en cada prueba y sube de 1 en 1. |
| `t_ms` | int ≥ 0 | Reloj del dispositivo, en milisegundos. Se reinicia con el dispositivo. **No** es la hora de recepción en el backend. |
| `celdas_crudo` | objeto | Exactamente las claves `C1`, `C2`, `C3`, `C4` (montaje `C3 C2 / C4 C1`). Valores **enteros** con signo de 24 bits (−8 388 608 … 8 388 607) tal como los entrega el HX711, **sin tara, sin factor, sin promediar** (una conversión por muestra). El signo depende del cableado de cada celda. Un valor decimal (`1.5`, `1.0`), booleano o fuera de rango es inválido. El backend no valida rangos físicos. |
| `origen` | string | Igual al `origen` de la `presentacion`. |

- **No existe el campo `total`.** El total, si se necesita, lo calcula el backend.

Ejemplo **SIMULADO**:

```json
{"tipo":"muestra","prueba_id":"0b7e3c1a-5f2d-4e8b-9a61-2c4d7e9f0a13","seq":0,"t_ms":1234,"celdas_crudo":{"C1":330000,"C2":-289750,"C3":265000,"C4":-209750},"origen":"simulado"}
```

### 3.3 `respuesta`

Contesta a un comando del backend. Reutiliza el `id` del comando.

| Campo | Tipo | Regla |
|---|---|---|
| `tipo` | string | Valor fijo `"respuesta"`. |
| `id` | string | El `id` del comando al que contesta. |
| `resultado` | string | Para `iniciar` y `detener`: `aceptado` \| `rechazado`. Para `tarar`: `terminado` \| `rechazado`. |
| `motivo` | string | Opcional, texto libre para depuración. |
| `vacio_crudo` | objeto | Solo para `tarar` con `terminado`; **obligatorio** en ese caso. Exactamente las claves `C1..C4`; cada valor es un número finito (entero o decimal, no booleano) dentro de −8 388 608 … 8 388 607: la media de las lecturas crudas en cuentas. |
| `lecturas` | int ≥ 1 | Solo para `tarar` con `terminado`; **obligatorio** en ese caso. Cuántas lecturas por celda se promediaron (no booleano). |

- `tarar` se responde **al terminar** la tara, no al recibirla.
- Una respuesta `terminado` a `tarar` sin `vacio_crudo` o `lecturas`, o con ellos inválidos, se trata como `rechazado`.
- Los campos `vacio_crudo` y `lecturas` se ignoran en las respuestas a `iniciar` y `detener`.
- Cualquier `resultado` distinto de los válidos para ese comando se trata como `rechazado`.

Ejemplos **SIMULADOS**:

```json
{"tipo":"respuesta","id":"c1","resultado":"aceptado"}
{"tipo":"respuesta","id":"c2","resultado":"rechazado","motivo":"simulado"}
{"tipo":"respuesta","id":"c3","resultado":"terminado","vacio_crudo":{"C1":120000.4,"C2":-84999.6,"C3":40000.2,"C4":-15000.1},"lecturas":30}
```

## 4. Mensajes del backend al dispositivo (comandos)

| Comando | Campos | Respuesta esperada | Espera máxima |
|---|---|---|---|
| `iniciar` | `tipo="iniciar"`, `id`, `prueba_id` (UUID) | `respuesta` con `aceptado` o `rechazado` | 2 s |
| `detener` | `tipo="detener"`, `id`, `prueba_id` (UUID) | `respuesta` con `aceptado` o `rechazado` | 2 s |
| `tarar` | `tipo="tarar"`, `id`, `lecturas` (opcional) | `respuesta` con `terminado` (con `vacio_crudo` y `lecturas`) o `rechazado` | 5 s |

- `tarar` pide al dispositivo medir el vacío (plataforma descargada) y devolver sus medias crudas. El dispositivo **no** guarda ni aplica la tara.
- `lecturas` (int ≥ 1) lo fija el backend (constante `LECTURAS_TARA = 30`). A 10 SPS, 30 lecturas ≈ 3 s, dentro de la espera de 5 s. Un dispositivo que no lo entienda usa su valor por defecto y lo informa en `lecturas` de la respuesta.
- `id`: cadena `"c<n>"`, única dentro de la conexión.
- Si vence la espera, el backend **reenvía una vez** el mismo comando, con el mismo `id` y los mismos campos, y espera de nuevo el mismo tiempo (enmienda 002, D-014). Vale la primera respuesta válida con ese `id`, sea del primer envío o del reenvío. Solo si tampoco llega, el comando se considera fallido (`dispositivo_sin_respuesta` en la API REST, ver `docs/contratos/rest-v1.md`).
- **Obligación del dispositivo:** debe tolerar un comando repetido con el mismo `id`. Un `iniciar` repetido de la misma prueba se responde `aceptado`, y un `tarar` repetido mide otra vez el vacío. El backend interpreta un `rechazado` con motivo `prueba_no_activa` en la respuesta al reenvío de `detener` como confirmado (RF-06b de la enmienda 002). Si `iniciar` acaba sin respuesta, el backend envía `detener` con el mismo `prueba_id` sin esperar respuesta (RF-06c).
- `iniciar` y `detener` llevan el `prueba_id` de la prueba.

Ejemplos **SIMULADOS**:

```json
{"tipo":"iniciar","id":"c1","prueba_id":"0b7e3c1a-5f2d-4e8b-9a61-2c4d7e9f0a13"}
{"tipo":"detener","id":"c2","prueba_id":"0b7e3c1a-5f2d-4e8b-9a61-2c4d7e9f0a13"}
{"tipo":"tarar","id":"c3","lecturas":30}
```

## 5. Cierre de la conexión por el backend

El backend cierra con un código WebSocket y un motivo en la trama de cierre:

| Código | Motivo | Cuándo |
|---|---|---|
| `4001` | `version_contrato_incompatible` | La versión de `presentacion.contrato` tiene un MAYOR distinto de 1. |
| `4002` | `dispositivo_ya_conectado` | Ya hay otra conexión de dispositivo activa. |
| `4003` | `presentacion_invalida` | No llegó `presentacion` en 5 s, o no es válida. |

## 6. Reglas de procesamiento de `muestra` en el backend

Reglas de los RF-17 a RF-20 de la spec 002.

- **Sin prueba activa**, o `prueba_id` distinto del activo: la muestra se descarta y cuenta como `descartadas_sin_prueba`.
- **Con prueba activa:**
  - Estructura inválida (campo faltante, tipo incorrecto, valor no finito, celdas distintas de `C1..C4`, valor que no es entero o está fuera de −8 388 608 … 8 388 607): se descarta y cuenta como `invalidas`.
    Un mensaje con `tipo` desconocido o JSON inválido también se ignora y cuenta como inválido. **No cierra la conexión.**
  - `seq` igual al último aceptado: se descarta y cuenta como `duplicadas`.
  - `seq` menor que el último aceptado: se descarta y cuenta como `fuera_de_orden`.
  - `seq` mayor que `último + 1`: se acepta y `perdidas += seq - último - 1`. La primera muestra aceptada con `seq = k > 0` suma `k` pérdidas.
  - Una muestra tardía descartada no resta de `perdidas`.
- **Frecuencia medida** = `(validas - 1) / (t_rec_última_válida - t_rec_primera_válida)`, con la hora de **recepción** del backend
  (reloj monotónico), no con `t_ms`. Es `null` con menos de 2 muestras válidas.
- Las muestras no se guardan ni se reenvían en este contrato. El almacenamiento de series crudas lo define su spec.

## 7. Versiones

- La versión es la cadena `"MAYOR.MENOR"`, por ejemplo `"1.0"`.
- **Compatible** si el MAYOR del dispositivo es igual al MAYOR del backend (hoy, 1).
- **Cambio menor:** solo añade campos opcionales. El receptor ignora los campos que no conoce.
- **Cambio mayor:** rompe la compatibilidad. El backend cierra con `4001`.
- Un cambio de contrato exige actualizar ambos extremos en la misma feature y subir su versión (Constitución, III).

## 8. Cambios

- **1.0 (2026-12-13, enmienda 002 D-014, sin cambio de versión):** el backend puede reenviar un comando con el mismo `id` si no recibe confirmación (sección 4); el dispositivo debe tolerarlo. No cambia ningún campo ni mensaje.
- **1.0 (2026-12-12):** primera versión del contrato ESP32 ↔ backend (spec 002). Define `presentacion`, `muestra`,
  `respuesta` (dispositivo → backend) y `iniciar`, `detener`, `tarar` (backend → dispositivo), los códigos de cierre
  `4001`, `4002` y `4003`, y las reglas de descarte y conteo de muestras.
- **1.0 (2026-12-12, redefinida antes de su integración por la enmienda de la spec 003, D-009):** `celdas_kg` → `celdas_crudo`
  (enteros de 24 bits), se elimina `presentacion.calibracion`, `tarar` devuelve `vacio_crudo` y `lecturas`.
