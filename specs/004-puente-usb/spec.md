# Spec 004 — Puente USB entre el ESP32 (Serial) y el backend (WebSocket)

- **Estado:** Implementada (2026-12-13; aprobada por D-011, revisión a posteriori de la persona)
- **Fecha:** 2026-12-13
- **Solicitud original:** [solicitud.md](solicitud.md)
- **Depende de:** spec 002 (WebSocket `/ws/dispositivo`, contrato ESP32↔backend **1.0**, ya redefinido por D-009) y del
  firmware `firmware/swayscan/` variante `usb` (`swayscan-fw-0.2-usb`), ya subido a la placa y comprobado con
  `firmware/swayscan/probar_usb.py` el 2026-12-13 (presentación 1.0, tara en 3.0 s, 31 muestras a 10.05 Hz medidos en la PC).
- **Excepción de flujo:** D-011 (spec, plan y tareas sin aprobación intermedia de la persona; las decisiones abiertas se
  toman con la opción más simple compatible con la constitución y se listan en §9).

## 1. Objetivo
Conectar la plataforma real al backend **sin WiFi** (etapa 1 del firmware): un proceso en la PC (`scripts/puente_usb.py`)
abre el puerto serie del ESP32 y el WebSocket `/ws/dispositivo` del backend y **reenvía los mensajes del contrato 1.0 en
ambos sentidos sin modificarlos**, de modo que para el backend el puente + el ESP32 son indistinguibles de un ESP32 conectado
por WebSocket. Va dirigido a la persona que desarrolla la tesis: es lo que permite recibir datos reales en la app (calibración
de la 003, COP y gráfica de la 005) antes de que exista la variante WiFi.

## 2. Alcance
- **Incluye:**
  - El puente: apertura del puerto serie y del WebSocket, reenvío en ambos sentidos, envío de `{"tipo":"presentar"}` al abrir
    o reabrir el WebSocket, filtrado de las líneas de depuración `#`, reconexión de ambos lados, consola informativa sin
    secretos y cierre limpio con Ctrl+C.
  - Configuración por argumentos de línea de comandos (puerto, baudios, URL del backend) con valores por defecto.
  - Pruebas `pytest` del puente con un **serie falso** y un **WebSocket falso**, sin hardware, sin Docker y sin red externa.
  - Una **comprobación opcional extremo a extremo sin hardware** con un "ESP32 virtual" (SIMULADO) detrás de un serie falso,
    contra el backend real.
  - Documentación de uso del puente y la lista de **verificaciones que debe hacer la persona con la placa real** (§7.2).
  - Documento de contrato del **transporte USB** (encuadre por líneas y mensaje `presentar`) en `docs/contratos/`, transcrito
    sin cambios del protocolo ya implementado en el firmware (ver §6).
  - Dependencias del puente (acceso al puerto serie y cliente WebSocket) declaradas **solo para los scripts de la PC**, no en
    el contenedor del backend.
- **No incluye:**
  - Cambios en el firmware (la variante `usb` ya implementa el protocolo; esta spec no la modifica).
  - Cambios en el backend, en el contrato ESP32↔backend 1.0, en REST, en el WebSocket backend→frontend ni en el frontend.
  - Variante WiFi del firmware (etapa 2) ni la exposición del backend en la red local (D-006 sigue vigente).
  - Ejecutar el puente dentro de un contenedor (el puerto serie está en la PC; principio VIII: solo el firmware y las
    herramientas de laboratorio quedan fuera).
  - Varios dispositivos o varios puertos a la vez (principio II: un solo dispositivo).
  - Guardar, transformar, validar o calcular nada sobre las muestras (lo hace el backend).
  - Interfaz gráfica del puente.

## 3. Escenarios de uso
1. Como investigadora, con el backend levantado y la plataforma conectada por USB, quiero arrancar el puente con un comando
   para que la app vea el dispositivo `real` y pueda tarar, iniciar y detener pruebas desde el frontend o por REST.
2. Como investigadora, si desenchufo y vuelvo a enchufar el cable USB, o si reinicio el backend, quiero que el puente se
   recupere solo, para no tener que reiniciarlo durante una sesión.
