# Puente USB (spec 004)

## 1. Qué es

El puente (`scripts/puente_usb.py`) corre en el PC. Lee el ESP32 por USB (puerto serie) y reenvía sus mensajes al
backend por WebSocket; los comandos del backend (`iniciar`, `detener`, `tarar`) los escribe en el puerto serie.

```
ESP32 -USB- puente (PC) -ws- backend
```

Es el camino de **laboratorio y depuración** de la etapa 1 del firmware (`firmware/swayscan/`, variante USB).
El protocolo está en [docs/contratos/transporte-usb-v1.md](../docs/contratos/transporte-usb-v1.md). El puente no
calcula nada: reenvía las líneas tal cual.

## 2. Requisitos

- Python 3.11.
- El mismo venv del backend (`backend/.venv`). Para instalar las dependencias de los scripts:

  ```bash
  backend/.venv/Scripts/python.exe -m pip install -r scripts/requirements.txt
  ```

  `pyserial` ya no está en el backend: la imagen de Docker del backend no lo necesita. Solo lo usan los scripts de la PC.

## 3. Comando

```bash
python scripts/puente_usb.py [--puerto COM3] [--baudios 115200] [--url ws://localhost:8000/ws/dispositivo]
```

| Argumento | Por defecto | Descripción |
|---|---|---|
| `--puerto` | `COM3` | Puerto serie del ESP32. |
| `--baudios` | `115200` | Velocidad del puerto (8N1). |
| `--url` | `ws://localhost:8000/ws/dispositivo` | WebSocket del backend. Si la URL lleva usuario y clave, la consola no los muestra. |

El puente **no lee `.env` ni variables de entorno**: solo usa los argumentos. Si el backend publicado no está en el
puerto 8000 (ver `BACKEND_PORT` en `.env.example`), ajustar `--url`. Código de salida: `0` al cerrar con Ctrl+C;
`2` si los argumentos no son válidos.

## 4. Antes de arrancar

1. **Cerrar el Monitor Serie del Arduino IDE y `probar_usb.py`.** Ambos abren el mismo puerto (`COM3`) y solo puede
   abrirlo un programa a la vez.
2. **Parar el simulador** (`docker compose --profile simulador rm -sf simulador`, o cerrar el script del simulador).
   Si el simulador está conectado, el backend rechaza al puente con el código `4002`.
3. **Backend levantado** (`docker compose up -d`; `GET /health` debe responder `ok`).

## 5. Qué significa la consola

Cada línea lleva la hora `[HH:MM:SS]`. Las `muestra` y las `presentacion` no se imprimen.

| Línea | Significado |
|---|---|
| `puerto=<p> baudios=<b> url=<u>` | Arranque del puente con la configuración efectiva. |
| `serie abierto <puerto>` | Puerto abierto. Antes de seguir, el puente espera la línea de arranque `# SwayScan` (o 3 s). |
| `serie no disponible: <motivo> (puertos: ...)` | No se puede abrir el puerto. Reintenta cada 2 s. Muestra los puertos que existen. |
| `websocket abierto <url>` | Conectado al backend. El puente envía `presentar` al ESP32 y reenvía su `presentacion`. |
| `websocket cerrado codigo=<c> motivo=<m>` | El backend o la red han cerrado la conexión. Reintenta cada 2 s. |
| `websocket no conecta: <motivo>; reintentando` | El backend no responde. Reintenta cada 2 s. |
| `# <texto>` | Línea de depuración del ESP32. Se muestra, nunca se reenvía. |
| `-> ESP32: <comando>` | Comando del backend escrito en el puerto serie. |
| `<- ESP32: <respuesta>` | Respuesta (`respuesta`) del ESP32 reenviada al backend. |
| `resumen: serie->ws=<n> (muestras=<m>) ws->serie=<n> descartes: sin_backend=<a> antes_presentacion=<b> no_utf8=<c> backend=<d>` | Resumen cada 10 s con los contadores. `descartes` cuenta lo que no se reenvió y por qué. |

## 6. Códigos de cierre del backend

| Código | Motivo | Qué hacer |
|---|---|---|
| `4001` | `version_contrato_incompatible` | El firmware declara un contrato de otra versión mayor. Actualizar el firmware o el backend. |
| `4002` | `dispositivo_ya_conectado` | Ya hay otro dispositivo conectado (el simulador u otro puente). Pararlo; el puente reintenta solo cada 2 s. |
| `4003` | `presentacion_invalida` | No llegó una `presentacion` válida en 5 s. Comprobar que la placa tiene el firmware de la variante USB (`swayscan-fw-0.2-usb`). |

