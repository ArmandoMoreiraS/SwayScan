# Registro de decisiones (ADR)

Decisiones técnicas duraderas. Una entrada por decisión, la más reciente arriba. No se borran:
si una decisión cambia, se añade una nueva que la reemplaza.

Formato:
```
## D-XXX — Título  (AAAA-MM-DD · Aceptada | Reemplazada por D-YYY)
**Contexto:** … **Decisión:** … **Consecuencias:** …
```

---

## D-016 — Transporte MQTT (Mosquitto) para la PCB  (2026-12-14 · Propuesta, pendiente de aprobación)
**Contexto:** la persona dispone de un broker Mosquitto (con usuario y clave) y de una MongoDB externa, y registró la
plataforma en la base con `device_uuid` `51394058-c336-4ed8-9cbd-0e59b69688d0`. La app que inicia y detiene las sesiones
publica en `platforms/{device_uuid}/commands/start` y `…/commands/stop`, sin payload (contrato 1.1). Pidió unificar
el firmware de la PCB con ese esquema y que el ESP32 envíe **solo** `timestamp` y el crudo de cada celda.
**Decisión:**
- Nueva variante de firmware `mqtt` (`firmware/swayscan/src/main_mqtt.cpp`, `pio run -e mqtt`), sin cambiar `usb` ni `wifi`.
  Contrato `docs/contratos/mqtt-plataforma-v1.md` 2.0 (tópicos de la app): lecturas en `platforms/{device_uuid}/readings`
  a 10 Hz tras `…/status/started`; `timestamp` = `millis()`.
- **Enmienda a D-009 (pedida por la persona):** el ESP32 tara al recibir `start` (~2 s con la plataforma vacía) y envía
  lectura − tara en cuentas; no aplica factor ni COP. La tara usada no se transmite (solo por Serial).
- WiFi, broker, usuario, clave MQTT y `device_uuid` se configuran en WiFiManager y se guardan en el ESP32; ninguna
  credencial va en el código (constitución VI).
- La app de la persona publica `start`/`stop`, consume la telemetría y la guarda en su base; el repo no incluye
  suscriptor propio (se hizo uno y se retiró el mismo día a petición de la persona).
- **Enmienda a la constitución II (v1.1 → v1.2, pendiente):** el canal ESP32 ↔ servidor pasa a ser MQTT con broker,
  en lugar de WebSocket directo sin broker (D-004/D-005). El backend FastAPI y la variante WebSocket quedan como están
  sin usarse en este camino (la persona pidió omitirlo).
- **Riesgo aceptado temporalmente:** MQTT en 1883 **sin TLS** (contradice VI, "todo el tráfico cifrado"). Mejora: TLS en 8883.
**Consecuencias:**
- La calibración (cero y modelo) y el COP deben aplicarse fuera del ESP32, a partir de los crudos. Las sensibilidades
  de `sens_medido.json` ya no se usan en el firmware.
- Hay dos caminos de adquisición (WebSocket/USB → backend FastAPI, y MQTT → app de la persona).
- Sin spec previa (excepción al principio I a petición de la persona); conviene abrir `/spec` para la integración con el backend.
- `conexionwificredenciales.cpp` (con credenciales en claro) queda en `.gitignore`.


## D-015 — Límite de deriva entre vacíos de 0.3 kg (enmienda a la 003)  (2026-12-13 · Aceptada)
**Contexto:** con la plataforma real vacía y sin tocar, el cero de cada canal deriva de forma independiente (rango total
0,67 kg en 5 min; en vacíos separados 36–60 s solo pasa el 29–40 % con 0,1 kg). Las celdas son de medio puente (3 hilos)
completadas con 2 resistencias de 1 kΩ por canal; la persona confirmó con la prueba del dedo que la lectura varía con el calor.
**Decisión:** el límite de deriva entre el vacío anterior y el posterior de una carga sube de 0,1 a **0,3 kg** equivalentes
del total (pasan ~75–84 % con los datos medidos). Como el cero de cada carga es el promedio de ambos vacíos, el error de
carga es ≤ ~D/2 (0,15 kg, 1,7 % de la pesa de 20 lb). No cambian los criterios de aceptación (peso 2 %, COP 8 mm, persona 2 %),
la dispersión (0,05 kg) ni la validez del cero (5 min).
**Consecuencias:** la estabilidad térmica del cero es una fuente de incertidumbre del sistema que debe documentarse en la tesis.
Mejora de hardware posible: redes de resistencias emparejadas de bajo coeficiente térmico o celdas de puente completo.

