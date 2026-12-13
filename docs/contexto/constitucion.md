# Constitución de SwayScan

- **Versión:** 1.1
- **Fecha:** 2026-12-12 (v1.1: lecturas crudas, ver D-009)

Principios no negociables del proyecto. Toda spec, plan y tarea debe cumplirlos.
Cambiarlos requiere una entrada en [decisiones.md](decisiones.md) y subir la versión.

---

## 0. Propósito y dominio
SwayScan es una plataforma de **posturografía estática** para investigación: mide el desplazamiento del
**centro de presión (COP)** de una persona de pie y estudia la curva de estabilidad para caracterizar
patrones asociados a enfermedades.

- **Hardware:** 4 celdas de carga de 50 kg (capacidad total 200 kg), cada una con su HX711, conectadas a un ESP32
  que lee los 4 canales y los envía al backend. Montaje (vista superior): `C3 C2 / C4 C1`.
- **Protocolo de evaluación:** una evaluación = **4 pruebas** de duración configurable (`n` segundos):

  | Prueba | Ojos | Superficie |
  |---|---|---|
  | 1 | Abiertos | Rígida |
  | 2 | Cerrados | Rígida |
  | 3 | Abiertos | Blanda (espuma) |
  | 4 | Cerrados | Blanda (espuma) |

- **Análisis:** sobre la curva COP se define una **región de interés (ROI)** temporal y se extraen características
  (p. ej. área de balanceo, longitud de trayectoria, velocidad media, rangos AP/ML).
- **Fases del proyecto:**
  1. **Recolección y caracterización:** capturar muchas curvas etiquetadas y extraer características (investigación).
  2. **Análisis automático:** un modelo entrenado sobre esas características, exportado a ONNX, analiza
     las nuevas evaluaciones dentro de la app.
- **Uso:** herramienta de **investigación y apoyo**; sus resultados no constituyen un diagnóstico médico
  y la interfaz debe decirlo.

## I. Spec antes que código
- Ninguna funcionalidad se implementa sin `spec.md` aprobada → `plan.md` + `tasks.md` aprobados.
- Flujo: `/spec` (Opus) → `/planificar` (Sonnet) → `/implementar` (Haiku, verificado por el agente principal).
- La persona aprueba al final de cada fase. Excepción: correcciones triviales (typos, un bug de una línea)
  pueden hacerse directo, dejando constancia en el commit.

## II. Arquitectura
```
                         ┌──────────────── docker compose (servidor con acceso a internet) ────────────────┐
ESP32 + 4×HX711 ──WSS──▶ │ Proxy HTTPS ─▶ Backend Python (FastAPI) ──WebSocket──▶ Frontend Angular          │ ◀── navegador
 (10 Hz, WiFiManager)    │                  adquisición, COP, características,   ◀──REST───   (login)       │     (login)
        ◀── comandos ─── │                  ML ONNX, auth                                                   │
                         │                    │                 │                                           │
                         │               PostgreSQL          MongoDB                                        │
                         └──────────────────────────────────────────────────────────────────────────────────┘
```
- **ESP32 ↔ backend:** el ESP32 es **cliente WebSocket** del backend. Por el mismo canal envía muestras
  (10 Hz, 4 canales) y recibe comandos (`iniciar`, `detener`, `tarar`). Sin broker intermedio.
- **Configuración del ESP32:** WiFiManager (portal cautivo) para la red WiFi **y** la dirección del backend
  (IP o dominio). Reemplaza a `apwifieeprommode.h`.
- **El firmware solo adquiere y envía** lecturas **crudas** de cada celda (cuentas del HX711, sin factor ni tara);
  la calibración y el cero se aplican en el backend. No calcula COP ni métricas.
- **La medición se inicia y detiene desde un botón del frontend**: frontend → backend (REST) → ESP32 (comando).
  El ESP32 no transmite si no hay una prueba activa.
- **El backend es la única fuente de verdad**: autenticación, cálculo (COP, características, inferencia) y persistencia.
- **El frontend no calcula**: presenta lo que envía el backend y envía comandos.
- Backend → frontend: WebSocket para tiempo real; REST para todo lo demás.
- Hay **un solo dispositivo** (una plataforma). Soportar varios queda fuera de alcance.
- El Serial USB queda solo para calibración y depuración del firmware.

## III. Contratos explícitos y versionados
- Los contratos viven en `docs/contratos/` (ESP32↔backend, WebSocket, REST, modelo ONNX) y llevan versión.
- Cambiar un contrato exige actualizar **ambos extremos** en la misma feature y subir su versión.
- Contrato Serial v1 (heredado, depuración): `tiempo_ms,celda1_kg,celda2_kg,celda3_kg,celda4_kg,total_kg`.

