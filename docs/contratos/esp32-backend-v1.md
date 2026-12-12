# ESP32 ↔ backend — versión 1.0 — 2026-12-12

Contrato del canal entre el ESP32 (cliente WebSocket) y el backend FastAPI (`backend/app/`). Lo cumplen el backend
(`backend/app/acquisition/`, `backend/app/api/`) y el firmware (cuando la spec 006 lo sustituya; hoy el firmware
habla el Serial v1 a 5 Hz, que es solo de depuración y no es este contrato). El simulador de `scripts/simulador_esp32.py`
también lo cumple y es la referencia para pruebas sin hardware.

Los ejemplos de este documento que llevan la marca **SIMULADO** son mensajes de prueba: no representan a una persona
ni derivan de mediciones reales.

## 1. Transporte

- **Endpoint:** `ws://<backend>/ws/dispositivo` (en producción, `wss://` a través del proxy HTTPS).
- **Conexión:** la abre siempre el dispositivo (el backend no conecta). Una sola conexión a la vez.
- **Formato:** cada mensaje es un objeto JSON en una trama de **texto**. Todo mensaje tiene el campo `"tipo"` (string).
- **Campos desconocidos:** se ignoran (política de versiones, sección 7).
- **Sin broker intermedio:** el mismo canal lleva muestras (dispositivo → backend) y comandos (backend → dispositivo).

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
| `calibracion` | string | No vacío. Identificador de la calibración usada. Los factores de calibración **no** viajan por el canal. El simulador envía `"SIMULADO"`. |

Ejemplo **SIMULADO**:

```json
{"tipo":"presentacion","contrato":"1.0","firmware":"simulador-0.1","origen":"simulado","calibracion":"SIMULADO"}
```

### 3.2 `muestra`

Solo se envía durante una prueba activa (entre un `iniciar` aceptado y su `detener`).

| Campo | Tipo | Regla |
|---|---|---|
| `tipo` | string | Valor fijo `"muestra"`. |
| `prueba_id` | string (UUID) | El recibido en el comando `iniciar`. |
| `seq` | int ≥ 0 | Número de secuencia. **Empieza en 0** en cada prueba y sube de 1 en 1. |
| `t_ms` | int ≥ 0 | Reloj del dispositivo, en milisegundos. Se reinicia con el dispositivo. **No** es la hora de recepción en el backend. |
| `celdas_kg` | objeto | Exactamente las claves `C1`, `C2`, `C3`, `C4` (montaje `C3 C2 / C4 C1`). Valores float finitos en kg, con 3 decimales. El backend no valida el rango. |
| `origen` | string | Igual al `origen` de la `presentacion`. |

- **No existe el campo `total`.** El total se calcula en el backend a partir de `celdas_kg`.

Ejemplo **SIMULADO**:

```json
{"tipo":"muestra","prueba_id":"0b7e3c1a-5f2d-4e8b-9a61-2c4d7e9f0a13","seq":0,"t_ms":1234,"celdas_kg":{"C1":10.012,"C2":9.987,"C3":10.031,"C4":10.004},"origen":"simulado"}
```

### 3.3 `respuesta`

Contesta a un comando del backend. Reutiliza el `id` del comando.

| Campo | Tipo | Regla |
|---|---|---|
| `tipo` | string | Valor fijo `"respuesta"`. |
| `id` | string | El `id` del comando al que contesta. |
| `resultado` | string | Para `iniciar` y `detener`: `aceptado` \| `rechazado`. Para `tarar`: `terminado` \| `rechazado`. |
| `motivo` | string | Opcional, texto libre para depuración. |

- `tarar` se responde **al terminar** la tara, no al recibirla.
- Cualquier `resultado` distinto de los válidos para ese comando se trata como `rechazado`.

Ejemplos **SIMULADOS**:

```json
{"tipo":"respuesta","id":"c1","resultado":"aceptado"}
{"tipo":"respuesta","id":"c2","resultado":"rechazado","motivo":"simulado"}
{"tipo":"respuesta","id":"c3","resultado":"terminado"}
```

## 4. Mensajes del backend al dispositivo (comandos)

| Comando | Campos | Respuesta esperada | Espera máxima |
|---|---|---|---|
| `iniciar` | `tipo="iniciar"`, `id`, `prueba_id` (UUID) | `respuesta` con `aceptado` o `rechazado` | 2 s |
| `detener` | `tipo="detener"`, `id`, `prueba_id` (UUID) | `respuesta` con `aceptado` o `rechazado` | 2 s |
| `tarar` | `tipo="tarar"`, `id` | `respuesta` con `terminado` o `rechazado` | 5 s |

- `id`: cadena `"c<n>"`, única dentro de la conexión.
- Si vence la espera, el comando se considera fallido (`dispositivo_sin_respuesta` en la API REST, ver `docs/contratos/rest-v1.md`).
- `iniciar` y `detener` llevan el `prueba_id` de la prueba.

Ejemplos **SIMULADOS**:

```json
{"tipo":"iniciar","id":"c1","prueba_id":"0b7e3c1a-5f2d-4e8b-9a61-2c4d7e9f0a13"}
{"tipo":"detener","id":"c2","prueba_id":"0b7e3c1a-5f2d-4e8b-9a61-2c4d7e9f0a13"}
{"tipo":"tarar","id":"c3"}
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
  - Estructura inválida (campo faltante, tipo incorrecto, valor no finito, celdas distintas de `C1..C4`): se descarta y cuenta como `invalidas`.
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

- **1.0 (2026-12-12):** primera versión del contrato ESP32 ↔ backend (spec 002). Define `presentacion`, `muestra`,
  `respuesta` (dispositivo → backend) y `iniciar`, `detener`, `tarar` (backend → dispositivo), los códigos de cierre
  `4001`, `4002` y `4003`, y las reglas de descarte y conteo de muestras.