## D-014 — Reenvío de un comando sin confirmación (enmienda a la 002)  (2026-12-13 · Aceptada)
**Contexto:** con la placa real por USB, 1 de cada 60 respuestas llega corrupta (ráfaga de bytes `0xFF` en lugar del `{`
inicial); el puente la descarta, el backend da 504 y el ESP32, que sí aceptó, sigue transmitiendo. Una calibración
(~90 respuestas) fallaría casi seguro. La persona no puede cambiar el cable.
**Decisión:** el backend reenvía una vez el mismo comando con el mismo `id` si no llega confirmación; `rechazado/prueba_no_activa`
tras reenviar `detener` cuenta como confirmado; tras un 504 de `iniciar` se envía `detener` sin esperar. Fallo definitivo
en ≤ 4 s (`iniciar`, `detener`) y ≤ 10 s (`tarar`). Contrato ESP32↔backend sigue en 1.0 (nota en "Cambios"); REST v1.3
(`dispositivo.reenvios`). Detalle: `specs/002-adquisicion-control/enmienda-reintento.md` (T45–T50).
**Consecuencias:** F25 cambia de tiempos; fila nueva F40. El origen físico del ruido queda sin resolver.

## D-013 — Decisiones técnicas del plan de la spec 005 (cop-plotter)  (2026-12-13 · Aceptada por D-011)
**Decisión:** (1) conversión y publicación síncronas en `ServicioPruebas._procesar_muestra` (microsegundos, sin consultas
a PostgreSQL durante la prueba: modelo y cero se cargan al iniciar); (2) `Difusor` con cola de 50 muestras por cliente,
descarte de la más antigua y mensajes de control nunca descartados; (3) muestras anteriores al anuncio retenidas para
garantizar el orden; (4) modelo ausente → `sin_calibracion`, nunca un valor inventado; (5) contrato `ws-stream` 1.0 con
`estado` como primer mensaje y sin historial; (6) frontend con canvas propio y `signals`, `ConfigService` compartido
(se retiran `RealtimeService` y `environment.wsUrl`); (7) grupo E2E `stream` S01..S09 enganchado en `grupo_calibracion`;
F33 enmendada (el stream ya no es mudo).
**Consecuencias:** sin persistencia de series todavía (principio IV parcial): la pantalla lo avisa.

## D-012 — Decisiones técnicas del plan de la spec 004 (puente-usb)  (2026-12-13 · Aceptada por D-011)
**Decisión:** (1) puente en `asyncio` con serie y WebSocket inyectables, `import serial` perezoso y Ctrl+C por
`signal.signal`; (2) dependencias de los scripts en `scripts/requirements.txt` (`pyserial`, `websockets`), instaladas en
`backend/.venv`; `pyserial` sale de la imagen del backend (no lo importa); (3) tests del puente en `backend/tests/`;
(4) `Esp32Virtual` (SIMULADO) como serie falsa para tests y E2E opcional (`--con-puente`, filas U01..U04, estado
`OMITIDA` si hay otro dispositivo); (5) los RNF largos se prueban escalados en pytest.
**Consecuencias:** quien cree el venv debe instalar también `scripts/requirements.txt`.

## D-011 — Flujo SDD automático, por una vez, para las specs 004 y 005  (2026-12-13 · Aceptada)
**Contexto:** la persona pidió dejar "todo armado para recibir la data, hacer los cálculos y mostrar en el front el plot"
y autorizó expresamente que Claude complete el flujo automáticamente "por esta vez".
**Decisión:** excepción puntual al principio I (aprobación de la persona al final de cada fase) solo para las specs
004 (puente-usb) y 005 (cop-plotter). Claude redacta spec, plan y tareas, toma las decisiones abiertas con la opción
más simple compatible con la constitución, las marca en cada spec como "Decisión por defecto (D-011)" e implementa.
**Consecuencias:** la persona revisa a posteriori las decisiones marcadas; cualquiera puede cambiarse con una enmienda.
No se extiende a otras specs. No incluye commits ni push sin que la persona lo pida.

