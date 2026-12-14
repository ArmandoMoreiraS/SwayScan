# Spec 005 — COP en tiempo real y plotter en el frontend

- **Estado:** Implementada (2026-12-13; aprobada por D-011, revisión a posteriori de la persona)
- **Fecha:** 2026-12-13
- **Solicitud original:** [solicitud.md](solicitud.md)
- **Depende de:** spec 002 (adquisición y control, REST v1.1, contrato ESP32↔backend 1.0 con lecturas crudas, D-009) y
  spec 003 (conversión crudo → peso/COP, cero y calibración asociados a cada prueba, REST v1.2, D-010), ambas implementadas.
  Se complementa con la 004 (puente USB del firmware real), que no es requisito para esta spec: todo se verifica con el simulador.
- **Flujo:** excepción D-011 (flujo automático por una vez). Las dudas se resolvieron con la opción más simple compatible con
  la constitución y están marcadas como **Decisión por defecto (D-011)**; se listan en §9 para que la persona las revise.

## 1. Objetivo
Que la investigadora pueda **tarar, iniciar y detener una prueba desde el navegador** y ver **en vivo** la trayectoria del
centro de presión (COP) de quien está sobre la plataforma: la vista superior X-Y, el COP X y el COP Y frente al tiempo y el
peso total. El backend convierte cada muestra cruda con el **cero y la calibración asociados a la prueba** (función pura de la
003) y publica el resultado por el WebSocket `/ws/stream` con un **contrato nuevo y versionado**; el frontend solo presenta y
envía órdenes. Es la primera vez que la app muestra el COP: sin esto, la plataforma solo es utilizable con scripts.

## 2. Alcance
- **Incluye:**
  - **Conversión en el flujo de adquisición:** cada muestra válida de la prueba activa se convierte con el cero y la calibración
    de la prueba usando la función de conversión existente de la 003 (RF-05/06/07/08 de la 003), sin bloquear la recepción a 10 Hz.
  - **Publicación por `/ws/stream`** a todos los navegadores conectados: muestra convertida, inicio y fin de prueba, estado del
    dispositivo. Política de descarte hacia clientes lentos que nunca afecta a la recepción ni al conteo de muestras del dispositivo.
  - **Contrato nuevo `docs/contratos/ws-stream-v1.md`, versión 1.0** (backend → frontend), con ejemplos marcados *SIMULADOS*.
  - **Pantalla de medición** en el frontend Angular: estado (dispositivo, calibración, validación rápida, cero), botones Tarar,
    Iniciar (condición 1–4 y duración) y Detener, mensajes de error legibles, plotter en vivo y aviso de que no es diagnóstico.
  - **Pruebas:** `pytest` del backend (conversión en el flujo, contrato del stream, descarte sin bloquear); tests de los servicios
    críticos del frontend (WebSocket y llamadas REST) y `npm run build` sin errores.
  - **Ampliación de la verificación E2E** (`python scripts/verificar_entorno.py`) con el simulador y una calibración SIMULADA.
- **No incluye:**
  - Guardado de las series en MongoDB ni recuperación de pruebas pasadas (spec de persistencia de series). Al recargar la página o
    terminar la prueba, lo dibujado no se puede recuperar desde la app.
  - ROI, características, filtrado de la señal, ML (specs de fase 2).
  - Interfaz web del procedimiento de calibración y de la validación rápida (siguen con el script de laboratorio de la 003).
  - Pacientes, evaluaciones (agrupar 4 pruebas), login y roles (D-006 sigue vigente), proxy TLS.
  - Cambios en el firmware, en el contrato ESP32↔backend o en el Serial v1.
  - Publicar por el stream las capturas de calibración o de validación rápida, o las muestras descartadas.

## 3. Escenarios de uso
1. Como investigadora, con la plataforma conectada y calibrada, quiero tarar con la plataforma vacía, elegir la condición y la
   duración y pulsar Iniciar, para hacer una prueba sin usar scripts.
2. Como investigadora, durante la prueba, quiero ver la trayectoria del COP sobre la vista superior de la plataforma y el COP X
   (ML) y el COP Y (AP) frente al tiempo, y el peso total, para comprobar que la persona está bien colocada y la señal es coherente.
3. Como investigadora, quiero que si el backend rechaza una acción (sin calibración, validación rápida caducada, cero antiguo,
   dispositivo que no responde) la pantalla me diga claramente por qué, para corregirlo.
4. Como investigadora, quiero abrir la pantalla en dos navegadores (p. ej. el portátil y una pantalla para la persona) y que
   ambos muestren la misma prueba, sin que uno lento afecte a la adquisición.
5. Como desarrolladora, quiero probar todo con el simulador y una calibración SIMULADA, y que la pantalla marque claramente que
   los datos son SIMULADOS.
6. Como tribunal/revisor, quiero que el COP que se ve en pantalla sea exactamente el que calcula el backend con la calibración
   registrada en la prueba, y que la interfaz diga que la herramienta no hace diagnósticos.

## 4. Requisitos funcionales

