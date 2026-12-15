# Gobernanza del uso de IA (Claude) — Tesis

Versión 1.0 · 2026-12-11

## 1. Objetivo

Usar Claude como **asistente** en el proyecto sin comprometer la autoría, la integridad de los
datos experimentales ni la seguridad del hardware.

## 2. Usos permitidos ✅

- Explicar código, librerías (HX711, pyserial, matplotlib) y conceptos (COP, calibración).
- Depurar errores y proponer correcciones al firmware y al script de Python.
- Revisar redacción, ortografía y estructura de textos **escritos por la persona autora**.
- Sugerir pruebas, casos de validación y formas de analizar los datos.

## 3. Usos no permitidos ❌

- Generar datos, mediciones o gráficas y presentarlos como resultados experimentales.
- Redactar capítulos o secciones completas de la tesis para entregarlos como propios.
- Inventar referencias bibliográficas: **toda cita se verifica en la fuente original**.
- Compartir contraseñas, credenciales WiFi o datos personales de participantes con la IA.

## 4. Reglas de trabajo

1. **La persona autora revisa y entiende todo cambio** antes de aceptarlo. Si no se puede
   explicar el código, no se integra.
2. **Todo cambio al firmware se prueba en el hardware real** antes de usarlo para medir.
3. Las constantes de calibración solo cambian tras una calibración física documentada.
4. Los cambios hechos con IA se trabajan en `develop` y pasan a `main` solo tras revisión.
5. Las reglas técnicas para Claude están en [CLAUDE.md](CLAUDE.md) y los permisos en
   [.claude/settings.json](.claude/settings.json).

## 5. Integridad académica

- Consultar y cumplir el reglamento de la universidad y las indicaciones del asesor/a sobre IA.
- Declarar el uso de IA en la tesis (p. ej., en la metodología o en agradecimientos). Texto sugerido:

  > *Durante el desarrollo de este trabajo se utilizó el asistente de IA Claude (Anthropic) como
  > apoyo para la depuración de código y la revisión de redacción. Todo el contenido fue revisado,
  > verificado y es responsabilidad de la persona autora.*

## 6. Bitácora de uso de IA

Registrar los usos relevantes (sirve como evidencia ante el asesor/a o el jurado).

