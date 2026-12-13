# Spec 002 — Adquisición y control de pruebas (ESP32 ↔ backend, simulador y verificación automática)

- **Estado:** Aprobada (enmienda 003 aprobada 2026-12-12; implementación de la enmienda pendiente)
- **Fecha:** 2026-12-12
- **Solicitud original:** [solicitud.md](solicitud.md)

> **Enmienda 2026-12-12 (D-009):** aplicada la enmienda [`../003-calibracion-malla/enmienda-002.md`](../003-calibracion-malla/enmienda-002.md)
> (constitución v1.1, principio II). Cambios: las muestras llevan **lecturas crudas del HX711** (enteros con signo de
> 24 bits, una conversión por muestra, sin tara, factor ni promedio) en lugar de kg con 3 decimales; la presentación ya
> **no lleva calibración**; `tarar` devuelve el **vacío medido** (`vacio_crudo` por celda y `lecturas`) y el dispositivo no
> guarda ni aplica la tara; la **calibración del registro la asigna el backend** (`SIMULADO` / `sin_calibracion`); el
> contrato ESP32↔backend **se mantiene en 1.0**, redefinido antes de su integración. Afecta a §1, §2, RF-02, RF-04, RF-06,
> RF-14, RF-15, RF-18, RF-26, RF-29, RF-30, RF-35, RNF-13, §6, §8 y §9 (fila 22). La implementación ya hecha (T01–T30)
> requiere tareas de enmienda.

## 1. Objetivo
Definir y poner en marcha el canal entre la plataforma (ESP32) y el backend: un **contrato ESP32↔backend v1** por
WebSocket con muestras con las **lecturas crudas** de los 4 canales a 10 Hz (la conversión a kg es de la 003) y comandos `iniciar`/`detener`/`tarar`, el control de una prueba
desde REST (iniciar, detener, tarar, consultar estado), el **registro mínimo de la prueba en PostgreSQL** con su UUID y la
convención de migraciones. Como el firmware real llega en la 006, el contrato lo cumple un **simulador** con datos
marcados como SIMULADOS, y todo se comprueba con una **verificación automática de extremo a extremo** sobre Docker que
Claude puede ejecutar con un único comando autorizado. Va dirigida a la persona que desarrolla la tesis y prepara las
specs 003–006.

## 2. Alcance
- **Incluye:**
  - Contrato **ESP32↔backend v1.0** (nuevo, en `docs/contratos/`): tipos de mensaje, campos, significado, reglas de
    secuencia y ejemplos (marcados SIMULADOS). Define **qué** contiene cada mensaje, no cómo lo implementa el firmware.
  - Punto de conexión WebSocket del backend para el dispositivo (distinto del WebSocket hacia el frontend).
  - Ampliación del contrato **REST v1 → v1.1** (cambio menor, aditivo): iniciar prueba, detener prueba, tarar y
    consultar estado.
  - Estado de prueba activa en el backend: **una sola a la vez** (un solo dispositivo, principio II), con detención
    automática al cumplirse la duración.
  - Recepción, validación y conteo de muestras durante la prueba; **descarte** de las recibidas sin prueba activa
    (mitigación del riesgo aceptado, principio VI).
  - Primera tabla de PostgreSQL: **registro de la prueba** con UUID creado al iniciar (D-006), condición, duración,
    calibración usada, versión de firmware y marca SIMULADO.
  - Herramienta y convención de **migraciones** de PostgreSQL: reproducibles y aplicadas al levantar el entorno
    (la herramienta concreta la elige el plan y se registra como decisión).
  - **Simulador del ESP32** que cumple el contrato, sin hardware, con datos marcados SIMULADOS y modos de fallo; se
    ejecuta desde el host o como servicio opcional de compose.
  - **Verificación automática de extremo a extremo** con Docker, en un único comando: comprobaciones automatizables
    de T16 de la 001 + flujo de esta spec con el simulador. Es el cliente REST de esta spec.
  - Pruebas `pytest` de la lógica de dominio nueva (validación de mensajes, máquina de estados de la prueba, conteo).
  - Documentación breve (README o equivalente): cómo lanzar el simulador y la verificación.
- **No incluye:**
  - **Interfaz en el frontend:** la UI de control (Iniciar/Detener, estado) llega en la 004.
  - Cálculo de COP (003), plotter y WebSocket backend → frontend con muestras (004), guardado de series en MongoDB (005),
    firmware real / WiFiManager (006), login y roles (D-006), proxy TLS (D-006).
  - Pacientes y evaluaciones (spec de evaluaciones/pacientes): el registro de prueba no se asocia todavía a ellos.
  - Validación de rangos físicos de las lecturas (no hay umbrales medidos; queda para cuando existan datos).
  - Calibración, conversión de crudos a kg y gestión de calibraciones (spec 003); el dispositivo no aplica factores ni
    tara. No se modifica ningún factor de calibración del firmware.
  - Cambios en el contrato Serial v1 (sigue siendo solo para depuración).

## 3. Escenarios de uso
1. Como desarrolladora, quiero arrancar el simulador y ver en el estado del backend que hay un dispositivo conectado
   (y que es SIMULADO), para trabajar sin la plataforma física.
2. Como desarrolladora, quiero iniciar una prueba por REST indicando su condición y duración y obtener el UUID, para
   que las specs 004/005 puedan colgar de él la gráfica y la serie.
3. Como desarrolladora, quiero que la prueba termine sola al cumplir su duración, o detenerla antes, y obtener un
   resumen (muestras recibidas, descartadas y frecuencia medida), para saber si la adquisición fue correcta.
4. Como desarrolladora, quiero que las muestras que lleguen sin prueba activa se descarten, para que nunca se mezclen
   datos no solicitados con una prueba.