## D-010 — Decisiones técnicas del plan de la spec 003 (calibracion-malla)  (2026-12-13 · Aceptada)
**Contexto:** plan de la 003 (`specs/003-calibracion-malla/plan.md`), aprobado por la persona.
**Decisión:**
1. Modelo `polinomio_posicion_v1` (mínimos cuadrados, numpy): sensibilidad por celda (estática de placa rígida),
   corrección polinómica de grado 2 del peso según la posición estimada y corrección afín del COP. Línea base de
   comparación: factor por celda (`modelo_por_celda`), que no basta (RF-18).
2. Kg equivalentes antes del ajuste: sensibilidad aproximada por celda (cuentas/kg, con signo) dada al crear la
   calibración y guardada en su ficha; solo para las reglas de captura y la detección de celda sin respuesta.
3. Celda sin respuesta: < 1.0 kg equivalente en las 9 posiciones. Mínimo 32 lecturas por captura. Códigos 409:
   `sin_calibracion_vigente`, `calibracion_en_duda`, `validacion_rapida_requerida`, `cero_desactualizado`,
   `procedimiento_en_curso`. Validación rápida: centro + diagonal C2–C4.
4. Ids de calibraciones y validaciones los da PostgreSQL; los UUID de cada captura interna los genera el backend
   (desviación menor de la spec §6, aceptada).
5. Etiqueta de calibración en la prueba: `cal-<versión>`; sin endpoint para hacer vigente a mano (RF-24 automático).
6. **Estabilidad de la captura de la persona: 0.5 % de su peso de referencia** (añadido en la implementación,
   2026-12-13): una persona de pie se balancea y con 0.05 kg sus capturas se rechazarían siempre (lo detectó la
   verificación C10). Las capturas con pesa siguen con 0.05 kg.
7. **Umbral de COP en validación: 8 mm** (la spec proponía 5 mm; igual a la tolerancia de colocación ±5 mm, riesgo R2).
   Peso: 2 % en validación y con la persona, sin cambios.
8. Migraciones nuevas `0002` y `0003`; `0001` intacta; REST v1.1 → v1.2 aditivo; verificación E2E ampliada (C01–C15).
**Consecuencias:** si la primera calibración real no cumple los umbrales, se revisa el modelo en una spec nueva; los crudos
quedan guardados para recalcular (RF-27).

## D-009 — Lecturas crudas del HX711 en el contrato ESP32↔backend (enmienda de la 002 por la 003)  (2026-12-12 · Aceptada)
**Contexto:** la spec 003 (calibración por software con malla de 9 posiciones) necesita corregir la pérdida de carga
dependiente de la posición, que un factor por celda en el firmware no corrige, y conservar los datos sin modificar
para poder recalcular con otra calibración (Constitución IV). Enmienda: `specs/003-calibracion-malla/enmienda-002.md`.
**Decisión:**
- Constitución v1.1, principio II: el firmware envía lecturas **crudas** (cuentas del HX711, sin factor ni tara);
  la calibración y el cero se aplican en el backend.
- Reemplaza el punto 4 de D-008: la muestra lleva `celdas_crudo {C1..C4}` con **enteros con signo de 24 bits**
  (−8 388 608 … 8 388 607), **una conversión del HX711 por muestra** (sin promediar en el firmware).
- El contrato ESP32↔backend **se mantiene en 1.0**, redefinido antes de su integración (ningún firmware lo usa).
- La presentación ya no lleva `calibracion`. `tarar` devuelve `vacio_crudo {C1..C4}` (media en cuentas) y `lecturas`;
  el dispositivo no guarda ni aplica la tara. REST: `POST /dispositivo/tarar` devuelve el vacío; `GET /estado` muestra
  `dispositivo.ultimo_vacio` en lugar de `dispositivo.calibracion`.
- Calibración del registro de prueba asignada por el backend: `SIMULADO` (origen simulado) o `sin_calibracion` (real)
  hasta que la 003 la sustituya por la calibración vigente.
- Plan de la enmienda (plan 002 §7, aprobado 2026-12-12): `LECTURAS_TARA = 30` (≈ 3 s a 10 SPS, dentro de la espera
  de 5 s); lo fija el backend y viaja en el comando `tarar` como `lecturas`. `GET /estado` expone
  `dispositivo.ultimo_vacio = {vacio_crudo, lecturas}` (en memoria hasta la 003). Sin migración nueva.