| Fecha | Archivo / sección | Qué se pidió | Qué se aceptó / modificó | Verificado en hardware |
|---|---|---|---|---|
| 2026-12-11 | Repositorio | Crear gobernanza de uso de IA | Se crearon `CLAUDE.md`, `GOBERNANZA_IA.md`, `.claude/settings.json` | N/A |
| 2026-12-11 | Repositorio | Inicializar git y reorganizar carpetas | Ramas `main`/`develop`; estructura `firmware/`, `backend/`, `frontend/` | N/A |
| 2026-12-12 | `specs/001-infra-base/`, compose, backend, frontend | Spec, plan e implementación de la infraestructura base (Opus: spec; Sonnet: plan; Haiku: tareas; verificación del agente principal) | Spec 001 aprobada (D-006, D-007); docker compose con Postgres/Mongo, `/health` y estado en el frontend; pruebas Docker T16 confirmadas por la persona | N/A (sin firmware) |
| 2026-12-12 | `specs/002-adquisicion-control/`, backend, `scripts/`, compose | Spec, plan e implementación de adquisición y control (contrato ESP32↔backend v1.0, REST v1.1, migraciones, simulador SIMULADO, verificación E2E) | Spec 002 aprobada (D-008); 124 tests pytest; `scripts/verificar_entorno.py` 49/49 PASA; correcciones del agente principal (alias `http.client`, timeout de salud 2.5 s, nombre de migración fallida, logs del servicio) | N/A (firmware real en spec futura; solo simulador) |
| 2026-12-12 | `specs/002-adquisicion-control/`, contratos, backend, `scripts/` | Enmienda D-009: lecturas crudas del HX711 de 24 bits, calibración asignada por el backend, `tarar` con vacío de 30 lecturas (T32–T44) | Plan y tareas aprobados; 170 tests pytest; `scripts/verificar_entorno.py` 51/51 PASA (F38 y F39 nuevas); revisado por el agente principal | Pendiente: el firmware real (spec 006) debe enviar enteros crudos sin decimales y medir el vacío en ≤ 5 s |
| 2026-12-13 | `specs/003-calibracion-malla/`, backend (`analysis/`, `acquisition/calibracion.py`, API, migraciones 0002/0003), `scripts/` | Spec, plan e implementación de la calibración por software con malla 3×3 (modelo polinómico por posición, validación rápida, REST v1.2, simulador con mecánica SIMULADA, script de laboratorio) | Spec y plan aprobados (D-010, COP 8 mm, estabilidad de la persona 0.5 %); 406 tests pytest; E2E 67/68 y `--solo flujo` 42/42; correcciones del agente principal (forma de datos del repositorio, rutas por tipo de procedimiento, duración del ajuste, salida UTF-8) | Pendiente: primera calibración con la plataforma real (con firmware de crudos, spec 006) |
| 2026-12-13 | `specs/004-puente-usb/`, `specs/005-cop-plotter/`, contratos `transporte-usb-v1` y `ws-stream-v1`, `scripts/puente_usb.py`, backend (`ws/difusor.py`, `ws/stream.py`, `acquisition/servicio.py`), frontend (`features/medicion/`, servicios) | Flujo SDD automático autorizado una vez (D-011): specs, planes (D-012, D-013) e implementación del puente USB y del COP en tiempo real con plotter | 532 tests pytest, 95 tests del frontend, `npm run build` sin errores; E2E 75/77, las 2 fallas repetidas aparte en verde (S06 corregida por el agente principal: el cliente inactivo debe responder al ping del servidor; F22 intermitente de la 002); `--con-puente` U01–U04 en verde | Pendiente: revisión a posteriori de las decisiones por defecto, V-01..V-09 con la placa real y vista de la pantalla en el navegador |
| 2026-12-13 | `specs/002-adquisicion-control/enmienda-reintento.md`, `backend/app/acquisition/servicio.py`, simulador, verificación, contratos | Enmienda D-014: reenvío de un comando sin confirmación (respuestas corruptas por USB con la placa real) | Diagnóstico con la placa (1 de 60 respuestas corrupta); 553 tests pytest; F25/F40 en verde; placa real 25/25 taras con 1 reenvío | Origen físico del ruido sin resolver |
| 2026-12-14/15 | `firmware/swayscan/` (env `mqtt`), `docs/contratos/mqtt-plataforma-v1.md`, D-016 | Firmware de la PCB por MQTT (Mosquitto): portal WiFiManager con broker y UUID, `start`/`stop` sin payload, tara al iniciar, `status/started` vacío, `readings` con crudos tarados a 10 Hz | La persona pidió omitir el backend FastAPI en este camino; se adaptó a la guía de la app (`status/started` de 0 bytes) | Sí: subido a la placa (COM3); sesiones de la app con lecturas guardadas y confirmación de inicio |
| 2026-12-14 | `sens_aprox_mqtt.json`, `firmware/calibracion/resultados/calibracion_aprox_mqtt_20261214.json` | **Calibración con malla de 9 puntos** (A1..A9, pesa 20 lb) + pesa en centro y sobre C2 + persona de 88.7 kg; ajuste +1.9 % con dos pruebas de pie | Aceptada como aproximada; errores documentados en la ficha (COP ~60 mm RMS con pesa, sesgo +20 mm en x con persona) | Sí: capturas reales por MQTT; pendiente verificar la masa de la pesa y repetir con corrección por posición |
| 2026-12-15 | Repo externo `plataforma-fuerzas-cop` (develop, 1be3538 y 3ac9ec9) | Usar en ese backend los factores con signo de la calibración de malla y no guardar el COP por debajo de 20 kg | 16 tests en verde; smoke test MQTT ajustado a una muestra real | Pendiente: merge a main y revisar `vars.CALIBRATION_FACTORS` de production |