## 7. Cómo se recupera de cada caída

| Caída | Qué hace el puente | Qué hacer |
|---|---|---|
| Backend parado o reiniciado | Cierra el WebSocket y reintenta cada 2 s. | Nada: vuelve a conectar en ≤ 3 s tras arrancar el backend. |
| Cable USB desenchufado o error del puerto | Cierra el WebSocket (el backend registra la desconexión) y reintenta abrir el puerto cada 2 s. | Reenchufar el cable. Al abrir el puerto espera el reinicio del ESP32 y vuelve a presentarse. |
| Puerto ocupado por otro programa | Muestra `serie no disponible` y reintenta. | Cerrar el Monitor Serie o `probar_usb.py`. |
| Botón EN de la placa | La consola muestra `# SwayScan ...`; el puente cierra y reabre el WebSocket. | Nada: el dispositivo vuelve a conectarse. |

## 8. Cómo reconocer la conexión correcta

Con el backend levantado, `GET /estado` (navegador o `curl`) debe mostrar `dispositivo.conectado = true`, con
`origen = "real"` y firmware `swayscan-fw-0.2-usb`. Si aparece `origen = "simulado"`, la conexión es del simulador o
del ESP32 virtual, no de la placa.

## 9. Cierre con Ctrl+C

Ctrl+C deja de reenviar, cierra el WebSocket con código `1000`, cierra el puerto serie, muestra un último resumen y
termina con código `0` en ≤ 2 s, sin traza de error. Después se puede abrir `probar_usb.py --puerto COM3`.

## 10. Comprobación sin hardware

Sin la placa, sin Docker y sin red externa (datos SIMULADOS):

```bash
cd backend
.venv/Scripts/python.exe -m pytest tests/test_puente_*.py tests/test_esp32_virtual.py tests/test_puente_integracion.py -q
```

Opcional, con el entorno Docker levantado: `python scripts/verificar_entorno.py --con-puente`. Añade las filas
U01..U04: un ESP32 virtual **SIMULADO** conectado al puente contra el backend real. Sin la bandera no se ejecuta.

## 11. Verificaciones con la placa real (las hace la persona)

Requisitos previos: entorno levantado con compose, simulador parado, Monitor Serie y `probar_usb.py` cerrados, firmware
`swayscan-fw-0.2-usb` en la placa, plataforma descargada.

| ID | Qué hacer | Resultado esperado |
|---|---|---|
| V-01 | Arrancar el puente con los valores por defecto (`COM3`). | La consola muestra el puerto abierto, la línea `# SwayScan swayscan-fw-0.2-usb (contrato 1.0)`, el WebSocket abierto y `# Presentacion enviada`; ningún secreto. |
| V-02 | Consultar `GET /estado` (o el frontend). | Dispositivo conectado, origen `real`, firmware `swayscan-fw-0.2-usb`, contrato `1.0`. |
| V-03 | Pedir una tara (REST o frontend) con la plataforma vacía. | Termina en ≈ 3 s (como en `probar_usb.py`) y el estado muestra `ultimo_vacio` con 4 valores y `lecturas = 30`. |
| V-04 | Iniciar una prueba, esperar 60 s y detenerla. | El backend acepta ambos comandos; frecuencia medida por el backend entre 9.5 y 10.5 Hz (**Decisión por defecto (D-011)**: ±5 % de los 10 Hz de la constitución; en la PC se midieron 10.05 Hz); `perdidas = 0`, `invalidas = 0`. |
| V-05 | Con una prueba activa, desenchufar el USB 10 s y volver a enchufarlo. | El backend ve la desconexión; tras reenchufar, el puente reabre el puerto y el dispositivo vuelve a aparecer conectado en ≤ 6 s, sin prueba activa en el ESP32. |
| V-06 | Reiniciar el backend (`docker compose restart backend`) con el puente en marcha. | El puente muestra el cierre, reintenta y vuelve a conectar en ≤ 3 s tras arrancar el backend; V-02 vuelve a cumplirse. |
| V-07 | Pulsar el botón EN de la placa con el puente en marcha. | La consola muestra la línea de arranque, el puente reabre el WebSocket y V-02 vuelve a cumplirse. |
| V-08 | Arrancar el simulador con el puente conectado, y luego pararlo. | El simulador es rechazado con `4002` (o, si se arrancó antes, el puente recibe `4002` y lo indica); al pararlo, el puente acaba conectado. |
| V-09 | Pulsar Ctrl+C en el puente y abrir enseguida `probar_usb.py --puerto COM3`. | El puente termina en ≤ 2 s sin traza de error; `probar_usb.py` abre el puerto y pasa. |