## IV. Datos y persistencia
- **PostgreSQL**: usuarios, pacientes, evaluaciones, pruebas (condición, duración, ROI), calibraciones,
  características extraídas y resultados del modelo.
- **MongoDB**: series crudas de cada prueba, referenciadas por `paciente_id`, `evaluacion_id` y `prueba_id`
  (UUID generados en PostgreSQL). Postgres es el dueño de esos IDs; Mongo nunca crea pacientes.
- Los datos crudos (los 4 canales, no solo el COP) se guardan **sin modificar**; todo procesamiento
  (COP, ROI, características) es reproducible a partir de ellos.
- Cada prueba registra: condición, duración, calibración usada, versión de firmware y, si aplica, versión del modelo.
- Las etiquetas clínicas (diagnóstico/grupo) de la fase 1 se guardan en PostgreSQL y son las que alimentan el entrenamiento.
- Nunca se generan datos sintéticos sin marcarlos como *SIMULADOS*.
- Los factores de calibración solo cambian tras una calibración física documentada.

## V. Análisis y Machine Learning
- El cálculo de COP, la ROI y la extracción de características son **funciones puras y probadas**, compartidas
  por la app y por el entrenamiento (`backend/app/analysis/` o equivalente), para que ambos usen exactamente lo mismo.
- Entrenamiento (`backend/training/`) separado de la inferencia (`backend/app/ml/`).
- En producción el modelo se usa **solo vía ONNX Runtime**; nada de dependencias de entrenamiento en el servidor.
- Cada `.onnx` va acompañado de una ficha (`<modelo>.json`): versión, dataset, preprocesamiento, características,
  esquema de entrada/salida (10 Hz), métricas de validación.
- La inferencia nunca bloquea el flujo en tiempo real.
- Qué características y qué modelo se usan se define en specs propias (fase 2).

## VI. Seguridad y privacidad
- Acceso a la web **solo con inicio de sesión**. Roles: `admin` (gestiona usuarios) y `evaluador`
  (gestiona pacientes y realiza evaluaciones). Los pacientes no tienen cuenta.
- Contraseñas con hash robusto (bcrypt/argon2), nunca en claro.
- El sistema es accesible desde internet: **todo el tráfico va cifrado** (HTTPS / WSS) mediante un proxy con TLS.
- **Riesgo aceptado:** el ESP32 no se autentica con token (mejora futura). Mitigación mínima: el backend solo
  acepta muestras mientras hay una prueba iniciada por un usuario autenticado, y las descarta en otro caso.
- Los datos personales del paciente viven **solo en PostgreSQL**; en MongoDB solo hay IDs y señales.
- Secretos (contraseñas de BD, clave JWT, WiFi) solo en variables de entorno / `.env`, nunca en el repo
  ni impresos en logs o por Serial.
- Ningún dato real de pacientes se sube al repositorio. Se requiere consentimiento informado de los participantes
  (gestión fuera de la app salvo spec que lo incluya).

## VII. Calidad y pruebas
- Backend: lógica de dominio (parseo, COP, ROI, características, preprocesamiento ML, auth) con tests `pytest`.
  El COP se prueba con casos de carga conocidos (centro y cada esquina).
- Frontend: `npm run build` sin errores; tests de servicios críticos (WebSocket, auth).
- Un cambio no está "hecho" hasta que su criterio de verificación pasa.
- Firmware: todo cambio se verifica en el hardware real antes de usarlo para medir.

## VIII. Infraestructura
- Todo corre con **contenedores** (`docker compose`) y solo con software gratuito/libre: frontend, backend,
  PostgreSQL, MongoDB y proxy HTTPS.
- El servidor tiene acceso a internet; solo el proxy expone puertos (443/80). Las bases de datos nunca se exponen.
- Un comando levanta el entorno completo; la configuración va en `.env` (con `.env.example` en el repo).
- El firmware es lo único fuera de contenedores.

## IX. Simplicidad
- Es una tesis: lo mínimo que cumpla la spec. Sin abstracciones "por si acaso" (YAGNI).

## X. Flujo de git
- `main` estable; trabajo en `develop` o `feature/NNN-slug` desde `develop`.
- Commits pequeños que referencian la spec (`[NNN] mensaje`). Claude no hace commit/push sin pedírselo.

---

## Mejoras futuras (fuera de alcance v1)
- Autenticación del dispositivo ESP32 con token.
- Soporte de varias plataformas simultáneas.
- Frecuencia de muestreo mayor (el HX711 admite 80 SPS).