### 4.1 Conversión en el flujo de adquisición (backend)
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-01 | **Conversión por muestra:** cada muestra **válida** (según las reglas de la 002: no inválida, no duplicada, no fuera de orden) de la **prueba activa** se convierte con la función de conversión de la 003 usando el **cero** y la **calibración** asociados a esa prueba (sus identificadores ya están en el registro, RF-03 de la 003). Se usa el **cero anterior** (el vacío posterior de RF-04 de la 003 no existe todavía durante la prueba). No hay otra implementación del cálculo del COP (principio V). | Dado una prueba SIMULADA con calibración y cero asociados y una muestra cruda conocida, cuando la recibe el backend, entonces el peso y el COP publicados son idénticos a los que devuelve la función de conversión de la 003 con esos mismos crudos, cero y calibración (prueba `pytest`). |
| RF-02 | **Parámetros cargados una vez:** el cero y la calibración de la prueba se obtienen **al iniciar la prueba**, antes de confirmarla; durante la prueba no se consulta PostgreSQL por cada muestra. Si al iniciar no se pueden obtener, la prueba no se inicia y la respuesta es `503 postgres_no_disponible` (código ya existente). Retirar o reemplazar la calibración vigente durante una prueba no cambia la conversión de esa prueba. | Dado una prueba activa con calibración asociada, cuando se detiene PostgreSQL, entonces se siguen publicando muestras convertidas; y dado una calibración retirada a mitad de prueba, entonces las muestras siguientes se convierten con la misma calibración del registro. |
| RF-03 | **Prueba sin calibración:** si la prueba no tiene calibración asociada (solo posible con origen `simulado` sin calibración simulada vigente o sin cero, D-009 y RF-03 de la 003), las muestras se publican con conversión `sin_calibracion`: **peso y COP no se envían como números** (valen nulo) y se envía, por celda, la **lectura cruda** y la **lectura menos el último vacío** conocido por el backend al iniciar la prueba (nulo si no hubo ninguna tara). **Nunca se publica un COP ni un peso inventados ni estimados con otra calibración.** **Decisión por defecto (D-011).** | Dado el simulador sin calibración simulada vigente, cuando se hace una prueba, entonces todas sus muestras publicadas indican `sin_calibracion`, con peso y COP nulos y las 4 lecturas crudas; y si antes hubo una tara, también las 4 lecturas menos el vacío. |
| RF-04 | **COP no definido:** si el peso convertido es < 2 kg (RF-07 de la 003), la muestra se publica con el peso numérico y el COP **nulo** con el motivo `carga_insuficiente`, sin error. | Dado una prueba calibrada con la plataforma vacía (simulador sin carga), cuando se publican muestras, entonces su COP es nulo con motivo `carga_insuficiente` y su peso es numérico. |
| RF-05 | **Saturación:** toda muestra publicada (calibrada o no) lleva la marca de saturación y la lista de celdas saturadas (RF-08 de la 003). | Dado una muestra con una celda en el valor máximo del HX711, cuando se publica, entonces lleva `saturada` verdadero y esa celda en la lista. |
| RF-06 | **Sin efecto sobre la adquisición:** la conversión y la publicación no cambian la validación, el conteo, la frecuencia medida ni el estado de las pruebas de la 002 y la 003; un error inesperado al convertir una muestra no la descuenta, no detiene la prueba y no cierra la conexión del dispositivo: esa muestra no se publica y el error se registra en el log de forma **agregada** (no una línea por muestra). Las muestras crudas recibidas no se modifican (principio IV). | Dado una función de conversión forzada a fallar en una prueba (`pytest`), cuando llegan 20 muestras válidas, entonces los contadores de la prueba indican 20 válidas, la prueba sigue activa y no se publica ninguna de esas muestras. |
| RF-07 | **Tiempo de la muestra:** cada muestra publicada lleva el tiempo del dispositivo (`t_ms`) y el **tiempo relativo de la prueba en segundos**, calculado por el backend como la diferencia entre su `t_ms` y el de la primera muestra válida de la prueba (la primera vale 0). El frontend no calcula tiempos. **Decisión por defecto (D-011).** | Dado una prueba SIMULADA a 10 Hz, cuando se publican sus muestras, entonces la primera tiene tiempo relativo 0 y la n-ésima ≈ (n−1)·0.1 s según los `t_ms` enviados. |