3. Como investigadora, quiero ver en la consola del puente los mensajes de depuración del firmware y un resumen periódico
   (mensajes reenviados, descartados), para saber si la adquisición funciona sin abrir el Monitor Serie.
4. Como desarrolladora, quiero probar el puente sin la placa ni el backend (serie y WebSocket falsos) y, opcionalmente, de
   extremo a extremo con un ESP32 virtual SIMULADO, para detectar regresiones sin hardware.
5. Como desarrolladora, quiero cerrar el puente con Ctrl+C y que libere el puerto serie, para poder usar después
   `probar_usb.py`, el Monitor Serie o subir firmware.

## 4. Requisitos funcionales

### 4.1 Arranque y configuración
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-01 | **Configuración por argumentos:** el puente acepta el puerto serie (por defecto `COM3`), la velocidad (por defecto `115200`, 8N1) y la URL del WebSocket del backend (por defecto `ws://localhost:8000/ws/dispositivo`). **Decisión por defecto (D-011):** solo argumentos de línea de comandos; el puente **no lee variables de entorno ni ficheros `.env`** (igual que el simulador de la 002). | Dado el puente sin argumentos, cuando arranca, entonces usa `COM3`, `115200` y `ws://localhost:8000/ws/dispositivo` y lo indica en la consola; y dado `--puerto`, `--baudios` y `--url`, entonces usa esos valores. Una búsqueda en el código del puente no encuentra lecturas de entorno ni de `.env`. |
| RF-02 | **Orden de apertura:** el puente abre primero el puerto serie y, tras la espera de reinicio (RF-03), abre el WebSocket. **Decisión por defecto (D-011):** el WebSocket solo está abierto mientras el puerto serie lo está; así una conexión WebSocket representa siempre a un ESP32 presente. | Dado el puerto serie no disponible, cuando el puente arranca, entonces no abre ninguna conexión WebSocket con el backend (el backend no ve dispositivo conectado). |
| RF-03 | **Espera de reinicio del ESP32:** al abrir (o reabrir) el puerto serie, el CP2102 reinicia el ESP32; el puente espera hasta recibir la línea de arranque que empieza por `# SwayScan` o, como máximo, **3 s** (**Decisión por defecto (D-011)**: el README del firmware indica "~2 s"; se da 1 s de margen y, si no llega la línea, se continúa igualmente). Lo recibido durante la espera no se reenvía. | Dado un serie falso que emite `# SwayScan ...` a los 0.5 s, cuando se abre, entonces el puente pasa a abrir el WebSocket antes de 1 s; y dado un serie falso que no emite esa línea, entonces lo abre a los 3 s (± 0.2 s). |