**Consecuencias:** retrabajo de la 002 como tareas de enmienda (T32+); `factorCal1..4` del sketch dejan de usarse en el
canal WebSocket (siguen en el Serial de depuración y no se modifican); la 003 de calibración va antes del cálculo del COP.

## D-008 — Decisiones técnicas del plan de la spec 002 (adquisicion-control)  (2026-12-12 · Aceptada)
**Contexto:** plan de `specs/002-adquisicion-control/plan.md` §6.
**Decisión:**
1. Migraciones: SQL plano numerado en `backend/migrations/` + ejecutor propio (`python -m app.infra.migraciones`,
   tabla `schema_migraciones`, bloqueo consultivo, una transacción por archivo). Sin Alembic (no hay ORM; YAGNI).
2. Acceso a PostgreSQL: `psycopg 3` síncrono, una conexión por operación vía `asyncio.to_thread`, sin ORM;
   UUID generado por PostgreSQL (`gen_random_uuid()`).
3. Migraciones al levantar compose: servicio de un solo uso `migraciones`; `backend` depende de él con
   `service_completed_successfully`. Misma imagen que el backend.
4. Contrato ESP32↔backend v1.0: WebSocket `/ws/dispositivo`, mensajes JSON con campo `tipo`
   (`presentacion`, `muestra`, `respuesta`; comandos `iniciar`, `detener`, `tarar` con `id`), `celdas_kg {C1..C4}`,
   versión `"MAYOR.MENOR"`; cierres 4001 (versión incompatible), 4002 (dispositivo ya conectado), 4003 (presentación inválida).
5. Estado de la prueba en memoria: un único `ServicioPruebas` en `app.state`, una sola prueba activa.
6. REST v1.1: `POST /pruebas`, `POST /pruebas/{id}/detener`, `POST /dispositivo/tarar`, `GET /estado`; errores
   `{"error":{"codigo","mensaje","prueba_id?"}}`; 409 conflictos, 502/504 fallos del dispositivo, 503 PostgreSQL.
7. Simulador y verificación en `scripts/`, fuera de la imagen; simulador como servicio de compose con
   `profiles: ["simulador"]`.
8. Única vía de verificación E2E: `python scripts/verificar_entorno.py` (autorizada por la persona); los agentes no
   usan `curl` ni `docker compose config` sin `-q` (imprime secretos).
**Consecuencias:** la detección de desconexión depende del ping de WebSocket de uvicorn; `--reload` corta la conexión
del simulador; si PostgreSQL cae al cerrar una prueba, el registro queda `activa` hasta el siguiente arranque.

## D-007 — Decisiones técnicas del plan de la spec 001 (infra-base)  (2026-12-12 · Aceptada)
**Contexto:** plan de `specs/001-infra-base/plan.md` §6.
**Decisión:**
1. Conexión a BD: `psycopg 3` (`psycopg[binary]`) para PostgreSQL y `PyMongo` síncrono para MongoDB, usados desde
   hilos (`asyncio.to_thread`). Sin ORM ni Motor; ORM y migraciones se deciden en la 002.
2. Contrato REST v1 de salud: `{"estado":"ok|degradado","postgres":"disponible|no_disponible","mongo":"disponible|no_disponible"}`,
   siempre HTTP 200, público y sin detalles internos. Reemplaza al `{"status":"ok"}` del esqueleto.
3. Configuración del frontend en tiempo de ejecución: `/config.json` generado desde `BACKEND_PUBLIC_URL`; sin
   contenedores se usa `environment.apiUrl`.
4. Imágenes fijadas por minor: `python:3.11-slim-bookworm`, `node:24-bookworm-slim`, `postgres:16`, `mongo:7.0`;
   backend instalado desde `requirements.txt` con versiones exactas.
5. Variables obligatorias `POSTGRES_USER/PASSWORD/DB` y `MONGO_USER/PASSWORD/DB`, validadas por compose y por
   `pydantic-settings`; puertos, `BACKEND_PUBLIC_URL` y `CORS_ORIGINS` con valor por defecto.
**Consecuencias:** el backend sin contenedores también necesita esas seis variables (`backend/.env`). Configuración
local: `.env` en la raíz (compose; incluye las variables del frontend) y `backend/.env` (backend sin Docker),
ambos ignorados por git.