### 4.2 Publicación por `/ws/stream` (backend, contrato ws-stream v1.0)
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-08 | **Contrato versionado:** existe `docs/contratos/ws-stream-v1.md`, versión **1.0**, con: transporte, tipos de mensaje (§6), campos con unidades, orden de los mensajes, reglas de descarte, política de versiones (igual que la del contrato ESP32↔backend: `"MAYOR.MENOR"`, menor = solo campos añadidos) y ejemplos marcados *SIMULADOS*. Todo mensaje es un objeto JSON en una trama de texto con el campo `tipo`. | Dado el repositorio, cuando se abre `docs/contratos/`, entonces existe el documento con versión 1.0 y fecha, y cada mensaje que emite el backend por `/ws/stream` está descrito con todos sus campos. |
| RF-09 | **Estado al conectar:** al abrirse una conexión, el primer mensaje que recibe el cliente es `estado`, con la versión del contrato, el estado del dispositivo (conectado, origen, firmware) y la prueba activa (o nula). Las muestras anteriores a la conexión **no se reenvían**: un navegador que se conecta (o recarga) a mitad de prueba solo dibuja desde ese momento. **Decisión por defecto (D-011).** | Dado una prueba activa, cuando un cliente se conecta a `/ws/stream`, entonces su primer mensaje es `estado` con la prueba activa y los siguientes son muestras nuevas de esa prueba. |
| RF-10 | **Inicio y fin de prueba:** al quedar activa una prueba (tras la confirmación del dispositivo), se publica `prueba_iniciada` (identificador, condición, duración, origen, etiqueta de calibración y tipo de conversión: `calibrada` / `sin_calibracion`). Al terminar, se publica `prueba_terminada` con el estado final (`completada` / `detenida` / `interrumpida`) y los contadores de la prueba (los mismos del objeto `prueba` de REST). Una prueba `fallida` (el dispositivo no confirmó el inicio) nunca se anuncia. Tras `prueba_terminada` no se publica ninguna muestra de esa prueba. | Dado un cliente conectado, cuando se inicia una prueba de 3 s y se deja completar, entonces recibe en orden `prueba_iniciada`, muestras de esa prueba y `prueba_terminada` con `completada` y contadores iguales a los de REST; y dado el simulador en modo "rechaza iniciar", entonces no recibe `prueba_iniciada`. |
| RF-11 | **Estado del dispositivo:** se publica `dispositivo` cada vez que el dispositivo queda conectado (presentación aceptada) o se desconecta, con conectado sí/no, origen y firmware. Si se desconecta con una prueba activa, se publica también `prueba_terminada` con `interrumpida`. | Dado un cliente conectado, cuando el simulador se conecta y luego se corta (modo "desconecta" a mitad de prueba), entonces recibe `dispositivo` conectado, después `prueba_terminada` con `interrumpida` y `dispositivo` desconectado. |
| RF-12 | **Muestra publicada:** el mensaje `muestra` lleva: identificador de la prueba, `seq` y `t_ms` del dispositivo, tiempo relativo (RF-07), origen, tipo de conversión, peso total en kg (o nulo), COP x e y en mm (o nulos) con el estado del COP (`ok` / `carga_insuficiente` / `sin_calibracion`), marca y lista de saturación (RF-05) y, solo con `sin_calibracion`, las lecturas por celda de RF-03. Precisión: peso con 3 decimales, COP con 1 decimal (RNF-03 de la 003). Los ejes siguen el sistema de coordenadas de la 003 (RF-06): x = ML (+ derecha de la persona, hacia C1/C2), y = AP (+ anterior, hacia C2/C3), origen en el centro de los apoyos. No se publican los kg por celda. **Decisión por defecto (D-011).** | Dado el contrato y una prueba calibrada SIMULADA, cuando se reciben muestras, entonces cada una tiene todos esos campos, el peso con ≤ 3 decimales y el COP con ≤ 1 decimal; y nunca hay un COP numérico con estado distinto de `ok`. |
| RF-13 | **Varios clientes:** todos los clientes conectados reciben los mismos mensajes en el mismo orden; conectar o desconectar un cliente no afecta a los demás ni a la adquisición. No hay límite explícito de clientes. **Decisión por defecto (D-011).** | Dado 3 clientes conectados durante una prueba de 10 s, cuando termina, entonces los 3 recibieron las mismas muestras (mismos `seq`) en el mismo orden; y cerrar uno a mitad no cambia lo que reciben los otros dos. |
| RF-14 | **Cliente lento: se descartan mensajes al cliente, nunca muestras del dispositivo.** La publicación nunca espera a un cliente: cada cliente tiene una cola acotada de **50 mensajes** (≈ 5 s a 10 Hz); si está llena, se descarta la **muestra más antigua** pendiente para ese cliente. Los mensajes `estado`, `dispositivo`, `prueba_iniciada` y `prueba_terminada` no se descartan. El orden de los mensajes que sí se entregan se conserva. Los descartes por cliente se registran en el log de forma agregada. Un cliente cuya conexión falla se elimina sin afectar a nadie más. **Decisión por defecto (D-011).** | Dado un cliente que no lee durante 10 s en una prueba a 10 Hz y otro normal, cuando termina la prueba, entonces los contadores de la prueba no tienen pérdidas ni descartes atribuibles al cliente lento, el cliente normal recibió todas las muestras, y el lento recibió `prueba_terminada` y, como mucho, 50 muestras pendientes en orden creciente de `seq` (prueba `pytest` y verificación E2E). |
| RF-15 | **Canal solo de salida:** los mensajes que el cliente envíe por `/ws/stream` se ignoran (las órdenes van por REST, principio II); un mensaje no válido del cliente no cierra la conexión ni afecta a otros. | Dado un cliente conectado, cuando envía texto arbitrario, entonces sigue recibiendo mensajes y el backend no registra un error por cada mensaje. |
| RF-16 | **Solo pruebas:** las capturas del procedimiento de calibración y de la validación rápida, y las muestras descartadas (sin prueba, inválidas, duplicadas, fuera de orden), no se publican. **Decisión por defecto (D-011).** | Dado un cliente conectado, cuando se ejecuta una captura de calibración SIMULADA, entonces no recibe mensajes `muestra`. |
| RF-17 | **Origen visible:** `estado`, `dispositivo`, `prueba_iniciada` y `muestra` llevan el origen (`real` / `simulado`). | Dado el simulador, cuando se reciben mensajes, entonces todos los que llevan datos indican `simulado`. |