5. Como desarrolladora, quiero pedir una tara a la plataforma por REST y obtener el vacío medido de cada celda, para
   que el backend tenga el cero antes de medir.
6. Como desarrolladora, quiero que Claude ejecute un único comando que levante el entorno y compruebe salud, caída y
   recuperación de las bases y el flujo completo con el simulador, para no repetir T16 a mano en cada cambio.
7. Como tribunal/revisor, quiero que cualquier prueba hecha con el simulador quede marcada como SIMULADA en la base de
   datos, para que nunca se confunda con una medición experimental.

## 4. Requisitos funcionales

### 4.1 Contrato ESP32 ↔ backend v1.0
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-01 | Existe el contrato **ESP32↔backend v1.0** versionado en `docs/contratos/`, con: tipos de mensaje en cada sentido, campos obligatorios y su significado (unidades incluidas), orden de los mensajes, respuesta ante errores, política de versiones y ejemplos marcados *SIMULADOS*. Todo mensaje lleva un campo que identifica su tipo. | Dado el repositorio, cuando se abre `docs/contratos/`, entonces existe el documento con versión 1.0 y fecha, y cada mensaje que envían el backend y el simulador aparece descrito en él con todos sus campos. |
| RF-02 | **Presentación:** al conectarse, el primer mensaje del dispositivo informa: versión del contrato que habla, versión del firmware (o del simulador) y **origen de los datos** (`real` / `simulado`). **No** informa calibración: el dispositivo no calibra (la calibración la asigna el backend, RF-26). El backend no considera "conectado" a un dispositivo hasta recibirla. | Dado el backend en marcha, cuando el simulador se conecta y envía su presentación, entonces el estado (RF-14) muestra el dispositivo conectado con su versión de firmware y origen `simulado`; y si se conecta sin presentarse, entonces el estado no lo muestra conectado. |
| RF-03 | Si la versión mayor del contrato declarada en la presentación no es compatible, el backend rechaza la conexión indicando el motivo. | Dado un dispositivo que declara una versión mayor distinta de 1, cuando se presenta, entonces el backend cierra la conexión con un motivo legible y el estado sigue sin dispositivo conectado. |
| RF-04 | **Muestra:** cada muestra contiene: identificador de la prueba a la que pertenece (el UUID recibido en `iniciar`), **número de secuencia** creciente dentro de la prueba, **tiempo del dispositivo** en milisegundos, las **4 lecturas crudas del HX711** identificadas por celda (C1..C4, con la numeración del montaje `C3 C2 / C4 C1`), como **enteros con signo de 24 bits** (−8 388 608 … 8 388 607), **una conversión del HX711 por muestra, sin promediar, sin tara ni factor aplicados**, y la marca de origen (`real`/`simulado`). **No incluye el total**. | Dado el contrato, cuando se revisa el mensaje de muestra, entonces están todos esos campos con unidad y significado y no hay campo de total; y dado el simulador en una prueba, cuando envía muestras, entonces cada una incluye las 4 lecturas como enteros dentro del rango de 24 bits con signo. |
| RF-05 | **Comandos** backend → dispositivo: `iniciar` (con el UUID de la prueba), `detener` (con el UUID de la prueba) y `tarar`. Cada comando lleva un identificador para correlacionar la respuesta. La duración la controla el backend; el dispositivo no necesita conocerla. | Dado el contrato, cuando se revisan los comandos, entonces los tres están definidos con sus campos; y cuando el backend envía uno, entonces lleva identificador. |
| RF-06 | **Respuesta a comando:** el dispositivo responde a cada comando indicando el identificador del comando y el resultado (`aceptado` / `rechazado` y motivo; para `tarar`, además, cuándo ha terminado). Para `tarar`, la respuesta de terminado incluye el **vacío medido**: la media de las lecturas crudas de cada celda (C1..C4, en cuentas) y el número de lecturas promediadas (ver RF-15); una respuesta de terminado sin esos datos se trata como rechazada. Si no llega respuesta en el tiempo de RNF-04, el backend trata el comando como fallido. | Dado el simulador conectado, cuando el backend le envía `iniciar`, entonces recibe una respuesta con el mismo identificador; y dado el simulador conectado sin prueba, cuando el backend le envía `tarar`, entonces la respuesta de terminado incluye el vacío de las 4 celdas y un número de lecturas ≥ 1; y dado el simulador en modo "no responde", cuando se envía un comando, entonces el backend lo da por fallido tras el tiempo límite y lo informa en la respuesta REST. |
| RF-07 | **Transmisión solo con prueba activa:** el dispositivo solo envía muestras entre un `iniciar` aceptado y el `detener` correspondiente. Al (re)conectarse, el dispositivo arranca **sin prueba** y no reanuda una anterior. | Dado el simulador conectado sin prueba, cuando pasan 5 s, entonces el backend no ha recibido muestras; y dado que el simulador se reconecta tras cortarse a mitad de prueba, entonces no envía muestras hasta un nuevo `iniciar`. |