### 4.2 Reenvío
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-04 | **Presentación al abrir el WebSocket:** cada vez que el WebSocket se abre (primera vez o tras reconectar), el puente escribe en el serie `{"tipo":"presentar"}` seguido de `\n`. Este mensaje lo genera el puente y **nunca** se envía al backend. Es el único mensaje que el puente genera por su cuenta. | Dado el serie y el WebSocket falsos, cuando el WebSocket se abre dos veces (con una caída entre medias), entonces el serie recibe exactamente dos `{"tipo":"presentar"}\n` y el WebSocket falso no recibe ninguno. |
| RF-05 | **Primer mensaje = presentación:** tras abrir el WebSocket y enviar `presentar`, el puente **descarta** las líneas JSON del serie hasta la primera cuyo `tipo` sea `presentacion`, y la reenvía como primer mensaje (el backend exige la presentación como primer mensaje en ≤ 5 s, contrato 1.0 §2). El puente solo lee el campo `tipo` para esta comprobación; el texto reenviado es el original. **Decisión por defecto (D-011):** el puente no impone un plazo propio: si la presentación no llega, el backend cierra con `4003` y se aplica la reconexión (RF-11). | Dado un serie falso que, tras `presentar`, emite una `muestra` atrasada y después la `presentacion`, cuando se abre el WebSocket, entonces el WebSocket falso recibe primero la `presentacion` (idéntica byte a byte a la línea del serie) y la `muestra` atrasada no se reenvía (cuenta como descartada). |
| RF-06 | **Serie → WebSocket sin modificar:** tras la presentación, cada línea del serie que no empieza por `#` y no está vacía se envía como **una trama de texto** con el contenido exacto de la línea, sin el fin de línea (`\n` y, si lo hay, `\r`). El puente no valida, reordena, agrupa, deduplica ni completa los mensajes (`muestra`, `respuesta`, `presentacion`, o una línea que no sea JSON: la valida el backend, que la cuenta como inválida). | Dado un serie falso que emite 100 líneas del contrato (SIMULADAS) intercaladas con líneas `#` y líneas vacías, cuando se reenvían, entonces el WebSocket falso recibe exactamente las 100 tramas, en el mismo orden e idénticas carácter a carácter. |
| RF-07 | **WebSocket → serie sin modificar:** cada trama de **texto** del backend (`iniciar`, `detener`, `tarar` u otra) se escribe en el serie tal cual, codificada en UTF-8, seguida de `\n`. **Decisión por defecto (D-011):** las tramas **binarias** y las tramas de texto que contienen un salto de línea (romperían el encuadre por líneas) no se escriben; se descartan y se cuentan. El puente no comprueba la longitud (el firmware ignora líneas de más de 511 caracteres y lo indica con una línea `#`). | Dado el WebSocket falso que envía 3 comandos SIMULADOS, una trama binaria y un texto con un salto de línea interno, cuando el puente los procesa, entonces el serie recibe exactamente los 3 comandos, cada uno idéntico al original más `\n`, y el resumen cuenta 2 descartes del backend. |
| RF-08 | **Líneas de depuración:** las líneas del serie que empiezan por `#` no se reenvían nunca; se muestran en la consola del puente. **Decisión por defecto (D-011):** se muestran siempre (sin opción para ocultarlas). | Dado un serie falso que emite `# Tara terminada.`, cuando el puente la recibe, entonces aparece en su consola y el WebSocket falso no la recibe. |
| RF-09 | **Sin backend, se descarta:** mientras el WebSocket no está abierto, las líneas del serie (salvo las `#`, que se siguen mostrando) se **descartan** y se cuentan; no se acumulan para enviarlas después. | Dado el WebSocket caído, cuando el serie falso emite 20 muestras SIMULADAS y luego el WebSocket se reabre, entonces ninguna de esas 20 llega al WebSocket falso y el resumen las cuenta como descartadas. |
| RF-10 | **Codificación:** una línea del serie que no es UTF-8 válido se descarta y se cuenta (no se reenvía con caracteres sustituidos, porque sería una modificación). | Dado un serie falso que emite una línea con bytes no UTF-8, cuando el puente la recibe, entonces no se reenvía y el resumen la cuenta como descartada. |

### 4.3 Reconexión
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-11 | **Caída del WebSocket:** si el backend cierra la conexión (incluidos los códigos `4001`, `4002`, `4003`) o no está disponible, el puente muestra el código y el motivo de cierre (si los hay), mantiene abierto el serie y reintenta abrir el WebSocket **cada 2 s** (**Decisión por defecto (D-011)**: intervalo fijo, sin espera creciente ni límite de intentos, también para `4001`). Al reconectar aplica RF-04 y RF-05. Para `4002` la consola indica que hay otro dispositivo conectado (p. ej. el simulador) y para `4003` que no llegó una presentación válida (p. ej. firmware que no es la variante `usb`). | Dado un WebSocket falso que rechaza las 3 primeras conexiones y acepta la cuarta, cuando el puente arranca, entonces se conecta en el cuarto intento, unos 6 s después del primero (± 1 s), y envía `presentar`; y dado un cierre con `4002`, entonces la consola muestra `4002` y el aviso del otro dispositivo. |
| RF-12 | **Caída del serie:** si el puerto serie deja de estar disponible (cable desenchufado, puerto ocupado por otro programa, error de lectura/escritura), el puente **cierra el WebSocket** (el backend registra la desconexión del dispositivo, como haría con un ESP32 WiFi) y reintenta abrir el serie **cada 2 s**. Al reabrirlo aplica RF-03 y después abre el WebSocket (RF-02, RF-04). Si el puerto no existe, la consola indica su nombre y la lista de puertos serie disponibles (solo sus nombres). | Dado el serie falso que falla con un error de lectura, cuando el puente lo detecta, entonces el WebSocket falso ve el cierre de la conexión antes de 1 s, y cuando el serie vuelve a estar disponible, entonces el puente lo reabre, espera el reinicio y abre un WebSocket nuevo con `presentar`. |
| RF-13 | **Reinicio del ESP32 con el puerto abierto:** si con el WebSocket abierto llega del serie una línea que empieza por `# SwayScan` (el ESP32 se reinició y perdió su estado), el puente cierra el WebSocket y lo reabre, aplicando RF-04 y RF-05. **Decisión por defecto (D-011):** se usa la línea de arranque del firmware como señal de reinicio, la misma que indica su README. | Dado un WebSocket abierto, cuando el serie falso emite `# SwayScan swayscan-fw-0.2-usb (contrato 1.0)`, entonces el WebSocket falso ve una desconexión y una conexión nueva cuyo primer mensaje es la `presentacion`. |