### 4.3 Pantalla de medición (frontend)
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-18 | **Pantalla de medición** como página principal de la app (se conserva el estado de salud del backend de la 001). Muestra: estado del dispositivo (conectado, origen, firmware), calibración vigente del origen del dispositivo (etiqueta/versión y si está "en duda"), última validación rápida (resultado y si sigue vigente, con su hora de caducidad) y cero (antigüedad en segundos), **tal como los da `GET /estado`**; el frontend no decide si se puede medir (eso lo hace el backend con sus `409`). Se refresca consultando `GET /estado` cada **2 s**, tras cada acción y al recibir mensajes `dispositivo` / `prueba_*`. **Decisión por defecto (D-011).** | Dado el simulador conectado con una calibración SIMULADA vigente, cuando se abre la app, entonces la pantalla muestra dispositivo conectado (`simulado`), la versión de la calibración, el resultado de la validación rápida y la antigüedad del cero; y al desconectar el simulador, en ≤ 5 s muestra no conectado. |
| RF-19 | **Datos SIMULADOS señalados:** si el dispositivo o la prueba tienen origen `simulado`, la pantalla muestra de forma permanente y visible el aviso "DATOS SIMULADOS" junto al plotter. | Dado el simulador, cuando se hace una prueba, entonces el aviso está visible durante toda la prueba y después. |
| RF-20 | **Tarar:** botón que llama a `POST /dispositivo/tarar`, indica que está en curso (puede tardar ≈ 3–5 s), muestra el resultado y refresca el estado. Habilitado solo si el dispositivo está conectado y no hay prueba activa ni otra acción en curso (según el último estado conocido). | Dado el simulador conectado sin prueba, cuando se pulsa Tarar, entonces la pantalla indica la tara en curso, al terminar muestra que terminó y la antigüedad del cero vuelve a ≈ 0 s. |
| RF-21 | **Iniciar:** selector de **condición 1–4** con el texto de la constitución (1 ojos abiertos / superficie rígida, 2 ojos cerrados / rígida, 3 ojos abiertos / blanda (espuma), 4 ojos cerrados / blanda (espuma)) y campo de **duración en segundos** (número > 0; valor inicial **30 s**, solo como comodidad de la interfaz, no es un valor del protocolo). Llama a `POST /pruebas`; al aceptarse limpia el plotter y empieza a dibujar la nueva prueba. Habilitado en las mismas condiciones que Tarar. **Decisión por defecto (D-011)** (valor inicial). | Dado el simulador con calibración SIMULADA vigente y cero, cuando se elige la condición 2 y 10 s y se pulsa Iniciar, entonces la prueba se crea con condición 2 y 10 s, el plotter se limpia y empieza a mostrar muestras; y con una duración vacía, 0 o negativa, el botón no envía la petición y se indica el error. |
| RF-22 | **Detener:** botón habilitado solo con prueba activa; llama a `POST /pruebas/{id}/detener` con el id de la prueba activa. Si la respuesta trae advertencias, se muestran. Al terminar la prueba (por Detener, por duración o por interrupción) se muestra su estado final y los contadores (válidas, perdidas, descartadas, frecuencia), y lo dibujado **se mantiene** hasta iniciar otra prueba. | Dado una prueba activa de 30 s, cuando se pulsa Detener a los 5 s, entonces la pantalla muestra `detenida` con sus contadores y la gráfica de esos 5 s sigue visible. |
| RF-23 | **Errores legibles:** ante un error de dominio (`409`, `502`, `503`, `504`) la pantalla muestra el `mensaje` del backend (texto para el usuario según REST v1.2) junto con una indicación de qué hacer para los códigos conocidos (p. ej. `cero_desactualizado` → "tarar de nuevo"; `validacion_rapida_requerida` / `calibracion_en_duda` / `sin_calibracion_vigente` → "ejecutar la validación rápida / la calibración con el script de laboratorio"; `dispositivo_sin_respuesta` → "revisar la conexión del dispositivo"; `dispositivo_rechazo`; `prueba_activa`; `operacion_en_curso`; `procedimiento_en_curso`; `dispositivo_no_conectado`; `postgres_no_disponible`). Un `422` se muestra como "datos no válidos"; si el backend no responde, "backend no alcanzable". Nunca se muestra una traza técnica ni JSON crudo. | Dado un test del frontend con respuestas HTTP simuladas, cuando `POST /pruebas` devuelve `409 sin_calibracion_vigente`, entonces la pantalla muestra el mensaje y la indicación; y con `504`, el mensaje de dispositivo sin respuesta. |
| RF-24 | **Aviso de no diagnóstico:** la pantalla de medición muestra siempre, sin necesidad de desplazarse, "Herramienta de investigación y apoyo; sus resultados no constituyen un diagnóstico médico" (principio 0). | Dado la pantalla de medición en un navegador de 1280×720, cuando se abre, entonces el aviso es visible sin desplazar la página. |