### 4.2 Control de la prueba (REST v1.1)
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-08 | **Iniciar prueba:** la petición incluye, obligatoriamente, la **condición** (1–4 según el protocolo de la constitución §0) y la **duración `n` en segundos**. Crea el registro de la prueba en PostgreSQL (UUID generado por PostgreSQL, principio IV), envía `iniciar` al dispositivo con ese UUID y devuelve el UUID y el estado de la prueba. Una petición sin condición válida o sin duración válida (número positivo de segundos) se rechaza sin crear registro. | Dado el simulador conectado y sin prueba activa, cuando se llama a iniciar con condición y duración válidas, entonces la respuesta contiene un UUID, existe en PostgreSQL un registro con ese UUID en estado `activa` con la condición y duración enviadas, y el simulador recibe `iniciar` con el mismo UUID y empieza a enviar muestras; y cuando falta la condición o la duración, o son inválidas, entonces la respuesta es un error de validación y no se crea registro. |
| RF-09 | Solo puede haber **una prueba activa**. Iniciar con una prueba ya activa se rechaza sin crear registro. Con peticiones simultáneas, exactamente una tiene éxito. | Dado una prueba activa, cuando se llama a iniciar, entonces la respuesta es un error de conflicto que identifica la prueba activa y el número de registros en PostgreSQL no cambia; y cuando se lanzan dos peticiones de iniciar a la vez, entonces exactamente una devuelve UUID. |
| RF-10 | **Iniciar sin dispositivo conectado** falla con un error claro y no crea registro. | Dado ningún dispositivo conectado, cuando se llama a iniciar, entonces la respuesta es un error "dispositivo no conectado" y no se crea registro. |
| RF-11 | **Iniciar con PostgreSQL no disponible** falla con un error de servicio no disponible, sin enviar `iniciar` al dispositivo. Si el dispositivo **rechaza `iniciar` o no responde** (RF-06), la prueba no queda activa y su registro **se conserva con estado `fallida`** (trazabilidad). | Dado PostgreSQL detenido, cuando se llama a iniciar, entonces la respuesta es un error de servicio no disponible y el simulador no recibe ningún comando; y dado el simulador en modo "rechaza iniciar" (o "no responde"), cuando se llama a iniciar, entonces la respuesta es error, el estado muestra que no hay prueba activa y en PostgreSQL existe el registro con estado `fallida`. |
| RF-12 | **Detener prueba:** envía `detener` al dispositivo, deja de aceptar muestras para esa prueba, cierra el registro (hora de fin, estado `detenida`, contadores de RF-19) y devuelve un resumen. Detener sin prueba activa, o con un UUID que no es el activo, devuelve un error claro sin efectos. | Dado una prueba activa antes de cumplir su duración, cuando se llama a detener, entonces el simulador recibe `detener`, la respuesta incluye los contadores, el registro queda con hora de fin y estado `detenida` y el estado muestra que no hay prueba activa; y dado que no hay prueba activa, cuando se llama a detener, entonces devuelve error y nada cambia. |
| RF-13 | **Detención automática por duración:** el backend detiene sola la prueba al cumplirse `n` s desde su inicio, con el mismo efecto que RF-12 pero con estado final `completada`. | Dado una prueba iniciada con `n` = 3 s, cuando pasan 3 s sin llamar a detener, entonces el simulador recibe `detener`, el registro queda `completada` con hora de fin y contadores, y el estado muestra que no hay prueba activa. |
| RF-14 | **Consultar estado:** devuelve (a) dispositivo: conectado sí/no, versión de firmware, origen (`real`/`simulado`), desde cuándo, hora de la última tara y **vacío de la última tara** (cuentas por celda) — la calibración vigente se añade al estado en la 003; (b) prueba activa: sí/no y, si sí, UUID, condición, duración, hora de inicio, **número de muestras recibidas, número de descartadas y frecuencia medida** (RF-19); (c) contador de muestras descartadas por llegar sin prueba activa (RF-17). | Dado el simulador conectado con una prueba activa, cuando se consulta el estado, entonces muestra ambos bloques con origen `simulado` y contadores crecientes en consultas sucesivas; y dado ningún dispositivo, entonces indica no conectado y sin prueba. |
| RF-15 | **Tarar por REST:** el backend envía `tarar` para que el dispositivo mida el **vacío** (la plataforma descargada) y recibe las medias crudas por celda y el número de lecturas (RF-06); el dispositivo **no** guarda ni resta ese valor. Devuelve el resultado (terminada, rechazada o sin respuesta) y, si terminó, el vacío y el número de lecturas. **No se permite con prueba activa** (se rechaza sin enviar el comando) ni sin dispositivo conectado. El backend **registra la hora y el vacío de la última tara** terminada (en memoria en la 002; persistido como *cero* en la 003) y los expone en el estado (RF-14). | Dado el simulador conectado sin prueba, cuando se pide tarar, entonces el simulador recibe `tarar`, responde, la respuesta REST indica terminada con el vacío de C1..C4 y el número de lecturas, y el estado muestra la hora y el vacío de la última tara; y dado una prueba activa, cuando se pide tarar, entonces la respuesta es un error de conflicto y el simulador no recibe `tarar`. |
| RF-16 | El contrato **REST pasa a v1.1** en `docs/contratos/rest-v1.md`: documenta los nuevos recursos (cuerpos, códigos de error y ejemplos) y añade la entrada en "Cambios". `GET /health` no cambia. Los nuevos recursos son públicos mientras rija D-006. | Dado el contrato, cuando se revisa, entonces la cabecera indica versión 1.1, cada recurso nuevo tiene ejemplos de éxito y de cada error de RF-08..RF-12 y RF-15, y `GET /health` es idéntico a v1.0. |