## D-006 — Excepciones temporales: sin login y sin proxy TLS en las primeras specs  (2026-12-12 · Aceptada)
**Contexto:** se quiere tener cuanto antes el flujo completo de medición (iniciar → adquirir → guardar → graficar,
specs 001–006), pero la constitución exige login (VI), IDs creados por PostgreSQL (IV) y tráfico cifrado mediante
proxy TLS (VI, VIII).
**Decisión:**
- Hasta que exista la spec de login y roles, PostgreSQL solo guarda un **registro mínimo de la prueba** con su UUID,
  creado al pulsar Iniciar (spec 002). Ese UUID referencia la serie en MongoDB, así que Postgres sigue siendo el dueño
  de los IDs. Iniciar y detener no requieren sesión.
- Hasta que exista la spec del proxy, no hay TLS. El backend y el frontend publican sus puertos **solo en `localhost`**
  (spec 001, RNF-08) y no se usan datos reales de pacientes.
**Consecuencias:** desviación temporal de los principios VI y VIII. La spec de login y la del proxy deben cerrar estas
excepciones; al cerrarlas, se añade una decisión que reemplace a esta.

## D-005 — Cierre de la constitución v1.0  (2026-12-11 · Aceptada)
**Contexto:** decisiones pendientes del borrador 0.2 y contexto clínico del proyecto.
**Decisión:**
- ESP32 como cliente WebSocket del backend (datos + comandos por el mismo canal), sin broker MQTT.
- WiFiManager para configurar WiFi y dirección del backend; reemplaza `apwifieeprommode.h`.
- Roles `admin` y `evaluador`; los pacientes no inician sesión.
- Sin token de dispositivo (un solo ESP32). Riesgo aceptado; mitigación: muestras solo con prueba activa
  iniciada por un usuario autenticado. Token queda como mejora futura.
- Servidor accesible desde internet: proxy con TLS (HTTPS/WSS); bases de datos no expuestas.
- Evaluación = 4 pruebas (ojos abiertos/cerrados × superficie rígida/blanda) de `n` segundos; análisis por ROI.
- ML en dos fases: primero recolección y caracterización; después modelo ONNX en la app (specs propias).
**Consecuencias:** el firmware debe reescribir su conectividad (WiFi + WebSocket). La app es herramienta de
investigación, no de diagnóstico.

## D-004 — Adquisición por WiFi a 10 Hz, PostgreSQL + MongoDB, contenedores y login  (2026-12-11 · Aceptada)
**Contexto:** definición de la constitución.
**Decisión:** el ESP32 envía a 10 Hz por WiFi y la medición se inicia desde el frontend. PostgreSQL guarda usuarios,
pacientes y sesiones; MongoDB guarda las series crudas referenciadas por el ID del paciente/sesión. Todo se levanta
con docker compose usando software gratuito. Acceso web con inicio de sesión.
**Consecuencias:** 10 Hz coincide con el modo por defecto del HX711 (10 SPS), pero limita el contenido en frecuencia
del COP (hasta 5 Hz por Nyquist): el modelo ML debe entrenarse con datos a 10 Hz. Queda pendiente el protocolo ESP32↔backend.

## D-003 — Flujo Spec Driven Development con modelos por fase  (2026-12-11 · Aceptada)
**Contexto:** se necesita trazabilidad (tesis) y uso eficiente de modelos.
**Decisión:** Opus redacta specs, Sonnet sondea y planifica, Haiku implementa tareas atómicas; el agente
principal verifica. Specs en `specs/NNN-slug/`.
**Consecuencias:** las tareas deben ser autocontenidas para que Haiku las ejecute sin contexto global.

## D-002 — Stack: Angular (frontend) + Python/FastAPI (backend) + ONNX Runtime  (2026-12-11 · Aceptada)
**Contexto:** visualización en tiempo real y un modelo ML entrenado para análisis de curvas.
**Decisión:** Angular para la UI; FastAPI por su soporte nativo de WebSocket y async; el modelo se entrena
aparte y se exporta a ONNX para inferencia en el backend.
**Consecuencias:** el backend no depende de frameworks de entrenamiento en ejecución.

## D-001 — Estructura del repositorio y ramas  (2026-12-11 · Aceptada)
**Decisión:** carpetas `firmware/`, `backend/`, `frontend/`; ramas `main` (estable) y `develop` (trabajo).