### 4.4 Plotter (frontend)
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-25 | **Solo presenta:** el plotter dibuja los valores de `muestra` tal como llegan (peso, COP, tiempo relativo); no calcula COP, peso, filtrados ni métricas. Solo transforma unidades a píxeles. | Dado mensajes `muestra` de prueba con valores conocidos (test del frontend), cuando se dibujan, entonces los puntos usados por la gráfica son exactamente los valores recibidos. |
| RF-26 | **Trayectoria X-Y (vista superior):** gráfica con **misma escala en ambos ejes**, eje horizontal **ML (x, mm, + derecha)** y vertical **AP (y, mm, + anterior)**, el contorno de la plataforma con los apoyos rotulados según el montaje `C3 C2 / C4 C1` (C3 arriba izquierda, C2 arriba derecha, C4 abajo izquierda, C1 abajo derecha; apoyos en ±250 mm), una indicación del frente de la persona (lado C2–C3), la trayectoria de la prueba y el punto actual resaltado. Dos vistas: **plataforma completa** (±250 mm, por defecto) y **ajustada a la trayectoria** (encuadre automático con la misma escala en ambos ejes y un lado mínimo de 20 mm; los rótulos de los apoyos quedan como indicación de orientación). **Decisión por defecto (D-011).** | Dado muestras SIMULADAS con COP junto a C1 (x > 0, y < 0), cuando se dibujan en la vista de plataforma completa, entonces el punto aparece en el cuadrante inferior derecho, cerca del rótulo C1; y en la vista ajustada, la trayectoria ocupa la gráfica sin deformarse. |
| RF-27 | **COP frente al tiempo:** dos gráficas, **COP X (ML)** y **COP Y (AP)** en mm frente al tiempo relativo en s; el eje de tiempo va de 0 a la duración de la prueba y el eje vertical se ajusta a los datos con un rango mínimo de 10 mm. **Decisión por defecto (D-011).** | Dado una prueba SIMULADA de 10 s con la persona SIMULADA (COP que oscila), cuando avanza, entonces ambas gráficas crecen hacia la derecha desde 0 s y muestran la oscilación. |
| RF-28 | **Peso total:** indicador numérico del peso de la última muestra en kg (3 decimales, como llega). **Decisión por defecto (D-011)** (indicador, no gráfica). | Dado una prueba calibrada SIMULADA con la persona SIMULADA, cuando llegan muestras, entonces el indicador muestra el peso de la última muestra. |
| RF-29 | **Huecos y estados no numéricos:** las muestras con COP nulo (`carga_insuficiente` o `sin_calibracion`) no se dibujan como puntos y cortan la línea (sin unir los tramos de ambos lados); la pantalla indica el motivo ("carga insuficiente (< 2 kg)" o "prueba sin calibración: no se muestra COP"). Con `sin_calibracion` se muestran como texto las lecturas por celda de la última muestra (RF-03) y el peso como "—". Los huecos de `seq` (muestras perdidas o descartadas al cliente) también cortan la línea. Las muestras saturadas se señalan (p. ej. aviso "celda C2 saturada") mientras duren. | Dado una secuencia de prueba con COP numérico, luego 5 muestras con `carga_insuficiente` y luego numérico, cuando se dibuja, entonces hay dos tramos separados y se muestra el motivo durante el hueco. |
| RF-30 | **Capacidad:** el plotter conserva todas las muestras de la prueba en curso hasta **6 000** (10 min a 10 Hz); si la prueba es más larga, muestra las últimas 6 000. **Decisión por defecto (D-011).** | Dado un test del frontend con 7 000 muestras, cuando se añaden, entonces la gráfica contiene las 6 000 últimas. |
| RF-31 | **Implementación del dibujo:** se dibuja con **canvas propio** (API Canvas 2D del navegador), sin librerías de gráficos nuevas. **Decisión por defecto (D-011)** (alternativa descartada: librería con licencia libre; se descarta por simplicidad, principio IX, y porque el volumen de datos es pequeño). | Dado el `package.json` del frontend, cuando se revisa tras la feature, entonces no hay dependencias nuevas de gráficos. |

### 4.5 Conexión del frontend al stream
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-32 | **Dirección del stream:** la URL de `/ws/stream` se deriva de la dirección del backend que ya usa el frontend (`/config.json` o `environment`, D-007), cambiando `http`→`ws` y `https`→`wss`. **Decisión por defecto (D-011).** | Dado `apiUrl = http://localhost:8000`, cuando el servicio abre el stream, entonces se conecta a `ws://localhost:8000/ws/stream`; y con `https://…`, a `wss://…/ws/stream` (test del servicio). |
| RF-33 | **Estado y reconexión:** la pantalla muestra el estado de la conexión del stream (conectando / conectado / desconectado). Si se cierra, el servicio reintenta cada **2 s** indefinidamente mientras la pantalla esté abierta; al reconectar recibe `estado` (RF-09). **Decisión por defecto (D-011).** | Dado el stream conectado, cuando se reinicia el backend, entonces la pantalla muestra desconectado y, al volver el backend, conectado sin recargar la página (test del servicio con un WebSocket simulado: tras un cierre, nuevo intento a los 2 s). |
| RF-34 | **Mensajes robustos:** el servicio ignora mensajes no JSON o de `tipo` desconocido y los campos que no conoce (cambio menor del contrato). Si `estado` declara una versión **mayor** distinta de 1, la pantalla muestra "versión de contrato del stream incompatible" y no dibuja. | Dado un test del servicio, cuando llega texto no JSON, un `tipo` desconocido o un `estado` con contrato `2.0`, entonces no hay excepción no controlada, los dos primeros se ignoran y el tercero produce el aviso de incompatibilidad. |