### 4.3 Recepción de muestras
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-17 | **Descarte sin prueba activa:** toda muestra recibida sin prueba activa, o con un UUID distinto del de la prueba activa, se descarta, no cuenta para ninguna prueba y suma al contador de descartadas sin prueba (RF-14). Se registra en el log de forma agregada, no una línea por muestra. | Dado el simulador en modo "envía sin prueba", cuando envía 20 muestras, entonces el contador de descartadas sin prueba aumenta en 20, no existe ni se modifica ningún registro de prueba y el log no contiene 20 líneas individuales. |
| RF-18 | **Validación estructural:** una muestra con campos ausentes, valores no numéricos o no finitos, número de canales distinto de 4, valores que **no sean enteros** o estén **fuera del rango de 24 bits con signo** (−8 388 608 … 8 388 607; es el tipo de dato del HX711, no un rango físico) o marca de origen distinta de la declarada en la presentación se descarta como **inválida** y se cuenta; la conexión no se cierra y el backend no se cae. **No se validan rangos físicos** (capacidad, saturación): no hay umbrales medidos y no se inventan; la marca de saturación es de la 003. | Dado una prueba activa y el simulador en modo "muestras inválidas", cuando envía una mezcla de válidas e inválidas, entonces los contadores de válidas e inválidas coinciden con lo enviado y la conexión sigue abierta; una muestra con un valor decimal (p. ej. `1.5`) o con 8 388 608 se cuenta como inválida; y un entero negativo dentro del rango se cuenta como válido. |
| RF-19 | **Conteo y continuidad por prueba:** durante la prueba se cuentan muestras **recibidas**, **válidas**, **descartadas** (con su motivo: inválidas, fuera de orden, duplicadas), **perdidas** (huecos en la secuencia) y se calcula la **frecuencia medida** a partir de la hora de recepción. Las muestras **fuera de orden o duplicadas se descartan** y se cuentan. | Dado el simulador en modo "salta secuencia" que omite 3 números de secuencia, cuando termina la prueba, entonces el resumen indica 3 perdidas; y dado el modo "duplica" o "desordena", entonces esas muestras aparecen como descartadas con su motivo y no cuentan como válidas. |
| RF-20 | **Hora de recepción:** el backend asocia a cada muestra su propia hora de recepción, además del tiempo del dispositivo; en esta spec se usa para la frecuencia medida y queda disponible para la 005. | Dado una prueba activa, cuando se reciben muestras, entonces la frecuencia medida en el estado se calcula a partir de las horas de recepción; y el contrato documenta que el tiempo del dispositivo y la hora de recepción son magnitudes distintas. |
| RF-21 | En esta spec las muestras **no se guardan ni se reenvían**: solo se validan y cuentan; lo único que se expone de ellas son los contadores y la frecuencia medida (RF-14). El WebSocket hacia el frontend (`/ws/stream`) no cambia. | Dado una prueba completa, cuando se inspeccionan MongoDB y el WebSocket del frontend, entonces no hay series guardadas ni muestras reenviadas. |
| RF-22 | **PostgreSQL caída con prueba activa:** la recepción y el conteo de muestras continúan (la prueba ya tiene registro). | Dado una prueba activa, cuando se detiene PostgreSQL, entonces los contadores de la prueba siguen creciendo en el estado. |

### 4.4 Desconexión y reinicio
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-23 | **Desconexión del dispositivo a mitad de prueba:** el backend la detecta (RNF-05) y la prueba termina **de inmediato como `interrumpida`**, sin margen de reconexión, con hora de fin y contadores. | Dado una prueba activa, cuando el simulador corta la conexión (modo "desconecta"), entonces en ≤ 5 s el estado muestra dispositivo no conectado y sin prueba activa, y el registro queda `interrumpida`; y si el simulador se reconecta, la prueba no se reanuda. |
| RF-24 | **Reinicio del backend con prueba activa:** al arrancar, toda prueba que figure como `activa` en PostgreSQL se cierra como `interrumpida`; tras el reinicio no hay prueba activa. | Dado una prueba activa, cuando se reinicia el contenedor del backend, entonces el registro queda `interrumpida`, el estado muestra que no hay prueba activa y las muestras que siga enviando el dispositivo con ese UUID se descartan (RF-17). |
| RF-25 | **Un solo dispositivo:** si llega una segunda conexión de dispositivo con otra ya activa, **se rechaza la nueva** indicando el motivo y se mantiene la existente. | Dado el simulador conectado, cuando se conecta un segundo simulador, entonces el segundo recibe un rechazo con motivo, el estado sigue mostrando el primero y una prueba activa del primero no se ve afectada. |

### 4.5 PostgreSQL y migraciones
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-26 | **Registro de la prueba**, creado al iniciar, con: UUID (generado por PostgreSQL), **condición** (1–4), **duración configurada** (s), hora de inicio, hora de fin, estado (`activa` / `completada` / `detenida` / `interrumpida` / `fallida`), **calibración usada** (la asigna el **backend**, no viene del dispositivo: en la 002, `SIMULADO` si el origen es `simulado` y `sin_calibracion` si es `real`; la 003 la sustituye por la referencia a la calibración vigente y añade la referencia al cero), **versión de firmware**, versión del contrato del dispositivo, **origen de datos** (`real`/`simulado`) y contadores finales (RF-19). Las referencias a evaluación y paciente se añaden en su spec. | Dado una prueba iniciada y terminada, cuando se consulta PostgreSQL, entonces existe un registro con todos esos campos rellenos y coherentes con el estado y el resumen REST. |
| RF-27 | **Marca SIMULADO persistente:** si el dispositivo se presentó con origen `simulado`, el registro de la prueba queda marcado como simulado de forma permanente, y esa marca aparece en las respuestas REST de iniciar, detener y estado. | Dado el simulador, cuando se inicia y detiene una prueba, entonces el registro y las tres respuestas REST indican origen `simulado`; y no existe operación de esta spec que cambie el origen de un registro. |
| RF-28 | **Migraciones:** el esquema de PostgreSQL se define con migraciones versionadas en el repositorio, ordenadas, que se aplican **automáticamente al levantar el entorno** antes de que el backend atienda peticiones; aplicarlas de nuevo no cambia nada; funcionan sobre un volumen creado por la 001 y sobre uno vacío; existe un comando documentado para aplicarlas sin contenedores (RF-15 de la 001). Si una migración falla, el backend no queda atendiendo con un esquema incompleto y el log indica el fallo sin secretos. La herramienta concreta la elige el plan y se registra como decisión (D-008). | Dado un volumen vacío y otro con datos de la 001, cuando se levanta el entorno, entonces la tabla de pruebas existe en ambos; y cuando se reinicia el entorno, entonces no se reaplica ninguna migración; y dado una migración rota a propósito (en una rama de prueba), entonces el backend no atiende y el log nombra la migración. |