### 4.4 Consola, secretos y cierre
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-14 | **Consola informativa:** el puente muestra, con hora local, los eventos (serie abierto/cerrado, WebSocket abierto/cerrado con código y motivo, reintentos), las líneas `#`, los comandos del backend y las `respuesta` del ESP32, y un **resumen cada 10 s** con: líneas reenviadas en cada sentido, muestras reenviadas y descartes por causa (sin backend, antes de la presentación, no UTF-8, tramas del backend descartadas). **Decisión por defecto (D-011):** las `muestra` no se muestran una a una (10 por segundo saturarían la consola); los reintentos fallidos repetidos se muestran una vez por cada cambio de causa, no en cada intento. | Dado el puente reenviando muestras SIMULADAS durante 25 s, cuando se lee su salida, entonces hay 2 resúmenes, ninguna línea con el contenido de una `muestra`, y los contadores del último resumen coinciden con lo que recibió el WebSocket falso. |
| RF-15 | **Sin secretos:** el puente no lee, guarda ni imprime contraseñas, tokens ni credenciales; no lee `.env` (RF-01). Si la URL lleva usuario o contraseña, la consola la muestra sin ellos. | Dado `--url ws://usuario:clave@localhost:8000/ws/dispositivo`, cuando el puente arranca y reintenta, entonces su salida no contiene `clave` ni `usuario`. |
| RF-16 | **Cierre limpio con Ctrl+C:** al recibir Ctrl+C el puente deja de reenviar, cierra el WebSocket con cierre normal (`1000`) si está abierto, cierra el puerto serie, muestra un último resumen y termina con código de salida `0`, sin traza de error. El puente no envía ningún comando extra al ESP32 al cerrar (**Decisión por defecto (D-011)**: el backend ya trata la desconexión como en la 002, y la próxima apertura del puerto reinicia el ESP32). | Dado el puente conectado a ambos falsos, cuando se le envía la interrupción, entonces termina en ≤ 2 s con código `0`, el WebSocket falso ve un cierre `1000`, el serie falso queda cerrado y el serie no recibió nada después de la interrupción. Dado el puente reintentando sin serie ni backend, cuando se interrumpe, entonces termina igual en ≤ 2 s. |