### 4.6 Pruebas y verificación
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-35 | **`pytest` del backend** (sin Docker ni hardware, datos SIMULADOS): conversión en el flujo coincide con la función de la 003 (RF-01); `sin_calibracion` sin COP numérico (RF-03); `carga_insuficiente` (RF-04); saturación (RF-05); fallo de conversión aislado (RF-06); tiempo relativo (RF-07); forma de cada mensaje del contrato (RF-08..RF-12); orden `prueba_iniciada` → muestras → `prueba_terminada` y nada después (RF-10); varios clientes (RF-13); cliente lento que no bloquea la recepción ni pierde mensajes de control (RF-14); mensajes del cliente ignorados (RF-15); capturas no publicadas (RF-16). | Dado `pytest`, cuando se ejecuta, entonces existen y pasan pruebas para cada uno de esos casos. |
| RF-36 | **Tests del frontend:** servicio del stream (derivación de URL, decodificación de cada tipo, ignorar desconocidos, versión incompatible, reconexión) y servicio de control REST (tarar, iniciar, detener, `estado`, traducción de errores de RF-23); `npm run build` sin errores. | Dado `npm test` y `npm run build`, cuando se ejecutan, entonces pasan sin errores. |
| RF-37 | **Verificación E2E ampliada** (mismo comando único, mismas reglas de seguridad y de limpieza que la 002/003, RF-33..RF-37 de la 002 y RF-34 de la 003): con un cliente de prueba de `/ws/stream` y el simulador, comprueba al menos: `estado` inicial con contrato 1.0 (RF-09); `prueba_iniciada`, muestras y `prueba_terminada` `completada` con contadores iguales a REST (RF-10); con la calibración SIMULADA vigente que crea el grupo de calibración, cero reciente y la **persona SIMULADA** del simulador: muestras `calibrada` con peso dentro del **2 %** de la masa SIMULADA y COP numérico dentro de **±(15 + 8) mm** del centro de oscilación SIMULADO (10, −5) mm (RF-01, RF-12); plataforma vacía → `carga_insuficiente` (RF-04); Detener → `detenida` (RF-10); dos clientes con las mismas muestras (RF-13); un cliente que no lee no reduce las válidas ni la frecuencia medida (RF-14, RNF-02); desconexión del simulador → `prueba_terminada` `interrumpida` y `dispositivo` desconectado (RF-11); latencia de RNF-01. Si en ese momento **no** hay calibración simulada vigente (antes del grupo de calibración y sin vigente previa), comprueba también `sin_calibracion` sin COP numérico (RF-03); si la hay, esa fila indica "no aplica" sin retirar ninguna calibración existente (queda cubierta por `pytest`). **Decisión por defecto (D-011)** (las filas que necesitan calibración se ejecutan mientras la calibración SIMULADA del grupo de calibración está vigente, antes de su limpieza). | Dado el comando `python scripts/verificar_entorno.py`, cuando termina, entonces hay una fila PASA/FALLA por cada comprobación (con el requisito que cubre), y los conteos de pruebas, calibraciones y ceros en PostgreSQL son los mismos que antes. |

## 5. Requisitos no funcionales
| ID | Requisito | Métrica |
|---|---|---|
| RNF-01 | Latencia de publicación (local, simulador en el host). | Desde que el simulador envía una muestra hasta que un cliente de `/ws/stream` la recibe: p95 ≤ **200 ms** en una prueba de 30 s (medido por la verificación E2E). **Decisión por defecto (D-011).** |
| RNF-02 | La conversión y la publicación no frenan la recepción a 10 Hz (principio V; RNF-01 de la 003). | Conversión de una muestra < 10 ms. Con 3 clientes (uno que no lee) y el simulador a 10 Hz durante 30 s: 0 perdidas, 0 descartadas por el backend, frecuencia medida igual a la de una prueba sin clientes (± 0.1 Hz), y `GET /estado` responde < 1 s. |
| RNF-03 | Memoria acotada por cliente. | Como mucho 50 mensajes `muestra` pendientes por cliente (RF-14). |
| RNF-04 | Dibujo fluido en el navegador. | Con una prueba a 10 Hz, el plotter se actualiza al menos 5 veces por segundo y como mucho una vez por fotograma del navegador; con 6 000 muestras sigue sin bloquear la pantalla (comprobación manual de la persona). |
| RNF-05 | Coherencia con la constitución sobre cálculo. | 0 cálculos de COP, peso o características en el frontend (revisión de código y RF-25). |
| RNF-06 | Seguridad y privacidad (principio VI). | 0 secretos en mensajes del stream, logs o salida de la verificación; el stream no lleva datos personales (solo identificadores de prueba y señales). |
| RNF-07 | Software libre y sin dependencias innecesarias (principios VIII y IX). | 0 dependencias nuevas de gráficos en el frontend (RF-31); toda dependencia nueva del backend o de la verificación, con licencia libre. |
| RNF-08 | Duración de la verificación E2E. | El grupo nuevo añade ≤ **3 min** a la verificación completa. |

## 6. Datos y contratos afectados
- **Serial v1 (depuración):** sin cambios.
- **ESP32 ↔ backend:** sin cambios (sigue en 1.0, D-009).
- **WebSocket backend → frontend (`/ws/stream`): nuevo, `ws-stream` v1.0** en `docs/contratos/ws-stream-v1.md`. Extremos en esta
  feature: backend (emisor), frontend (servicio del stream) y la verificación E2E (cliente de prueba). Reemplaza al esqueleto actual
  (el `TODO(spec)` de `backend/app/ws/stream.py` y la interfaz provisional `Muestra` del frontend, que no tenían consumidores).
  Mensajes y contenido mínimo (los nombres exactos de los campos los fija el plan y el contrato; aquí se fija qué deben contener):

  | `tipo` | Cuándo | Contenido |
  |---|---|---|
  | `estado` | Primer mensaje de cada conexión | `contrato` (`"1.0"`), `dispositivo` {conectado, origen, firmware}, `prueba` (la activa con los campos de `prueba_iniciada`) o nulo |
  | `dispositivo` | Al conectarse (presentación aceptada) o desconectarse el dispositivo | conectado, origen, firmware |
  | `prueba_iniciada` | Prueba confirmada por el dispositivo | `prueba_id`, condición, duración (s), inicio (ISO 8601 UTC), origen, etiqueta de calibración (`cal-<n>` / `SIMULADO`), conversión (`calibrada` / `sin_calibracion`) |
  | `muestra` | Cada muestra válida de la prueba activa | `prueba_id`, `seq`, `t_ms`, tiempo relativo (s, 3 decimales), origen, conversión, peso_kg (3 decimales o nulo), cop_x_mm y cop_y_mm (1 decimal o nulos), estado del COP (`ok` / `carga_insuficiente` / `sin_calibracion`), saturada, celdas saturadas; con `sin_calibracion`: lecturas crudas C1..C4 y lecturas menos el último vacío C1..C4 (o nulo) |
  | `prueba_terminada` | Fin de la prueba | `prueba_id`, estado final (`completada` / `detenida` / `interrumpida`), fin (ISO 8601 UTC), contadores (iguales al objeto `prueba` de REST) |

  Orden por cliente: `estado` primero; después, los mensajes en el orden en que se generan; las muestras de una prueba solo entre su
  `prueba_iniciada` (o el `estado` que la incluye) y su `prueba_terminada`. Descarte: solo de `muestra`, la más antigua, con la cola
  del cliente llena (RF-14). Coordenadas: las de la 003 (RF-06), documentadas también en este contrato. Acceso público en
  `localhost` mientras rija D-006.