### 4.6 Simulador del ESP32
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-29 | El simulador **cumple el contrato v1.0**: se presenta con origen `simulado` y una versión de firmware que lo identifica como simulador, responde a los tres comandos (a `tarar`, con un vacío SIMULADO), y envía muestras con crudos enteros a 10 Hz solo con prueba activa (RF-07). | Dado el entorno levantado, cuando se ejecuta el simulador, entonces se presenta y el estado lo muestra como `simulado`; y en un ciclo iniciar/detener envía muestras solo entre ambos. |
| RF-30 | **Datos marcados SIMULADOS:** cada mensaje de presentación y de muestra lleva la marca de origen `simulado`; la forma de la señal es configurable, se documenta como SIMULADA y no se presenta como representativa de una persona real ni se deriva de mediciones. La señal se genera en kg SIMULADOS y se transforma a cuentas con un cero y una sensibilidad por celda SIMULADOS (con signos distintos entre celdas), documentados; la 003 amplía esta mecánica (pérdida dependiente de la posición, pesa virtual). | Dado el simulador, cuando se inspeccionan sus mensajes, entonces todos llevan origen `simulado`; y la documentación del simulador lo indica explícitamente. |
| RF-31 | **Modos de fallo** para la verificación: enviar muestras sin prueba, enviar muestras inválidas, saltar números de secuencia, duplicar o desordenar muestras, desconectarse a mitad de prueba, emitir a una frecuencia distinta de 10 Hz, rechazar o no responder a un comando, presentar una versión de contrato incompatible. | Dado cada modo, cuando se ejecuta contra el backend, entonces se produce el comportamiento de RF-03, RF-06, RF-11, RF-17..RF-19, RF-23 y RNF-01 correspondiente. |
| RF-32 | El simulador funciona **sin hardware**, con la dirección del backend configurable, y se puede ejecutar **desde el host** o como **servicio opcional de compose** que solo se levanta si se pide expresamente (no arranca con el comando normal del entorno). No forma parte de la imagen del backend. | Dado un host sin ESP32, cuando se ejecuta el simulador desde el host apuntando al backend publicado, entonces se conecta y cumple RF-29; cuando se levanta el entorno con el comando normal, entonces el simulador no arranca; y cuando se pide su servicio opcional, entonces arranca y se conecta. |

### 4.7 Verificación automática de extremo a extremo
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-33 | Existe **un único comando** que ejecuta toda la verificación con Docker, sin interacción, sin depender de `curl`, y termina con una tabla PASA/FALLA por comprobación (con el requisito que cubre) y código de salida 0 solo si todas pasan. Es el comando que la persona autoriza para Claude (p. ej. `python scripts/verificar_entorno.py`) y actúa como cliente REST de esta spec. | Dado el entorno con `.env` válido, cuando se ejecuta el comando, entonces imprime una fila por comprobación y devuelve 0 si todas pasan y distinto de 0 si alguna falla. |
| RF-34 | **Cubre las comprobaciones automatizables de T16 de la 001:** configuración válida (RF-02); variable obligatoria ausente nombrada sin secretos, usando un archivo de entorno temporal sin tocar `.env` (RF-04); tiempo hasta salud `ok` ≤ 120 s (RNF-01/RF-11 de la 001); salud < 1 s (RNF-02); PostgreSQL y MongoDB sin puertos publicados (RF-05); backend y frontend publicados solo en `127.0.0.1` (RNF-08, parte local); caída y recuperación de **cada** base por separado sin reiniciar el backend, con respuesta ≤ 3 s (RF-07, RF-08, RNF-03); ambas caídas a la vez ≤ 3 s; frontend servido (RF-09, sin revisar la consola); persistencia de un dato de prueba entre `down`/`up` sin `-v`, limpiándolo después (RF-12); ausencia de los valores secretos en logs y en la salida de salud (RNF-06); arranque sin Serial (RF-14). | Dado el comando de RF-33, cuando termina, entonces la tabla contiene una fila por cada una de esas comprobaciones. Quedan **manuales**: consola del navegador e indicación visual (RF-09/RF-10 de la 001), recarga en caliente, acceso desde otra máquina (RNF-08 remoto), clon limpio + README (RF-13) y Linux (RNF-07). |
| RF-35 | **Cubre el flujo de esta spec con el simulador:** migraciones aplicadas (RF-28); conexión y presentación (RF-02); versión incompatible (RF-03); iniciar → UUID y registro con condición, duración, `calibracion = SIMULADO` asignada por el backend y marca SIMULADO (RF-08, RF-26, RF-27); el estado del dispositivo no incluye calibración (RF-02, RF-14); validación de la petición de iniciar (RF-08); recepción de muestras y frecuencia medida (RNF-01); segundo iniciar rechazado y concurrencia (RF-09); iniciar sin dispositivo (RF-10); iniciar con PostgreSQL caída y con `iniciar` rechazado → `fallida` (RF-11); detener → `detenida` (RF-12); fin por duración → `completada` (RF-13); tarar sin prueba → vacío y número de lecturas devueltos y expuestos en el estado, y rechazo con prueba activa (RF-06, RF-15); descarte sin prueba (RF-17); inválidas (incluidas con valor decimal y fuera del rango de 24 bits), perdidas, duplicadas y fuera de orden (RF-18, RF-19); muestras con PostgreSQL caída (RF-22); desconexión → `interrumpida` (RF-23); reinicio del backend (RF-24); segunda conexión rechazada (RF-25); comando sin respuesta (RF-06); tiempos de RNF-03..RNF-05. | Dado el comando de RF-33, cuando termina, entonces la tabla contiene una fila por cada una de esas comprobaciones. |
| RF-36 | **Seguridad de la verificación:** nunca imprime contraseñas ni otros valores de `.env` (al buscarlos en logs informa solo "encontrado / no encontrado"); no modifica `.env` ni archivos versionados; no borra volúmenes (`down -v`) ni datos ajenos a la verificación. | Dado una ejecución completa, cuando se busca en su salida el valor de `POSTGRES_PASSWORD` y `MONGO_PASSWORD`, entonces hay 0 coincidencias; y `git status` y el contenido de `.env` no cambian. |
| RF-37 | **Estado al terminar:** la verificación deja el entorno **levantado y sano** (salud `ok`, ambas bases disponibles, el simulador opcional detenido) y **borra los registros de prueba SIMULADOS que ella misma creó**, sin tocar ningún otro registro. | Dado una ejecución completa (pase o falle), cuando termina, entonces `GET /health` devuelve `ok`, el número de registros de prueba en PostgreSQL es el mismo que antes de ejecutarla y los registros que existían antes siguen intactos. |
| RF-38 | La documentación explica cómo lanzar el simulador (host y servicio opcional) y la verificación, qué comprueba cada fila y qué queda manual. | Dado una persona sin contexto, cuando sigue la documentación, entonces ejecuta la verificación y obtiene la tabla. |

