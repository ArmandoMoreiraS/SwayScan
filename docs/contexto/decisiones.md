# Registro de decisiones (ADR)

Decisiones técnicas duraderas. Una entrada por decisión, la más reciente arriba. No se borran:
si una decisión cambia, se añade una nueva que la reemplaza.

Formato:
```
## D-XXX — Título  (AAAA-MM-DD · Aceptada | Reemplazada por D-YYY)
**Contexto:** … **Decisión:** … **Consecuencias:** …
```

---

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
