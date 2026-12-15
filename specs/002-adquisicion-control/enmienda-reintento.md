# Enmienda a la spec 002: reenvío de un comando sin confirmación (D-014)

- **Estado:** Implementada (2026-12-13, D-014): pytest 553, `--solo flujo` 42/43 (F19 por log acumulado, ya anotada), placa real 25/25 taras con 1 reenvío
- **Origen:** prueba con la placa real por USB. En 30 ciclos `iniciar`/`detener`, 1 de 60 respuestas llegó corrupta:
  unos 64 bytes `0xFF` en lugar del `{` inicial (`b'\xff…\xff"tipo":"respuesta","id":"i3","resultado":"aceptado"}'`).
  El puente la descarta por no ser UTF-8 (`no_utf8`), el backend no recibe la confirmación y responde
  `504 dispositivo_sin_respuesta`, mientras el ESP32 **sí** aceptó y se queda enviando muestras. Las ~990 muestras
  restantes llegaron bien. Una calibración necesita unas 90 respuestas, así que casi seguro falla antes de terminar.
  La persona decide no cambiar el cable (único disponible) y hacer tolerante al backend (opción 2).

## 1. Cambios en los requisitos

| ID | Requisito | Criterio de aceptación |
|---|---|---|
| RF-06a | **Un reenvío si no llega confirmación.** Si la respuesta a `iniciar`, `detener` o `tarar` no llega en el tiempo de RNF-04, el backend reenvía **una vez** el mismo comando con el **mismo `id`** y los mismos campos, y espera de nuevo el mismo tiempo. Vale la primera respuesta válida con ese `id`, sea del primer envío o del reenvío. Solo si tampoco llega se da el comando por fallido (comportamiento actual). Cada reenvío se registra en el log (tipo de comando, sin datos de la prueba más allá del id) y se cuenta en `GET /estado` (`dispositivo.reenvios`). | Dado el simulador que **pierde la primera respuesta** de cada comando, cuando se inicia, detiene y tara, entonces las tres operaciones terminan bien (201/200) y `reenvios` aumenta en 3. Dado el simulador en modo "no responde", entonces el comando falla con 504 tras dos esperas. |
| RF-06b | **`detener` repetido.** Si la respuesta al **reenvío** de `detener` es `rechazado` con motivo `prueba_no_activa`, se trata como confirmada (el primer `detener` llegó y su respuesta se perdió). | Dado el simulador que pierde la respuesta del primer `detener`, cuando el backend reenvía, entonces la prueba queda `detenida` sin advertencia `dispositivo_sin_confirmar_detener`. |
| RF-06c | **`detener` tras un `iniciar` fallido.** Si `iniciar` (prueba o captura de calibración) acaba en 504, el backend envía un `detener` con ese `prueba_id` sin esperar su respuesta, para que un dispositivo que sí aceptó deje de transmitir. | Dado el simulador que acepta `iniciar` pero nunca envía la respuesta, cuando el backend da 504, entonces el simulador recibe `detener` con ese `prueba_id` y deja de enviar muestras. |
| RNF-04 (enmendado) | Espera por envío: ≤ 2 s para `iniciar` y `detener`, ≤ 5 s para `tarar` (sin cambio). Con el reenvío, el fallo definitivo llega en ≤ 4 s (`iniciar`, `detener`) y ≤ 10 s (`tarar`). | F25 pasa a: `iniciar` 504 en ≤ 4,5 s y `tarar` 504 en ≤ 10,5 s. |

Sin cambios en el firmware: ya acepta un `iniciar` repetido de la misma prueba (`aceptado`) y un `tarar` repetido
mide otra vez el vacío (válido). El contrato ESP32↔backend sigue en **1.0**: se añade a "Cambios" que el backend puede
reenviar un comando con el mismo `id` y que el dispositivo debe tolerarlo. REST pasa a **v1.3** (aditivo:
`dispositivo.reenvios` en `/estado` y tiempos de 504 documentados).

## 2. Plan

- `backend/app/acquisition/servicio.py`, `_enviar_comando`: el futuro sigue registrado con el mismo `id` durante las dos
  esperas; tras la primera espera vencida, se reenvía el mismo JSON y se espera otra vez; contador `_reenvios`.
  Parámetro `reintentar=True` (el `detener` de RF-06c usa `reintentar=False` y no espera).
- `detener` y `_finalizar`: aceptar `rechazado/prueba_no_activa` solo si llegó tras un reenvío (el resultado de
  `_enviar_comando` indica si hubo reenvío).
- `iniciar` y `capturar`: en el camino de 504, `detener` sin espera (RF-06c).
- `scripts/simulador_esp32.py`: modo `pierde_primera` (descarta la primera respuesta de cada `id`), datos SIMULADOS.
- Verificación: F25 con los tiempos nuevos; fila nueva F40 (modo `pierde_primera`: iniciar, detener y tarar bien y
  `reenvios` +3). Contratos `esp32-backend-v1.md` ("Cambios") y `rest-v1.md` v1.3.

## 3. Tareas

- [x] **T45** Tests de `_enviar_comando`: respuesta del primer envío, respuesta del reenvío, ninguna respuesta (dos
  esperas), respuesta tardía del primer envío durante la segunda espera, conexión rota en el reenvío.
- [x] **T46** Implementar el reenvío y el contador en `servicio.py`; `reenvios` en `/estado`.
- [x] **T47** Tests e implementación de RF-06b y RF-06c (prueba y captura).
- [x] **T48** Simulador: modo `pierde_primera`; tests.
- [x] **T49** Verificación: F25 con tiempos nuevos y fila F40; contratos y README.
- [x] **T50** Verificación E2E (agente principal) y prueba de 30 ciclos con la placa real a través del puente (persona).