## 5. Requisitos no funcionales
| ID | Requisito | Métrica |
|---|---|---|
| RNF-01 | Frecuencia de muestreo del contrato (principio II, D-004). | El simulador emite a 10 Hz nominales. El backend **mide e informa** la frecuencia en el estado y en el resumen; una frecuencia distinta de 10 Hz no provoca descarte de muestras ni cambia el estado de la prueba. Con el simulador en modo normal en una prueba de ≥ 10 s, la frecuencia medida informada coincide con la emitida (comprobado por la verificación). |
| RNF-02 | Respuesta de los recursos REST de estado, iniciar y detener (entorno local, dispositivo que responde con normalidad). | < 1 s. Si el dispositivo no responde, la respuesta llega al vencer la espera de RNF-04. |
| RNF-03 | Latencia de comando: desde la petición REST hasta que el dispositivo recibe `iniciar`/`detener`. | ≤ 500 ms en local. Tras la respuesta de detener, 0 muestras de esa prueba se cuentan. |
| RNF-04 | Tiempo máximo de espera de la confirmación de un comando antes de darlo por fallido (RF-06). | ≤ 2 s para `iniciar` y `detener`; ≤ 5 s para `tarar`. |
| RNF-05 | Detección de la desconexión del dispositivo (incluida una caída de red sin cierre limpio). | ≤ 5 s desde el corte hasta que el estado muestra no conectado. |
| RNF-06 | La recepción de muestras no bloquea al backend. | Con el simulador enviando a 10 Hz, `GET /health` y el estado siguen respondiendo < 1 s. |
| RNF-07 | Ningún secreto en logs, en mensajes del contrato, en respuestas REST ni en la salida de la verificación. | 0 coincidencias de los valores de `.env` (comprobado por RF-34/RF-36). |
| RNF-08 | Log de descartes e inválidas acotado. | Resumen agregado periódico; nunca una línea por muestra descartada. |
| RNF-09 | Duración de la verificación completa (imágenes ya construidas). | ≤ 10 min. |
| RNF-10 | El arranque con migraciones sigue cumpliendo RNF-01 de la 001. | ≤ 120 s hasta salud `ok` con la tabla de pruebas creada. |
| RNF-11 | Pruebas de dominio (principio VII). | Validación de mensajes, máquina de estados de la prueba (iniciar/detener/completar/fallar/conflicto/desconexión/reinicio), descarte y conteo cubiertos por `pytest` sin Docker ni hardware. |
| RNF-12 | Solo software libre/gratuito (principio VIII). | 100 % de dependencias nuevas (migraciones, cliente WebSocket del simulador) con licencia libre. |
| RNF-13 | Unidades y precisión de las lecturas. | Lecturas crudas: enteros con signo de 24 bits por celda (−8 388 608 … 8 388 607), una conversión del HX711 por muestra. La conversión a kg (3 decimales) es de la 003. El Serial v1 (depuración) no cambia. |

## 6. Datos y contratos afectados
- **Serial ESP32 → backend (v1):** sin cambios; sigue solo para depuración y calibración.
- **ESP32 ↔ backend (WebSocket): nuevo, v1.0.** Mensajes de presentación, muestra y respuesta a comando
  (dispositivo → backend) y comandos `iniciar`, `detener`, `tarar` (backend → dispositivo). Extremos en esta spec:
  backend y **simulador**. El firmware real lo cumplirá en la 006 (ver §8, principio III).
  - **ESP32↔backend v1.0 redefinido antes de su integración** (enmienda 003, D-009): `celdas_kg` → lecturas crudas
    enteras de 24 bits, la presentación pierde la calibración y `tarar` devuelve `vacio_crudo` y `lecturas`. Se mantiene
    la versión 1.0 porque ningún firmware ni rama integrada lo usaba.
  - **REST v1.1** (tampoco integrado) se ajusta en la misma enmienda: tarar devuelve el vacío; el estado sustituye la
    calibración del dispositivo por el vacío de la última tara; el registro de prueba mantiene la calibración (asignada
    por el backend).
  - Nota: el firmware actual envía kg y total cada **200 ms (5 Hz)** (`INTERVALO_MS = 200`); la 006 debe enviar crudos a
    10 Hz según el contrato.
  - **Dependencia para la 006 / spec del proxy (no bloquea la 002):** el backend publica su puerto solo en `127.0.0.1`
    (RNF-08 de la 001, D-006). Basta para el simulador, pero un ESP32 real por WiFi no podrá conectarse; se resuelve en
    la 006 o en la spec del proxy.