### 4.5 Pruebas, verificación y documentación
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-17 | **Pruebas `pytest` sin hardware:** existen pruebas con un serie falso y un WebSocket falso (este puede ser un servidor local en `127.0.0.1` o un sustituto en memoria) que cubren RF-02 a RF-16. Todos los mensajes de prueba están marcados como SIMULADOS. Se ejecutan sin la placa, sin Docker y sin red externa. | Dado un equipo sin la placa y sin Docker, cuando se ejecuta `pytest` sobre las pruebas del puente, entonces existen pruebas para cada RF de RF-02 a RF-16 y todas pasan. |
| RF-18 | **Comprobación opcional extremo a extremo sin hardware:** un **ESP32 virtual** (SIMULADO), conectado al puente a través de un serie falso, habla el protocolo de la etapa 1 (línea de arranque, `presentacion` con `origen` `simulado`, respuesta a `presentar`, `tarar`, `iniciar`, `detener` y muestras a 10 Hz) contra el **backend real** levantado con compose. Comprueba por REST: el dispositivo aparece conectado; una tara termina; una prueba iniciada recibe muestras válidas y se detiene. **Decisión por defecto (D-011):** se integra en la vía única de verificación E2E (D-008) como comprobación **opcional**, que solo corre si se pide expresamente; si ya hay otro dispositivo conectado (p. ej. el simulador) se marca `OMITIDA` y no se interrumpe al otro dispositivo. Deja el entorno como estaba (mismas reglas de limpieza que las verificaciones de la 002/003). | Dado el entorno levantado sin dispositivo conectado, cuando se ejecuta la verificación con la comprobación del puente activada, entonces hay filas PASA/FALLA para: dispositivo conectado con origen `simulado`, tara terminada, prueba con ≥ 1 muestra válida y 0 inválidas, prueba detenida; y dado el simulador conectado, entonces esas filas salen `OMITIDA`. |
| RF-19 | **Origen de los datos:** el puente no cambia el campo `origen`: con la placa real llega `real` y con el ESP32 virtual `simulado`, tal como los emite cada uno. | Dado el ESP32 virtual, cuando se consulta el estado del backend, entonces el dispositivo aparece con origen `simulado`; y dado la placa (verificación V-02), entonces aparece `real` con firmware `swayscan-fw-0.2-usb`. |
| RF-20 | **Documentación de uso:** un README del puente explica: requisitos (Python 3.11 y las dependencias de los scripts), cómo instalarlas fuera del contenedor, el comando con sus argumentos y valores por defecto, que hay que **cerrar el Monitor Serie / `probar_usb.py`** y **parar el simulador** (código `4002`) antes de arrancarlo, qué significan los mensajes de la consola y los códigos `4001`/`4002`/`4003`, cómo se recupera de cada caída, y la lista de verificaciones con la placa real de §7.2. El README del firmware enlaza al del puente. | Dado el README, cuando una persona que no ha usado el puente lo sigue con la placa conectada, entonces puede arrancarlo, reconocer la conexión correcta en la consola y en `GET /estado`, y cerrarlo con Ctrl+C. |
| RF-21 | **Dependencias fuera del contenedor:** las dependencias del puente (puerto serie y cliente WebSocket) se declaran como dependencias de los scripts de la PC, con versión fijada y licencia libre. La imagen del backend no necesita ninguna dependencia nueva. **Decisión por defecto (D-011):** como ningún módulo de la app del backend usa el puerto serie, la dependencia de puerto serie heredada del andamiaje se retira de las dependencias del contenedor del backend, y la lista de dependencias de los scripts pasa a ser la fuente para instalarla en la PC. | Dado el contenedor del backend reconstruido, cuando se busca la dependencia del puerto serie entre sus paquetes instalados, entonces no está, y el backend arranca y pasa la verificación E2E como antes; y dado un entorno de scripts recién creado con la lista de dependencias de los scripts, entonces el puente y sus pruebas se ejecutan. |

## 5. Requisitos no funcionales
| ID | Requisito | Métrica |
|---|---|---|
| RNF-01 | Latencia añadida por el puente en cada sentido (de la línea completa del serie a la trama enviada, y de la trama recibida a la escritura en el serie). | p95 < 20 ms y máximo < 100 ms, medida con los falsos de RF-17 a 10 mensajes/s durante 60 s. |
| RNF-02 | Ritmo sostenido sin pérdidas atribuibles al puente. | Con los falsos, 10 muestras/s durante 10 min (6000 muestras SIMULADAS): 0 perdidas, 0 duplicadas, 0 desordenadas en el WebSocket falso. La frecuencia la fija el firmware (10 Hz); el puente no la cambia. |
| RNF-03 | Tiempo de recuperación tras volver a estar disponible el otro extremo. | WebSocket: conexión y `presentar` ≤ 3 s después de que el backend vuelva (reintento cada 2 s + apertura). Serie: WebSocket abierto ≤ 2 s + 3 s (espera de reinicio) + 1 s después de que el puerto vuelva. La presentación llega al backend dentro de sus 5 s (contrato 1.0 §2). |
| RNF-04 | Cierre con Ctrl+C. | ≤ 2 s hasta terminar, código `0`, puerto serie liberado (se puede abrir con otro programa justo después). |
| RNF-05 | Estabilidad de recursos. | Memoria del proceso sin crecimiento sostenido en 10 min de reenvío a 10 Hz con los falsos (diferencia entre el minuto 1 y el 10 < 10 MB); sin colas que crezcan mientras el backend está caído (RF-09). |
| RNF-06 | Secretos y software libre (principios VI y VIII). | 0 secretos en la consola (RF-15); 100 % de dependencias con licencia libre; 0 dependencias nuevas en la imagen del backend. |
| RNF-07 | Plataforma. | Funciona en Windows 11 (puerto `COMx`), que es el equipo de laboratorio; el nombre del puerto es configurable para otros sistemas (no se verifica en otros sistemas en esta spec). |

