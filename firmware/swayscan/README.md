# Firmware SwayScan (`firmware/swayscan/`)

Lee las 4 celdas (HX711) y envía las **cuentas crudas** (sin tara ni factor) siguiendo
[`docs/contratos/esp32-backend-v1.md`](../../docs/contratos/esp32-backend-v1.md) (versión 1.0, D-009).
La calibración, el cero y el COP se calculan en el backend.

| Etapa | Variante | Transporte | Subir |
|---|---|---|---|
| 1 | `usb` (por defecto) | JSON por Serial (COM3, 115200) + puente en la PC | `pio run -e usb -t upload` |
| 2 | `wifi` | WebSocket directo `ws://<backend>/ws/dispositivo` (WiFiManager) | `pio run -e wifi -t upload` |

Los **mensajes son idénticos** en las dos etapas; solo cambia por dónde viajan.

## Etapa 1: protocolo por Serial (para el puente de la PC)

- 115200 baudios, 8N1. **Un mensaje JSON por línea** (`\n`), en los dos sentidos.
- Las líneas del ESP32 que empiezan con `#` son depuración: el puente las **ignora** (no las reenvía).
- El resto de líneas del ESP32 (`presentacion`, `muestra`, `respuesta`) se reenvían tal cual como trama de texto al WebSocket
  `ws://localhost:8000/ws/dispositivo`. Los mensajes del backend (`iniciar`, `detener`, `tarar`) se escriben tal cual en el Serial, seguidos de `\n`.
- **Único mensaje extra, solo USB:** `{"tipo":"presentar"}` (puente → ESP32). El puente lo envía cada vez que abre (o reabre) el
  WebSocket con el backend. El ESP32 detiene cualquier prueba o tara en curso y responde con su `presentacion`, que el puente reenvía
  como primer mensaje (el backend la exige en ≤ 5 s). Este mensaje **no** llega nunca al backend.
- Al abrir el puerto, el CP2102 reinicia el ESP32: el puente debe esperar ~2 s (o hasta la línea `# SwayScan ...`) antes de enviar `presentar`.
- Si el WebSocket se cae, el puente descarta lo que llegue del Serial hasta reconectar y vuelve a enviar `presentar`.

Secuencia típica (valores **SIMULADOS**):

```
PC  → ESP: {"tipo":"presentar"}
ESP → PC : {"tipo":"presentacion","contrato":"1.0","firmware":"swayscan-fw-0.2-usb","origen":"real"}
PC  → ESP: {"tipo":"tarar","id":"c1","lecturas":30}
ESP → PC : {"tipo":"respuesta","id":"c1","resultado":"terminado","vacio_crudo":{"C1":120000.4,"C2":-84999.6,"C3":40000.2,"C4":-15000.1},"lecturas":30}
PC  → ESP: {"tipo":"iniciar","id":"c2","prueba_id":"0b7e3c1a-5f2d-4e8b-9a61-2c4d7e9f0a13"}
ESP → PC : {"tipo":"respuesta","id":"c2","resultado":"aceptado"}
ESP → PC : {"tipo":"muestra","prueba_id":"0b7e3c1a-...","seq":0,"t_ms":51234,"celdas_crudo":{"C1":330000,"C2":-289750,"C3":265000,"C4":-209750},"origen":"real"}
...        (10 por segundo)
PC  → ESP: {"tipo":"detener","id":"c3","prueba_id":"0b7e3c1a-5f2d-4e8b-9a61-2c4d7e9f0a13"}
ESP → PC : {"tipo":"respuesta","id":"c3","resultado":"aceptado"}
```

Reglas del ESP32:
- Solo envía `muestra` entre un `iniciar` aceptado y su `detener`. `seq` empieza en 0 en cada prueba.
- Cada muestra lleva la **última conversión** de cada celda (los 4 HX711 no están sincronizados; un valor puede repetirse entre dos muestras).
- `tarar` se rechaza con una prueba activa; usa como máximo 40 lecturas y se rechaza si en 4.7 s alguna celda no completa las suyas.
- `iniciar` se rechaza durante una tara, o si ya hay otra prueba activa (con el mismo `prueba_id` se acepta de nuevo).

Prueba sin la app: `python probar_usb.py --puerto COM3` (tara + 3 s de muestras + detener).

Puente de la PC que reenvía este protocolo al backend: [scripts/README-puente-usb.md](../../scripts/README-puente-usb.md);
contrato del transporte: [docs/contratos/transporte-usb-v1.md](../../docs/contratos/transporte-usb-v1.md).

## Etapa 2: WiFi

Primera vez (o con **BOOT** pulsado al arrancar) abre la red `SwayScan-config` → `http://192.168.4.1` → elegir la WiFi (2.4 GHz)
y escribir el backend como `ip:puerto` (p. ej. `192.168.1.50:8000`). Se guarda en el ESP32. Nunca se imprime la contraseña.
Requiere que el backend escuche en la red local (hoy está atado a `127.0.0.1`, D-006) y que el simulador esté parado (código 4002).

## Variante PCB: MQTT (`pio run -e mqtt -t upload`, D-016)

Contrato: [`docs/contratos/mqtt-plataforma-v1.md`](../../docs/contratos/mqtt-plataforma-v1.md) 2.0. Escucha
`platforms/{device_uuid}/commands/start|stop` (payload ignorado). Con `start` tara ~2 s (plataforma **vacía**), publica
`…/status/started` y envía `{"timestamp":<millis>,"cell_1_raw":…,…,"cell_4_raw":…}` (lectura − tara) en `…/readings`
a 10 Hz hasta el `stop`. `device_uuid` por defecto: `51394058-c336-4ed8-9cbd-0e59b69688d0`.

Primera vez (o con **BOOT** pulsado al arrancar): red `SwayScan-config` → `http://192.168.4.1` → WiFi, broker, puerto,
usuario y clave MQTT. La clave no se muestra ni se imprime; si se deja vacía se conserva la guardada.