- **WebSocket backend → frontend (`/ws/stream`):** sin cambios (004).
- **REST: cambia, v1.0 → v1.1** (aditivo): iniciar, detener, tarar y estado. `GET /health` sin cambios. El cliente en
  esta spec es la verificación automática; el frontend lo consumirá en la 004.
- **Modelo ONNX:** sin cambios.
- **PostgreSQL:** primera tabla de dominio (registro de la prueba) y primeras migraciones. Hace falta registrar la
  herramienta en **D-008** (lo propone el plan; D-007 lo dejó pendiente).
- **MongoDB:** sin cambios (005). Las series se referenciarán por el UUID de esta spec; `paciente_id` y
  `evaluacion_id` llegan con la spec de evaluaciones/pacientes.

## 7. Casos límite y errores
- **Sin dispositivo:** iniciar y tarar fallan sin efectos (RF-10, RF-15); el estado lo indica.
- **Petición de iniciar sin condición o duración válidas:** error de validación, sin registro (RF-08).
- **Prueba ya activa / peticiones simultáneas:** conflicto; solo una gana (RF-09).
- **PostgreSQL caída al iniciar:** error, ningún comando enviado (RF-11). **Caída durante la prueba:** las muestras se
  siguen aceptando y contando (RF-22). **Caída al detener o al completar:** el dispositivo se detiene igualmente; si el
  registro no puede cerrarse, la respuesta lo indica y al reiniciar el backend la prueba se cierra como `interrumpida` (RF-24).
- **MongoDB caída:** no afecta a esta spec (no se guardan series).
- **El dispositivo rechaza o no responde a `iniciar`:** registro `fallida` (RF-11). A `detener`: la prueba se cierra
  igualmente en el backend y las muestras posteriores se descartan (RF-17).
- **Tarar con prueba activa:** rechazado, sin enviar el comando (RF-15).
- **Desconexión a mitad de prueba:** `interrumpida` de inmediato (RF-23). **Reconexión:** el dispositivo empieza sin
  prueba (RF-07); muestras con el UUID antiguo se descartan (RF-17).
- **Muestras en vuelo tras detener o completar:** se descartan como sin prueba activa.
- **Muestras inválidas, perdidas, duplicadas o fuera de orden:** inválidas, duplicadas y fuera de orden se descartan
  y cuentan; las perdidas se cuentan (RF-18, RF-19).
- **Valores atípicos** (negativos, cercanos a los extremos del conversor): si son enteros dentro del rango de 24 bits con
  signo se aceptan; no hay validación física en esta spec (RF-18). Decimales o valores fuera de rango son inválidos.
- **Frecuencia distinta de 10 Hz:** se mide e informa, sin descartar (RNF-01).
- **Reloj del dispositivo:** se reinicia al reiniciar el ESP32; la continuidad se juzga por la secuencia y la
  frecuencia por la hora de recepción del backend (RF-20).
- **Versión de contrato incompatible:** RF-03.
- **Segunda conexión de dispositivo:** se rechaza la nueva (RF-25).
- **Mensaje de un tipo desconocido:** se ignora y se cuenta como inválido, sin cerrar la conexión.
- **Reinicio del backend con prueba activa:** RF-24.
- **Muestras no solicitadas** (riesgo aceptado sin token): se descartan siempre (RF-17). Mientras rija D-006, "prueba
  iniciada por un usuario autenticado" se reduce a "prueba iniciada por REST".
- **Volumen de la 001 ya existente:** las migraciones deben aplicarse sobre él (RF-28).
- **Verificación que falla a mitad:** aun así deja el entorno sano y borra los registros SIMULADOS que creó (RF-37).

## 8. Chequeo de constitución
| Principio | Cumple | Nota |
|---|---|---|
| 0. Propósito y dominio | ✅ | Usa el protocolo de 4 condiciones y duración `n` configurable. No se calculan ni muestran resultados clínicos; no hay interfaz en esta spec. |
| I. Spec antes que código | ✅ | Spec previa a plan y tareas; requiere aprobación. |
| II. Arquitectura (v1.1) | ✅ | El dispositivo envía **lecturas crudas** (cuentas del HX711, sin factor ni tara) y no guarda ni aplica la tara; la calibración y el cero son del backend (RF-04, RF-15, RF-26; D-009). ESP32 como cliente WebSocket, datos y comandos por el mismo canal, sin broker. Iniciar/detener desde REST → backend → comando. El dispositivo no transmite sin prueba (RF-07). Un solo dispositivo (RF-09, RF-25). El backend es la fuente de verdad (controla la duración); el simulador no calcula. Serial solo para depuración. |
| III. Contratos explícitos y versionados | ⚠️ Parcial | REST pasa a v1.1 y ESP32↔backend v1.0 se crea en `docs/contratos/`. La enmienda 003 redefine ESP32↔backend **manteniendo la 1.0** (no estaba integrado ni lo usaba ningún firmware; decisión de la persona, D-009); debe anotarse en "Cambios" del contrato y actualizarse backend y simulador en la misma enmienda. Extremos: backend + simulador para el contrato del dispositivo; backend + verificación automática para REST. El **firmware real** no cumple el contrato hasta la 006 (hoy habla Serial v1 a 5 Hz) y el **frontend** no consume los recursos nuevos hasta la 004 (decisión 17). |
| IV. Datos y persistencia | ⚠️ Parcial | UUID generado en PostgreSQL al iniciar (D-006). El registro guarda condición, duración, calibración usada (asignada por el backend), versión de firmware y marca SIMULADO (RF-26, RF-27). Las muestras son ahora crudas, lo que permite guardarlas sin modificar y recalcular con otra calibración (005, 003). **Pendiente:** referencias a evaluación/paciente (su spec) y referencia a la calibración vigente y al cero (003). Los datos crudos **todavía no se guardan** (005); como en esta spec solo hay datos SIMULADOS, no se pierde ninguna medición real. Ningún factor de calibración cambia. |
| V. Análisis y ML | ✅ N/A | Sin COP ni características (003). |
| VI. Seguridad y privacidad | ⚠️ Desviación temporal (D-006) | Sin login ni TLS (D-006): iniciar/detener/tarar son públicos y solo se accede desde `localhost`. Se cumple la mitigación del riesgo aceptado: las muestras se aceptan solo con prueba activa iniciada por REST (RF-17). Sin datos personales. Secretos fuera de logs y de la salida de la verificación (RNF-07, RF-36). |
| VII. Calidad y pruebas | ✅ | `pytest` para el dominio nuevo (RNF-11); verificación de extremo a extremo automatizada (RF-33..RF-35). Firmware sin cambios, así que no hay nada que verificar en el hardware en esta spec (los crudos del firmware real llegan en la 006). |
| VIII. Infraestructura | ⚠️ Desviación temporal (D-006) | Migraciones aplicadas al levantar con un comando (RF-28); simulador como servicio opcional (RF-32); software libre (RNF-12); bases no expuestas. Backend y frontend siguen publicando puertos propios en `127.0.0.1` hasta la spec del proxy. |
| IX. Simplicidad | ✅ | Una prueba activa, sin colas ni broker, sin guardar series, sin reconexión de pruebas ni validación física; el simulador solo tiene los modos que necesita la verificación. |
| X. Flujo de git | ✅ | Trabajo en `feature/002-adquisicion-control` desde `develop`; commits `[002] …`. |