- **REST:** **sin cambios** (sigue en v1.2). El frontend pasa a ser cliente de `POST /pruebas`, `POST /pruebas/{id}/detener`,
  `POST /dispositivo/tarar` y `GET /estado` tal como están. El único efecto visible en REST es que un fallo de PostgreSQL al cargar
  la calibración de la prueba usa el `503 postgres_no_disponible` ya documentado (RF-02).
- **Modelo ONNX:** sin cambios.
- **PostgreSQL:** sin cambios de esquema ni migraciones nuevas (se leen la calibración y el cero ya registrados).
- **MongoDB:** sin cambios (la persistencia de series es una spec posterior).
- **Constitución:** sin cambios.

## 7. Casos límite y errores
- **Prueba de origen `real` sin calibración, en duda, sin validación rápida vigente o con cero antiguo:** el backend responde `409`
  (REST v1.2) y la pantalla lo explica (RF-23). Con el firmware real (spec 004) el plotter solo funciona tras una calibración real
  aceptada, una validación rápida que pase y una tara reciente.
- **Simulado sin calibración simulada vigente:** la prueba se inicia y se publica `sin_calibracion` (RF-03); nunca un COP inventado.
- **Carga < 2 kg** (persona que se baja o plataforma vacía): COP nulo `carga_insuficiente` (RF-04), hueco en la gráfica (RF-29).
- **Saturación:** se marca (RF-05) y se avisa (RF-29); la muestra se dibuja si su COP es `ok`.
- **Muestras perdidas, duplicadas o fuera de orden:** las dos últimas no se publican; las perdidas aparecen como hueco de `seq` (RF-29).
- **Cliente lento o pestaña en segundo plano:** pierde muestras propias (RF-14), nunca mensajes de control; los demás clientes y la
  adquisición no se ven afectados.
- **Navegador que se conecta o recarga a mitad de prueba:** dibuja desde ese momento (RF-09). Lo anterior no se recupera hasta la
  spec de persistencia de series.
- **Backend reiniciado durante una prueba:** el stream se corta, la prueba queda `interrumpida` (RF-24 de la 002); al reconectar,
  `estado` indica que no hay prueba activa; la pantalla muestra lo dibujado hasta el corte y el estado final que dé `GET /estado`.
- **Dispositivo desconectado a mitad de prueba:** `prueba_terminada` `interrumpida` y `dispositivo` desconectado (RF-11).
- **PostgreSQL caída durante la prueba:** se sigue convirtiendo y publicando (RF-02); al iniciar, `503` (RF-02).
- **Calibración retirada o reemplazada durante una prueba:** la prueba sigue con la suya (RF-02).
- **Dos navegadores pulsan Iniciar a la vez:** el backend acepta solo uno (RF-09 de la 002); el otro ve `409 prueba_activa` y ambos
  dibujan la misma prueba por el stream.
- **Detener desde un navegador una prueba iniciada en otro:** permitido (sin login, D-006); el id se toma de la prueba activa.
- **Error inesperado al convertir:** la muestra no se publica, la prueba sigue (RF-06).
- **Mensajes del cliente por el stream:** se ignoran (RF-15).
- **Muchos clientes conectados:** sin límite explícito (RF-13); riesgo aceptado mientras el acceso sea solo `localhost` (D-006).
- **Versión mayor del stream incompatible:** aviso y sin dibujo (RF-34).
- **Duración inválida en el formulario:** no se envía (RF-21); si el backend devuelve `422`, "datos no válidos" (RF-23).