## 6. Datos y contratos afectados
- **ESP32 ↔ backend (1.0): sin cambios.** El puente reenvía los mensajes del contrato tal cual; el backend no distingue un
  ESP32 por WiFi de uno por el puente. `presentar` no forma parte de este contrato y nunca llega al backend.
- **Transporte USB (firmware ↔ puente): contrato nuevo, sin cambios de comportamiento.** El encuadre ya implementado en la
  variante `usb` (115200 8N1, un JSON por línea terminada en `\n` en ambos sentidos, líneas `#` de depuración, mensaje
  `{"tipo":"presentar"}` del puente al ESP32, línea de arranque `# SwayScan ...`, reinicio al abrir el puerto) se documenta
  como contrato versionado **1.0** en `docs/contratos/`, transcrito del README del firmware (principio III: los contratos viven
  en `docs/contratos/`). **Decisión por defecto (D-011).** Los dos extremos (firmware ya existente y puente) lo cumplen en esta
  feature; el README del firmware pasa a enlazarlo.
- **Serial v1 (depuración, firmware `esp32code`):** sin cambios. El puente no lo habla; con ese firmware no llega la
  presentación y el backend cierra con `4003` (§7.1).
- **REST, WebSocket backend → frontend, modelo ONNX:** sin cambios.
- **PostgreSQL / MongoDB:** sin cambios; el puente no accede a bases de datos.
- **Dependencias:** las del puente, solo para scripts de la PC; la de puerto serie sale de la imagen del backend (RF-21).
- **Constitución:** sin cambios.

## 7. Casos límite y errores

### 7.1 Casos límite
- **Simulador conectado:** el backend cierra el WebSocket del puente con `4002`; el puente lo indica y reintenta cada 2 s
  (RF-11). En cuanto se para el simulador, se conecta solo.
- **Firmware que no es la variante `usb`** (p. ej. `esp32code` con CSV en kg o la variante `wifi`): no llega `presentacion`
  por el serie; el backend cierra con `4003` a los 5 s; el puente lo indica con la pista del firmware y reintenta (RF-11).
- **Puerto ocupado** (Monitor Serie, `probar_usb.py`, subida de firmware): se trata como serie no disponible; aviso y
  reintento cada 2 s (RF-12). La persona debe cerrar el otro programa.
- **Puerto inexistente:** aviso con la lista de puertos disponibles y reintento (RF-12).
- **Backend no levantado o reiniciado** (incluido `--reload`): reintento cada 2 s; las muestras que lleguen mientras tanto se
  descartan (RF-09). Una prueba activa en el backend se trata como en la 002 al perder el dispositivo.
- **Cable desenchufado durante una prueba:** el puente cierra el WebSocket (RF-12); el backend registra la desconexión como en
  la 002. Al reenchufar, el ESP32 arranca sin prueba (se reinicia) y el puente se presenta de nuevo.
- **Reinicio del ESP32 sin cerrar el puerto** (alimentación, botón EN): RF-13.
- **Muestras en tránsito tras `presentar`:** se descartan hasta la presentación (RF-05); el ESP32 detiene su prueba al recibir
  `presentar`.
- **Línea que no es JSON y no empieza por `#`:** se reenvía tal cual tras la presentación (RF-06); el backend la cuenta como
  inválida y no cierra la conexión (contrato 1.0 §6).
- **Comando demasiado largo para el ESP32 (> 511 caracteres):** el puente lo escribe; el ESP32 lo ignora y lo indica con una
  línea `#` que aparece en la consola. Los comandos del contrato 1.0 son mucho más cortos.