## 9. Decisiones de aclaración (2026-12-12)
Resueltas con la persona (se aceptaron todas las propuestas); ya no quedan preguntas abiertas.

| # | Tema | Decisión | Dónde |
|---|---|---|---|
| 1 | Duración `n` | El cliente REST la envía al iniciar, en segundos (obligatoria). El backend detiene sola la prueba al cumplirse → `completada`; si se detiene antes por REST → `detenida`. | RF-08, RF-12, RF-13 |
| 2 | Iniciar sin dispositivo | Falla y no crea registro. | RF-10 |
| 3 | `iniciar` rechazado o sin respuesta | El registro se conserva con estado `fallida` (trazabilidad). | RF-11 |
| 4 | Desconexión a mitad de prueba | `interrumpida` de inmediato, sin margen de reconexión. | RF-23 |
| 5 | Segunda conexión de dispositivo | Se rechaza la nueva y se mantiene la existente. | RF-25 |
| 6 | `tarar` | Se expone por REST; no se permite con prueba activa; el backend registra la hora de la última tara. | RF-15, RF-14 |
| 7 | Muestras fuera de orden o duplicadas | Se descartan y se cuentan. | RF-19 |
| 8 | Rango físico | Solo validación estructural (4 enteros dentro del rango de 24 bits con signo, tras la decisión 22); sin umbrales físicos en esta spec. | RF-18 |
| 9 | Frecuencia distinta de 10 Hz | Se mide y se informa; no se descarta por ello. | RNF-01 |
| 10 | Precisión | ~~3 decimales en kg, como el Serial v1.~~ Reemplazada por la decisión 22. | RF-04, RNF-13 |
| 11 | Total en la muestra | No se incluye (derivable). | RF-04 |
| 12 | Contenido del registro | Incluye condición (1–4), duración, calibración usada, versión de firmware y marca SIMULADO. Referencias a evaluación/paciente en su spec. | RF-26 |
| 13 | Calibración usada | ~~Identificador de texto en la presentación; el simulador envía `SIMULADO`.~~ Reemplazada por la decisión 22. | RF-02, RF-29 |
| 14 | PostgreSQL caída con prueba activa | Se siguen aceptando muestras. | RF-22 |
| 15 | Hora de recepción | El backend la registra por muestra, además del tiempo del dispositivo. | RF-20 |
| 16 | Qué se expone de las muestras | Número de recibidas y descartadas y frecuencia medida; nada más en la 002. | RF-14, RF-21 |
| 17 | Frontend | Sin interfaz en esta spec; la UI de control llega en la 004. Cliente REST: la verificación. | §2, RF-33, §8 III |
| 18 | Simulador | Desde el host y también como servicio opcional de compose (solo si se pide). | RF-32 |
| 19 | Fin de la verificación | Deja el entorno arriba y sano y borra los registros SIMULADOS que creó. | RF-37 |
| 20 | Tiempos | Latencia de comando ≤ 500 ms; confirmación ≤ 2 s (`tarar` ≤ 5 s); detección de desconexión ≤ 5 s; verificación ≤ 10 min. | RNF-03, RNF-04, RNF-05, RNF-09 |
| 21 | ESP32 real con backend solo en localhost | Se resuelve en la 006 o en la spec del proxy; no bloquea la 002 (dependencia). | §6 |
| 22 | Enmienda 003 (2026-12-12, D-009) | Lecturas crudas enteras de 24 bits con signo, una conversión del HX711 por muestra (sin promediar en el firmware); la presentación no lleva calibración; `tarar` devuelve el vacío (`vacio_crudo` por celda y `lecturas`) y el dispositivo no lo guarda ni lo aplica; el backend asigna la calibración del registro (`SIMULADO` si origen simulado, `sin_calibracion` si real); el contrato ESP32↔backend se mantiene en 1.0, redefinido antes de su integración. Reemplaza las decisiones 10 y 13. | RF-02, RF-04, RF-06, RF-14, RF-15, RF-18, RF-26, RF-29, RF-30, RF-35, RNF-13, §6 |