## 8. Chequeo de constitución
| Principio | Cumple | Nota |
|---|---|---|
| 0. Propósito y dominio | ✅ | Condiciones 1–4 con el texto de la tabla de la constitución y duración configurable (RF-21); COP con los ejes ML/AP de la 003; aviso de no diagnóstico siempre visible (RF-24). No se muestran resultados clínicos. |
| I. Spec antes que código | ⚠️ Excepción D-011 | Spec, plan y tareas sin aprobación intermedia de la persona, solo para 004 y 005 (D-011). Decisiones por defecto listadas en §9 para revisión a posteriori. |
| II. Arquitectura | ✅ | El backend convierte (única fuente de verdad, RF-01); el frontend solo presenta (RF-25, RNF-05) y envía órdenes por REST (RF-20..RF-22); tiempo real por WebSocket, lo demás por REST (RF-15, RF-18). Un solo dispositivo. El dispositivo sigue transmitiendo solo con prueba activa. |
| III. Contratos explícitos y versionados | ✅ | Contrato nuevo `ws-stream` v1.0 con sus dos extremos (backend y frontend) y la verificación en la misma feature (RF-08). REST, ESP32↔backend y Serial sin cambios. |
| IV. Datos y persistencia | ⚠️ Parcial (previsto) | Los crudos no se modifican (RF-06); lo publicado es reproducible desde crudos + cero + calibración registrados en la prueba (RF-01, RF-02). Las series **todavía no se guardan** en MongoDB (spec de persistencia de series): con el dispositivo real, las pruebas hechas antes de esa spec no quedarán guardadas; la pantalla no debe usarse para recoger datos de investigación hasta entonces. Datos del simulador marcados SIMULADOS (RF-17, RF-19). |
| V. Análisis y ML | ✅ | Se reutiliza la función pura de conversión de la 003 (sin duplicar el cálculo); la conversión no bloquea el tiempo real (RF-06, RF-14, RNF-02). Sin ML. |
| VI. Seguridad y privacidad | ⚠️ Desviación temporal (D-006) | Stream y REST públicos en `localhost` sin login ni TLS (D-006); el diseño admite `wss://` tras el proxy (RF-32). Sin datos personales en el stream ni secretos (RNF-06). Mitigación del riesgo del dispositivo sin token sin cambios. |
| VII. Calidad y pruebas | ✅ | `pytest` del backend (RF-35), tests de servicios críticos del frontend (WebSocket y REST) y `npm run build` (RF-36), verificación E2E ampliada (RF-37). Sin cambios de firmware. La persona debe comprobar a mano el aspecto del plotter (RNF-04) y, con la 004 y una calibración real, el flujo con la plataforma. |
| VIII. Infraestructura | ✅ | Sin servicios ni puertos nuevos; sin dependencias nuevas de gráficos (RF-31, RNF-07). |
| IX. Simplicidad | ✅ | Canvas propio, sin historial en el stream, sin límite de clientes, cola fija por cliente, sin persistencia, sin UI de calibración. |
| X. Flujo de git | ✅ | `feature/005-cop-plotter` desde `develop`, commits `[005] …`; sin commit ni push sin pedirlo (D-011). |

## 9. Decisiones por defecto a revisar
Tomadas por Claude según D-011 (opción más simple compatible con la constitución). La persona puede cambiar cualquiera con una
enmienda.

| # | Tema | Decisión por defecto (D-011) | Dónde |
|---|---|---|---|
| 1 | Prueba sin calibración (solo simulado) | Peso y COP nulos con estado `sin_calibracion`; se envían las 4 lecturas crudas y las lecturas menos el último vacío conocido al iniciar (nulo si no hubo tara). Nunca un COP estimado. | RF-03, RF-29 |
| 2 | Tiempo de la gráfica | El backend calcula el tiempo relativo desde `t_ms` de la primera muestra válida; el frontend no calcula tiempos. | RF-07 |
| 3 | Historial al conectar | No se reenvían muestras anteriores; quien se conecta a mitad de prueba dibuja desde ese momento. | RF-09 |
| 4 | Campos de la muestra publicada | Peso, COP, estado del COP, saturación, tiempos; sin kg por celda (solo depuración en la 003). | RF-12 |
| 5 | Límite de clientes | Sin límite explícito (acceso solo `localhost`, D-006). | RF-13, §7 |
| 6 | Cliente lento | Cola de 50 mensajes por cliente; se descarta la muestra más antigua; los mensajes de control nunca se descartan. | RF-14, RNF-03 |
| 7 | Capturas de calibración | No se publican en el stream; solo pruebas. | RF-16 |
| 8 | Refresco del estado | `GET /estado` cada 2 s, tras cada acción y al recibir mensajes de dispositivo o prueba. | RF-18 |
| 9 | Duración inicial del formulario | 30 s, solo comodidad de la interfaz (no es un valor del protocolo); cualquier número > 0. | RF-21 |
| 10 | Vistas de la trayectoria | Plataforma completa (±250 mm, por defecto) y ajustada a la trayectoria (lado mínimo 20 mm), misma escala en ambos ejes. | RF-26 |
| 11 | Ejes de COP frente al tiempo | Tiempo de 0 a la duración; eje vertical ajustado con rango mínimo de 10 mm. | RF-27 |
| 12 | Peso total | Indicador numérico de la última muestra (no gráfica). | RF-28 |
| 13 | Capacidad del plotter | 6 000 muestras (10 min a 10 Hz); después, las últimas 6 000. | RF-30 |
| 14 | Librería de gráficos | Canvas propio (Canvas 2D), sin dependencias nuevas. | RF-31, RNF-07 |
| 15 | URL del stream | Derivada de la dirección del backend (`http`→`ws`, `https`→`wss`) + `/ws/stream`. | RF-32 |
| 16 | Reconexión | Reintento cada 2 s mientras la pantalla esté abierta. | RF-33 |
| 17 | Verificación con calibración | Las filas con calibración se ejecutan mientras la calibración SIMULADA del grupo de calibración está vigente; la fila `sin_calibracion` solo si no hay vigente simulada (si no, "no aplica"; cubierta por `pytest`). Peso ≤ 2 % y COP dentro de ±(15 + 8) mm del centro SIMULADO. | RF-37 |
| 18 | Latencia de publicación | p95 ≤ 200 ms (simulador → cliente del stream, local). | RNF-01 |
| 19 | Pantalla principal | La pantalla de medición es la página principal; se conserva el estado de salud de la 001. | RF-18 |
