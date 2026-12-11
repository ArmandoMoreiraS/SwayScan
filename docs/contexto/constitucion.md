# Constitución de SwayScan

- **Versión:** 0.2 (BORRADOR — en definición)
- **Fecha:** 2026-12-11

Principios no negociables del proyecto. Toda spec, plan y tarea debe cumplirlos.
Cambiarlos requiere una entrada en [decisiones.md](decisiones.md) y subir la versión.

---

## I. Spec antes que código
- Ninguna funcionalidad se implementa sin `spec.md` aprobada → `plan.md` + `tasks.md` aprobados.
- Flujo: `/spec` (Opus) → `/planificar` (Sonnet) → `/implementar` (Haiku, verificado por el agente principal).
- La persona aprueba al final de cada fase. Excepción: correcciones triviales (typos, un bug de una línea)
  pueden hacerse directo, dejando constancia en el commit.

## II. Arquitectura
```
                        ┌──────────────────── docker compose ────────────────────┐
ESP32 + 4×HX711 ─WiFi─▶ │ Backend Python (FastAPI) ──WebSocket──▶ Frontend Angular│ ◀── navegador (login)
  (10 Hz)        ◀cmd── │   adquisición, COP, ML ONNX, auth        ◀──REST───     │
                        │        │                    │                          │
                        │   PostgreSQL            MongoDB                        │
                        │  usuarios, pacientes,  mediciones crudas               │
                        │  sesiones, resultados  (por id de paciente/sesión)     │
                        └────────────────────────────────────────────────────────┘
```
- **El firmware solo adquiere y envía** datos calibrados a 10 Hz y obedece comandos (iniciar, detener, tarar).
  No calcula COP ni métricas.
- **La medición se inicia y detiene desde un botón del frontend**: frontend → backend (REST) → ESP32 (comando).
  El ESP32 no transmite si no hay una sesión activa.
- **El backend es la única fuente de verdad**: autenticación, cálculo (COP, métricas, inferencia) y persistencia.
- **El frontend no calcula**: presenta lo que envía el backend y envía comandos.
- Backend → frontend: WebSocket para tiempo real; REST para todo lo demás.
- El Serial USB queda solo para calibración y depuración del firmware.

## III. Contratos explícitos y versionados
- Los contratos viven en `docs/contratos/` (ESP32↔backend, WebSocket, REST, modelo ONNX) y llevan versión.
- Cambiar un contrato exige actualizar **ambos extremos** en la misma feature y subir su versión.
- Contrato Serial v1 (heredado, depuración): `tiempo_ms,celda1_kg,celda2_kg,celda3_kg,celda4_kg,total_kg`.

## IV. Datos y persistencia
- **PostgreSQL**: datos relacionales — usuarios (admin, …), pacientes, sesiones, calibraciones, resultados del modelo.
- **MongoDB**: series crudas de cada medición, referenciadas por `paciente_id` y `sesion_id` (UUID generados en
  PostgreSQL). Postgres es el dueño de esos IDs; Mongo nunca crea pacientes.
- Los datos crudos se guardan **sin modificar**; todo procesamiento es reproducible a partir de ellos.
- Cada sesión registra: calibración usada, versión de firmware, versión del modelo y parámetros.
- Nunca se generan datos sintéticos sin marcarlos como *SIMULADOS*.
- Los factores de calibración solo cambian tras una calibración física documentada.

## V. Machine Learning
- Entrenamiento (`backend/training/`) separado de la inferencia (`backend/app/ml/`).
- En producción el modelo se usa **solo vía ONNX Runtime**; nada de dependencias de entrenamiento en el servidor.
- Cada `.onnx` va acompañado de una ficha (`<modelo>.json`): versión, dataset, preprocesamiento,
  esquema de entrada/salida (incluida la frecuencia de 10 Hz), métricas de validación.
- El preprocesamiento de inferencia debe ser **idéntico** al de entrenamiento (código compartido y probado).
- La inferencia nunca bloquea el flujo en tiempo real.

## VI. Seguridad y privacidad
- Acceso a la web **solo con inicio de sesión**; contraseñas con hash robusto (bcrypt/argon2), nunca en claro.
- Los datos personales del paciente viven **solo en PostgreSQL**; en MongoDB solo hay IDs y señales.
- Secretos (contraseñas de BD, clave JWT, WiFi) solo en variables de entorno / `.env`, nunca en el repo
  ni impresos en logs o por Serial.
- Ningún dato real de pacientes se sube al repositorio.

## VII. Calidad y pruebas
- Backend: lógica de dominio (parseo, COP, métricas, preprocesamiento ML, auth) con tests `pytest`; el cálculo de
  COP se prueba con casos de carga conocidos (centro, cada esquina).
- Frontend: `npm run build` sin errores; tests de servicios críticos (WebSocket, auth).
- Un cambio no está "hecho" hasta que su criterio de verificación pasa.
- Firmware: todo cambio se verifica en el hardware real antes de usarlo para medir.

## VIII. Infraestructura
- Todo corre con **contenedores** (`docker compose`), solo con software gratuito/libre.
- Un comando levanta el entorno completo; la configuración va en `.env` (con `.env.example` en el repo).
- El firmware es lo único fuera de contenedores.

## IX. Simplicidad
- Es una tesis: lo mínimo que cumpla la spec. Sin abstracciones "por si acaso" (YAGNI).

## X. Flujo de git
- `main` estable; trabajo en `develop` o `feature/NNN-slug` desde `develop`.
- Commits pequeños que referencian la spec (`[NNN] mensaje`). Claude no hace commit/push sin pedírselo.

---

## Decisiones pendientes para cerrar la v1.0
- [ACLARAR] **Protocolo ESP32 ↔ backend por WiFi.** Opciones:
  (a) el ESP32 abre un WebSocket como cliente hacia el backend: bidireccional, sin componentes extra;
  (b) MQTT con un broker Mosquitto en un contenedor: estándar IoT, desacopla el dispositivo, un servicio más.
  Recomendación: (a) por simplicidad, salvo que se prevean varias plataformas.
- [ACLARAR] **Configuración WiFi del ESP32.** Seguir con `apwifieeprommode.h` (portal propio) o pasar a
  WiFiManager (portal maduro). Además: cómo descubre el ESP32 la IP del backend (configurada en el portal o mDNS).
- [ACLARAR] **Roles.** ¿Solo administradores/evaluadores inician sesión, o los pacientes también?
- [ACLARAR] **Qué analiza el modelo ML.** Entrada (ventana de COP, señales crudas, duración de la prueba)
  y salida (clasificación, puntuación, …). Puede quedar para su propia spec.
