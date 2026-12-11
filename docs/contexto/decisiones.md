# Registro de decisiones (ADR)

Decisiones técnicas duraderas. Una entrada por decisión, la más reciente arriba. No se borran:
si una decisión cambia, se añade una nueva que la reemplaza.

Formato:
```
## D-XXX — Título  (AAAA-MM-DD · Aceptada | Reemplazada por D-YYY)
**Contexto:** … **Decisión:** … **Consecuencias:** …
```

---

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