- **Línea del serie sin fin de línea al cerrarse el puerto:** se descarta (está incompleta).
- **Dos puentes a la vez:** el segundo no puede abrir el puerto (ocupado) o recibe `4002`; se queda reintentando.

### 7.2 Verificaciones con la placa real (las hace la persona; Claude no puede)
Requisitos previos: entorno levantado con compose, simulador parado, Monitor Serie y `probar_usb.py` cerrados, firmware
`swayscan-fw-0.2-usb` en la placa, plataforma descargada.

| ID | Qué hacer | Resultado esperado |
|---|---|---|
| V-01 | Arrancar el puente con los valores por defecto (`COM3`). | La consola muestra el puerto abierto, la línea `# SwayScan swayscan-fw-0.2-usb (contrato 1.0)`, el WebSocket abierto y `# Presentacion enviada`; ningún secreto. |
| V-02 | Consultar `GET /estado` (o el frontend). | Dispositivo conectado, origen `real`, firmware `swayscan-fw-0.2-usb`, contrato `1.0`. |
| V-03 | Pedir una tara (REST o frontend) con la plataforma vacía. | Termina en ≈ 3 s (como en `probar_usb.py`) y el estado muestra `ultimo_vacio` con 4 valores y `lecturas = 30`. |
| V-04 | Iniciar una prueba, esperar 60 s y detenerla. | El backend acepta ambos comandos; frecuencia medida por el backend entre 9.5 y 10.5 Hz (**Decisión por defecto (D-011)**: ±5 % de los 10 Hz de la constitución; en la PC se midieron 10.05 Hz); `perdidas = 0`, `invalidas = 0`. |
| V-05 | Con una prueba activa, desenchufar el USB 10 s y volver a enchufarlo. | El backend ve la desconexión; tras reenchufar, el puente reabre el puerto y el dispositivo vuelve a aparecer conectado en ≤ 6 s, sin prueba activa en el ESP32. |
| V-06 | Reiniciar el backend (`docker compose restart backend`) con el puente en marcha. | El puente muestra el cierre, reintenta y vuelve a conectar en ≤ 3 s tras arrancar el backend; V-02 vuelve a cumplirse. |
| V-07 | Pulsar el botón EN de la placa con el puente en marcha. | La consola muestra la línea de arranque, el puente reabre el WebSocket y V-02 vuelve a cumplirse. |
| V-08 | Arrancar el simulador con el puente conectado, y luego pararlo. | El simulador es rechazado con `4002` (o, si se arrancó antes, el puente recibe `4002` y lo indica); al pararlo, el puente acaba conectado. |
| V-09 | Pulsar Ctrl+C en el puente y abrir enseguida `probar_usb.py --puerto COM3`. | El puente termina en ≤ 2 s sin traza de error; `probar_usb.py` abre el puerto y pasa. |

