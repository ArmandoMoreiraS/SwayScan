# Plataforma ↔ broker MQTT — versión 2.1 — 2026-12-15

Contrato entre el ESP32 de la plataforma (variante `mqtt` del firmware, `firmware/swayscan/src/main_mqtt.cpp`),
el broker **Mosquitto** y la app de la persona, que publica `start`/`stop` y consume la telemetría.
Lo introduce la decisión D-016. Los ejemplos marcados **SIMULADO** no derivan de mediciones reales.

## 1. Transporte
- MQTT 3.1.1 sobre TCP, puerto 1883, con usuario y clave del broker. **Sin TLS** en v1.0 (riesgo aceptado, D-016).
- `{device_uuid}` = UUID de la plataforma registrado en la base. Plataforma actual: `51394058-c336-4ed8-9cbd-0e59b69688d0`.
- Codificación JSON en UTF-8. QoS 0 en todo, sin retain, sin LWT. Client ID `cop-<device_uuid>`.
- Referencia del backend: `firmware/app y contexto/GUIA_FIRMWARE_COP.md`.

## 2. Tópicos

| Tópico | Sentido | Payload |
|---|---|---|
| `platforms/{device_uuid}/commands/start` | app → ESP32 | cualquiera, normalmente vacío (se ignora) |
| `platforms/{device_uuid}/commands/stop` | app → ESP32 | cualquiera (se ignora) |
| `platforms/{device_uuid}/status/started` | ESP32 → app | **vacío (0 bytes)**, sin retain, al terminar la tara |
| `platforms/{device_uuid}/readings` | ESP32 → app | lectura (sección 3) |

## 3. Lectura (ESP32 → broker)
10 Hz, **solo entre `status/started` y el `stop`**. QoS 0, sin retain. Ejemplo **SIMULADO**:
```json
{"timestamp":1250,"cell_1_raw":83210,"cell_2_raw":84521,"cell_3_raw":81234,"cell_4_raw":85432}
```

| Campo | Tipo | Descripción |
|---|---|---|
| `timestamp` | entero | `millis()` del ESP32: ms desde que se encendió |
| `cell_N_raw` | entero | lectura del HX711 de la celda N **menos la tara**, en cuentas (sin factor de calibración) |

- Montaje (vista superior): `C3 C2 / C4 C1`. kg por celda: `cell_N_raw / s_N` (sensibilidades en `sens_aprox_mqtt.json`).
- Cada lectura lleva la última conversión de cada celda; un valor puede repetirse entre dos lecturas.

## 4. Reglas
- Al recibir `start`, el ESP32 **tara**: media de 20 lecturas por celda (~2 s). **La plataforma debe estar vacía** hasta
  `status/started`. Si alguna celda no da lecturas en 4 s, no hay sesión (solo se avisa por Serial).
- Un `start` con sesión activa vuelve a tarar (gana el último). `stop` detiene la tara o la sesión.
- Si pierde WiFi o MQTT, cierra la sesión y no transmite hasta un nuevo `start`.
- Las lecturas no llevan `device_uuid` ni `session_uuid`: la app los conoce (tópico y sesión que ella misma abrió).

## Cambios
- 1.0 (2026-12-14): versión inicial (D-016).
- 1.1 (2026-12-14): `start` sin payload; el ESP32 ya no exige `user_uuid`/`session_uuid` (la app publica `start` vacío).
- 2.0 (2026-12-14): tópicos de la app: `telemetry` → `readings`, nuevo `status/started`, se retira `status` (online/offline);
  `timestamp` = `millis()`; `cell_N_raw` = lectura menos tara (el ESP32 tara al recibir `start`).
- 2.1 (2026-12-15): `status/started` con payload vacío (el backend rechaza cualquier contenido); Client ID `cop-<uuid>`;
  suscripciones QoS 0; si falla la publicación de `status/started` no se transmite.
