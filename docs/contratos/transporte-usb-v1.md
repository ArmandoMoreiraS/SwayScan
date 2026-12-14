# Transporte USB (firmware ↔ puente) — versión 1.0 — 2026-12-13

Contrato del tramo **Serial USB** entre el ESP32 (variante `usb` del firmware, `firmware/swayscan/`) y el
puente `scripts/puente_usb.py` que corre en la PC. El puente reenvía los mensajes al backend por WebSocket
(`ws://<backend>/ws/dispositivo`). Es la **etapa 1** del firmware; la etapa 2 (WiFi directo) no usa este documento.

Los ejemplos de este documento que llevan la marca **SIMULADO** son mensajes de prueba: no representan a una persona
ni derivan de mediciones reales.

## 1. Transporte

- **Serial:** 115200 baudios, 8N1.
- **Formato:** un mensaje JSON por línea, terminada en `\n`, en los dos sentidos. El ESP32 puede terminar la línea
  con `\r\n`; el puente lo tolera y elimina `\r\n` antes de reenviar.
- **Codificación:** UTF-8. Una línea que no sea UTF-8 válido se descarta y se cuenta (sección 6).

## 2. Líneas de depuración

- Las líneas del ESP32 que empiezan por `#` son **depuración**. El puente las muestra en consola y **nunca** las reenvía.
- Línea de arranque (la emite el ESP32 al iniciar, y de nuevo tras un reinicio):

```
# SwayScan <firmware> (contrato <v>)
```

  Ejemplo **SIMULADO**: `# SwayScan swayscan-fw-0.2-usb (contrato 1.0) SIMULADO`.
- El puente usa esa línea para saber que el ESP32 ya arrancó (sección 5).

## 3. Mensajes

- Los mensajes del contrato ESP32 ↔ backend 1.0 viajan **sin cambios** en los dos sentidos: `presentacion`, `muestra`
  y `respuesta` (ESP32 → backend) y `iniciar`, `detener`, `tarar` (backend → ESP32). Ver
  [esp32-backend-v1.md](esp32-backend-v1.md), secciones 3 y 4.
- El puente reenvía cada línea del ESP32 que no sea `#` ni vacía como **una trama de texto** del WebSocket, sin modificarla.
- El puente escribe cada comando del backend tal cual en el Serial, seguido de `\n`.

## 4. Mensaje propio del transporte

- `{"tipo":"presentar"}` seguido de `\n`: **puente → ESP32**, nunca llega al backend.
- Efecto en el ESP32: detiene la prueba activa o la tara en curso y responde con su `presentacion`.
- El puente lo envía cada vez que abre (o reabre) el WebSocket con el backend.

## 5. Secuencia

1. Al abrir el puerto serie, el CP2102 reinicia el ESP32.
2. El puente espera la línea `# SwayScan` **o** 3 s, lo que ocurra antes. Mientras espera, lee y muestra las líneas `#`
   pero no reenvía nada.
3. El puente abre el WebSocket con el backend. Si no conecta, reintenta cada 2 s (sin reabrir el serie).
4. Tras abrir el WebSocket, el puente envía `presentar` por Serial.
5. El puente descarta todo lo que llegue del ESP32 hasta recibir la `presentacion`.
6. Desde la `presentacion` en adelante, el reenvío es **1:1** en los dos sentidos.

Secuencia típica (valores **SIMULADOS**, transcrita del README del firmware):

```
PC  → ESP: {"tipo":"presentar"}
ESP → PC : {"tipo":"presentacion","contrato":"1.0","firmware":"swayscan-fw-0.2-usb","origen":"simulado"}
PC  → ESP: {"tipo":"tarar","id":"c1","lecturas":30}
ESP → PC : {"tipo":"respuesta","id":"c1","resultado":"terminado","vacio_crudo":{"C1":120000.4,"C2":-84999.6,"C3":40000.2,"C4":-15000.1},"lecturas":30}
PC  → ESP: {"tipo":"iniciar","id":"c2","prueba_id":"0b7e3c1a-5f2d-4e8b-9a61-2c4d7e9f0a13"}
ESP → PC : {"tipo":"respuesta","id":"c2","resultado":"aceptado"}
ESP → PC : {"tipo":"muestra","prueba_id":"0b7e3c1a-...","seq":0,"t_ms":51234,"celdas_crudo":{"C1":330000,"C2":-289750,"C3":265000,"C4":-209750},"origen":"simulado"}
...        (10 por segundo)
PC  → ESP: {"tipo":"detener","id":"c3","prueba_id":"0b7e3c1a-5f2d-4e8b-9a61-2c4d7e9f0a13"}
ESP → PC : {"tipo":"respuesta","id":"c3","resultado":"aceptado"}
```

## 6. Reglas del puente

- **Descartes** (se cuentan, no se reenvían):
  - `sin_backend`: mensaje del ESP32 recibido mientras no hay WebSocket abierto (no hay colas: lo que llega se pierde).
  - `antes_presentacion`: mensaje del ESP32 recibido con WebSocket abierto pero antes de la `presentacion`.
  - `no_utf8`: línea que no decodifica como UTF-8.
  - `backend`: trama del backend que no es texto o que contiene salto de línea (no se escribe en el Serial).
- Sin backend no hay colas: el puente no guarda muestras para enviarlas más tarde.
- El mensaje `presentar` nunca se reenvía al backend: lo genera el puente y solo va al ESP32.
- **Líneas de más de 511 caracteres:** el ESP32 las ignora y lo indica con una línea `#`. El puente no las reenvía.
- El ESP32 solo envía `muestra` entre un `iniciar` aceptado y su `detener`; el puente no añade ni quita datos.

## 7. Versiones y cambios

- La versión es la cadena `"MAYOR.MENOR"`. Cambio **mayor**: rompe la compatibilidad. Cambio **menor**: solo añade campos
  opcionales o mensajes que el receptor ignora.
- Un cambio de este contrato exige actualizar el firmware y el puente en la misma feature y subir su versión.

Cambios:

- **1.0 (2026-12-13):** primera versión. Transcrita del README del firmware (etapa 1, `firmware/swayscan/README.md`),
  sin cambios de comportamiento. Define el transporte, las líneas `#`, el mensaje `presentar`, la secuencia de
  arranque y las reglas de descarte del puente.