## 8. Chequeo de constitución
| Principio | Cumple | Nota |
|---|---|---|
| 0. Propósito y dominio | ✅ | Habilita la adquisición real; no produce resultados clínicos. |
| I. Spec antes que código | ⚠️ Excepción D-011 | Spec, plan y tareas sin aprobación intermedia, autorizado por la persona solo para 004 y 005; decisiones por defecto en §9 para revisión a posteriori. |
| II. Arquitectura | ⚠️ Puente temporal | La constitución prevé el ESP32 como cliente WebSocket del backend. En la etapa 1 ese cliente es el par ESP32 + puente: el backend sigue siendo la única fuente de verdad, el firmware solo adquiere y envía crudos, la medición se inicia desde el backend (el ESP32 no transmite sin `iniciar`), y el puente no calcula ni transforma. El Serial USB está permitido para calibración y depuración; usarlo como transporte de la adquisición es temporal hasta la variante WiFi (etapa 2). Sin broker: el puente es un reenvío transparente 1:1, no una cola ni un intermediario con lógica. Un solo dispositivo. |
| III. Contratos | ✅ | ESP32↔backend 1.0 intacto. El transporte USB se documenta como contrato 1.0 en `docs/contratos/` con sus dos extremos (firmware existente y puente) en esta feature. |
| IV. Datos y persistencia | ✅ | Los mensajes llegan al backend sin modificar (RF-06, RF-07); el puente no guarda nada. Datos de prueba marcados SIMULADOS (RF-17, RF-18). |
| V. Análisis y ML | ✅ | No aplica; el puente no bloquea el tiempo real (RNF-01, RNF-02). |
| VI. Seguridad y privacidad | ⚠️ Desviación temporal (D-006) | Tráfico `ws://` sin TLS a `localhost`, como el resto del sistema mientras rija D-006 (cuando exista el proxy, la URL será configurable a `wss://`). Riesgo aceptado del ESP32 sin token: igual que antes; el backend sigue descartando muestras sin prueba activa. Sin secretos en consola (RF-15). |
| VII. Calidad y pruebas | ✅ | `pytest` sin hardware (RF-17), comprobación E2E opcional (RF-18) y verificaciones obligatorias con la placa real (§7.2) antes de medir. |
| VIII. Infraestructura | ✅ | El puente es una herramienta de la PC fuera de los contenedores (necesita el puerto serie local); no expone puertos; dependencias libres y fuera de la imagen del backend (RF-21). |
| IX. Simplicidad | ✅ | Reenvío 1:1, reintento fijo cada 2 s, configuración solo por argumentos, sin colas ni interfaz gráfica. |
| X. Flujo de git | ✅ | `feature/004-puente-usb` desde `develop`, commits `[004] …`; Claude no hace commit ni push sin pedírselo (D-011). |

## 9. Decisiones por defecto a revisar (D-011)
Tomadas por Claude con la opción más simple compatible con la constitución; la persona las revisa a posteriori y cualquiera
puede cambiarse con una enmienda.
1. **Configuración (RF-01):** solo argumentos de línea de comandos (`--puerto COM3`, `--baudios 115200`,
   `--url ws://localhost:8000/ws/dispositivo`); no lee variables de entorno ni `.env`.
2. **WebSocket atado al serie (RF-02, RF-12):** el WebSocket solo está abierto con el puerto abierto; si cae el serie, se
   cierra el WebSocket para que el backend vea la desconexión.
3. **Espera de reinicio (RF-03):** hasta la línea `# SwayScan` o 3 s como máximo; si no llega, se continúa.
4. **Sin plazo propio para la presentación (RF-05):** se descarta lo previo a la `presentacion`; si no llega, cierra el
   backend con `4003` y se reconecta.
5. **Tramas del backend no reenviables (RF-07):** binarias o con salto de línea interno se descartan y se cuentan; no se
   comprueba la longitud.
6. **Líneas `#` (RF-08):** se muestran siempre en la consola, sin opción para ocultarlas.
7. **Reintentos (RF-11, RF-12):** intervalo fijo de 2 s en ambos lados, sin límite y sin espera creciente, también tras
   `4001`.
8. **Reinicio del ESP32 detectado por la línea `# SwayScan` (RF-13):** cierra y reabre el WebSocket.
9. **Consola (RF-14):** eventos, líneas `#`, comandos y respuestas; las muestras no se muestran una a una; resumen cada 10 s.
10. **Ctrl+C (RF-16):** no se envía ningún comando extra al ESP32 al cerrar.
11. **Comprobación E2E opcional (RF-18):** dentro de la vía única de verificación (D-008), solo si se pide, `OMITIDA` con otro
    dispositivo conectado.
12. **Dependencias (RF-21):** las del puente se declaran para los scripts de la PC; la de puerto serie heredada del andamiaje
    se retira de la imagen del backend (ningún módulo del backend la usa).
13. **Contrato del transporte USB (§6):** se documenta como contrato 1.0 en `docs/contratos/`, transcrito sin cambios del
    README del firmware.
14. **Criterio de frecuencia con la placa (V-04):** 9.5–10.5 Hz (±5 % de 10 Hz) en una prueba de 60 s, con 0 pérdidas.
15. **Umbrales no funcionales (RNF-01..RNF-05):** latencia p95 < 20 ms (máx. < 100 ms), 10 min sin pérdidas, recuperación
    ≤ 3 s (WebSocket) y ≤ 6 s (serie), cierre ≤ 2 s, memoria < 10 MB de crecimiento en 10 min, medidos con los falsos.
