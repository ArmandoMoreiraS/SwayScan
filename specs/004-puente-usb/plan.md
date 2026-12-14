# Plan 004 — Puente USB entre el ESP32 (Serial) y el backend (WebSocket)

- **Spec:** [spec.md](spec.md) (aprobada 2026-12-13, excepción de flujo D-011)
- **Fecha:** 2026-12-13
- **Estado:** propuesto (D-011: sin aprobación intermedia; las decisiones de §6 se revisan a posteriori)

## 1. Enfoque
- **Un solo script de la PC, `scripts/puente_usb.py`, solo con `asyncio` + `websockets` + `pyserial`.** Reenvío 1:1 sin lógica
  de dominio: lee `tipo` solo para esperar la `presentacion` y contar muestras. Sin clases base ni capas (constitución IX).
- **Testeable sin hardware por inyección de dependencias:** `Puente` recibe dos fábricas, `abrir_serie(config) -> Serie` y
  `conectar_ws(url) -> Ws`, más `salida` (función que imprime), `reloj` y `parar` (un `asyncio.Event`). Los tests pasan falsos en
  memoria (`SerieFalso`, `WsFalso`, `ConectorWsFalso` en `backend/tests/falsos_puente.py`); producción pasa `pyserial` y
  `websockets.asyncio.client.connect`. **`import serial` es perezoso** (solo dentro de la fábrica real y de la lista de puertos):
  los tests y la verificación E2E no necesitan `pyserial`.
- **Estructura de ejecución (una sesión de serie contiene sesiones de WebSocket):**
  ```
  ejecutar(parar):
    mientras no parar:
      serie = abrir_serie()                      # OSError -> avisar (con lista de puertos) y reintentar cada 2 s  (RF-12)
      esperar_reinicio(serie)                    # lee hasta "# SwayScan" o 3 s; lo leído no se reenvía          (RF-03)
      lector = tarea leer_serie(serie)           # lee líneas SIEMPRE mientras el serie esté abierto (RF-08, RF-09)
      gestor = tarea gestionar_ws(serie)         # conecta WS (reintento 2 s), envía presentar, recibe comandos   (RF-02, 04, 07, 11)
      esperar a: parar | lector falla (serie caído) | gestor falla (escritura en serie falla)
      cancelar las tareas; cerrar WS (1000 si fue Ctrl+C, 1001 si fue caída del serie); cerrar serie
    resumen final; devolver 0
  ```
  - `leer_serie` lee con `await asyncio.to_thread(serie.readline)` (timeout de lectura 0.1 s en `pyserial`; `b""` = sin datos).
    Cada línea: decodifica UTF-8 estricto (si falla -> `no_utf8`); quita `\r\n`; vacía -> se ignora; empieza por `#` -> consola
    (y si empieza por `# SwayScan` con WS abierto -> `self._reiniciar.set()`, RF-13); si no hay WS -> `sin_backend`; si hay WS pero
    aún no se presentó -> espera `tipo == "presentacion"` y descarta el resto (`antes_presentacion`); si no, `ws.send(texto)`.
  - `gestionar_ws` repite: `ws = await conectar_ws(url)` (error o rechazo -> mensaje por cambio de causa, `sleep(reintento_s)`);
    publica `self._ws`, `self._presentado = False`, escribe `{"tipo":"presentar"}\n` en el serie; bucle `async for trama in ws`:
    texto sin `\n` ni `\r` interno -> `serie.write(texto.encode()+b"\n")`; binario o con salto -> `desc_backend`. Cuando el WS se
    cierra (o `_reiniciar` se activa) limpia `self._ws`, muestra código y motivo (`ws.close_code`, `ws.close_reason`; aviso
    específico para 4002 y 4003) y vuelve a empezar tras `reintento_s`.
  - Errores de escritura/lectura del serie (`OSError`, `serial.SerialException` es subclase de `OSError`) -> la sesión de serie
    termina y el bucle externo reabre (RF-12).
  - Mientras el WS está caído **no hay colas**: lo que llega se descarta y cuenta (RF-09, RNF-05).
- **Cierre limpio:** `main()` instala `signal.signal(SIGINT, ...)` que hace `loop.call_soon_threadsafe(parar.set)` (funciona en
  Windows, donde `loop.add_signal_handler` no existe). Las tareas se cancelan, el WS se cierra con `1000`, el serie se cierra y
  el código de salida es 0. En los tests se activa `parar` directamente; la señal real queda en V-09 y en la integración (T16, con
  `signal.raise_signal` solo si es fiable en CI local; si no, V-09).
- **Dependencias de los scripts (RF-21):** archivo nuevo **`scripts/requirements.txt`** con `pyserial==3.5` y `websockets==17.4`
  (mismas versiones que hoy en `backend/requirements.txt`; licencias BSD y BSD-3). Se instalan en el **mismo venv del backend**
  de la PC (`backend/.venv`), que ya trae `pytest`, `websockets` y `ruff`: `pip install -r scripts/requirements.txt`. Se **retira
  `pyserial`** de `backend/requirements.txt` y `backend/pyproject.toml` (nadie en `backend/app/` lo importa; `serial_reader.py`
  solo lo menciona en un comentario). `websockets` se queda en el backend (lo trae `uvicorn[standard]`, ya fijado). La imagen
  del backend no gana nada y pierde `pyserial`.
- **Dónde corren las pruebas del puente:** en **`backend/tests/`** con `pytest` desde `backend/` (misma vía que
  `test_mecanica_simulada.py`, que ya carga `scripts/simulador_esp32.py`). Evita `pytest.ini` nuevos o una segunda carpeta de tests
  y entra en `testpaths = ["tests"]` y en `ruff check app tests`. `falsos_puente.py` añade `scripts/` a `sys.path` y los tests
  hacen `import puente_usb`. No exigen `pyserial` (import perezoso) ni Docker ni red externa (un test usa un servidor
  `websockets` en `127.0.0.1` con puerto 0). Los 406 tests actuales no se tocan; la suma nueva es aditiva.
- **ESP32 virtual (RF-18):** `scripts/verificacion/esp32_virtual.py`, `Esp32Virtual` implementa la interfaz `Serie` (hilo propio,
  `queue.Queue`) y habla el protocolo USB 1.0: línea `# SwayScan swayscan-fw-0.2-usb (contrato 1.0) SIMULADO` al abrir,
  `presentar` -> `presentacion` con `origen:"simulado"`, `tarar` -> `respuesta terminado` (≈ 0.3 s, valores SIMULADOS fijos),
  `iniciar` -> `aceptado` y `muestra` a 10 Hz con `seq` desde 0, `detener` -> `aceptado`. Reutilizable por los tests (con servidor
  local) y por la verificación (contra el backend real). No importa el simulador de la 002 (el protocolo es distinto: línea
  a línea sobre un serie).
- **Verificación E2E opcional (RF-18):** grupo nuevo `scripts/verificacion/grupo_puente.py` con filas `U01..U04` (+ `U05` limpieza),
  que `verificar_entorno.py` ejecuta **solo con `--con-puente`** (sin la bandera, el resultado sigue siendo de 68 filas). `Tabla`
  gana soporte para `OMITIDA` (cuenta como no fallo). Cambios en lo existente: mínimos y aditivos (§2).
- **No se tocan:** `backend/app/`, REST, `ws/stream`, frontend, firmware (salvo el enlace en `firmware/swayscan/README.md`),
  contrato ESP32↔backend 1.0, migraciones, `.env*`, `docker-compose.yml`, `Dockerfile` (solo cambia su `requirements.txt`).

## 2. Componentes afectados
| Capa | Archivo / módulo | Cambio |
|---|---|---|
| docs | `docs/contratos/transporte-usb-v1.md` | crear (contrato 1.0 del transporte USB, transcrito del README del firmware) |
| docs | `docs/contratos/esp32-backend-v1.md` | modificar: una línea que enlaza al transporte USB (sin cambiar versión) |
| docs | `firmware/swayscan/README.md` | modificar: enlaces al contrato USB y al README del puente (sin tocar código) |
| docs | `scripts/README-puente-usb.md` | crear |
| docs | `README.md` (raíz) | modificar: sección breve de uso del puente y de `--con-puente` |
| scripts | `scripts/puente_usb.py` | crear |
| scripts | `scripts/requirements.txt` | crear |
| scripts | `scripts/verificacion/esp32_virtual.py` | crear |
| scripts | `scripts/verificacion/grupo_puente.py` | crear |
| scripts | `scripts/verificacion/nucleo.py` | modificar: `Tabla.omitir(...)` e impresión `OMITIDA` |
| scripts | `scripts/verificar_entorno.py` | modificar: bandera `--con-puente`, ejecutar `grupo_puente`, docstring |
| backend | `backend/requirements.txt`, `backend/pyproject.toml` | modificar: retirar `pyserial` |
| backend | `backend/tests/falsos_puente.py` | crear (falsos y utilidades) |
| backend | `backend/tests/test_puente_helpers.py`, `test_puente_reenvio.py`, `test_puente_ciclo.py`, `test_puente_consola.py`, `test_puente_rendimiento.py`, `test_esp32_virtual.py`, `test_puente_integracion.py` | crear |
| backend | `backend/app/`, REST, WS, migraciones, Dockerfile, compose | no se tocan |
| firmware / frontend | — | no se tocan (salvo el enlace de README) |

## 3. Contratos

### 3.1 Transporte USB 1.0 (nuevo, documentado en `docs/contratos/transporte-usb-v1.md`)
Transcripción literal del protocolo ya implementado (README del firmware, etapa 1); no cambia nada:
- 115200 baudios, 8N1. Un mensaje JSON por línea terminada en `\n`, en los dos sentidos. El ESP32 puede terminar con `\r\n`.
- Líneas del ESP32 que empiezan por `#`: depuración, nunca se reenvían. La línea de arranque es `# SwayScan <firmware> (contrato <v>)`.
- Resto de líneas del ESP32 (`presentacion`, `muestra`, `respuesta`): mensajes del contrato ESP32↔backend 1.0, una trama de texto cada una.
- Backend → ESP32: tramas de texto del contrato (`iniciar`, `detener`, `tarar`) más `\n`.
- Único mensaje propio del transporte (puente → ESP32, nunca al backend): `{"tipo":"presentar"}\n`. El ESP32 detiene prueba/tara en
  curso y responde con `presentacion`.
- Abrir el puerto reinicia el ESP32 (CP2102): esperar la línea `# SwayScan` o 3 s. Líneas de más de 511 caracteres: el ESP32 las ignora
  y lo indica con una línea `#`.
- Cambios: mayor = rompe la compatibilidad; menor = aditivo.

### 3.2 Interfaz de línea de comandos y constantes (`scripts/puente_usb.py`)
```
python scripts/puente_usb.py [--puerto COM3] [--baudios 115200] [--url ws://localhost:8000/ws/dispositivo]
```
Constantes de módulo: `PUERTO_DEFECTO = "COM3"`, `BAUDIOS_DEFECTO = 115200`, `URL_DEFECTO = "ws://localhost:8000/ws/dispositivo"`,
`ESPERA_REINICIO_S = 3.0`, `REINTENTO_S = 2.0`, `RESUMEN_S = 10.0`, `LECTURA_TIMEOUT_S = 0.1`,
`PRESENTAR = '{"tipo":"presentar"}'`, `MARCA_ARRANQUE = "# SwayScan"`.
No lee `os.environ`, `dotenv` ni `.env` (RF-01). Código de salida: 0 (cierre con Ctrl+C), 2 (argumentos inválidos, el de `argparse`).

### 3.3 Firmas internas (`scripts/puente_usb.py`)
```python
@dataclass(frozen=True)
class Config:
    puerto: str = PUERTO_DEFECTO; baudios: int = BAUDIOS_DEFECTO; url: str = URL_DEFECTO
    espera_reinicio_s: float = ESPERA_REINICIO_S; reintento_s: float = REINTENTO_S; resumen_s: float = RESUMEN_S

class Serie(Protocol):                      # lo que el puente necesita de un puerto serie (pyserial lo cumple)
    def readline(self) -> bytes             # b"" si vence el timeout sin datos; OSError si el puerto falla
    def write(self, datos: bytes) -> object # OSError si falla
    def close(self) -> None

class Ws(Protocol):                         # lo que necesita de un WebSocket (websockets.asyncio.client.ClientConnection lo cumple)
    close_code: int | None; close_reason: str | None
    async def send(self, mensaje: str) -> None
    async def close(self, code: int = 1000, reason: str = "") -> None
    def __aiter__(self) -> AsyncIterator[str | bytes]     # lanza websockets.exceptions.ConnectionClosed al caer

AbrirSerie = Callable[[Config], Serie]      # lanza OSError si el puerto no está disponible
ConectarWs = Callable[[str], Awaitable[Ws]] # lanza OSError / websockets.exceptions.WebSocketException si no conecta

@dataclass
class Contadores:
    serie_a_ws: int = 0; ws_a_serie: int = 0; muestras: int = 0
    desc_sin_backend: int = 0; desc_antes_presentacion: int = 0; desc_no_utf8: int = 0; desc_backend: int = 0
    def a_dict(self) -> dict[str, int]

def limpiar_url(url: str) -> str                                  # quita usuario:clave@ del netloc; el resto igual
def clasificar_linea(datos: bytes) -> tuple[str, str]             # ("vacia"|"no_utf8"|"depuracion"|"mensaje", texto sin \r\n)
def tipo_de(texto: str) -> str | None                             # json.loads(texto)["tipo"] o None si no es JSON/objeto/str
def formato_resumen(c: Contadores, hora: str) -> str             # una línea, sin contenido de mensajes
def construir_parser() -> argparse.ArgumentParser
def abrir_serie_real(config: Config) -> Serie                     # import serial perezoso; Serial(puerto, baudios, timeout=LECTURA_TIMEOUT_S)
async def conectar_ws_real(url: str) -> Ws                        # websockets.asyncio.client.connect(url, open_timeout=3, ping_interval=None)
def puertos_disponibles() -> list[str]                            # solo nombres; [] si no se puede listar o falta pyserial

class Puente:
    def __init__(self, config: Config, abrir_serie: AbrirSerie, conectar_ws: ConectarWs,
                 salida: Callable[[str], None] = print, reloj: Callable[[], float] = time.monotonic,
                 ahora: Callable[[], datetime] = datetime.now): ...
    contadores: Contadores
    async def ejecutar(self, parar: asyncio.Event) -> int            # devuelve 0

def main(argv: list[str] | None = None, abrir_serie: AbrirSerie = abrir_serie_real,
         conectar_ws: ConectarWs = conectar_ws_real) -> int
```
Reglas de la consola (`salida`, una línea cada una, prefijo `[HH:MM:SS]` de `ahora()`): eventos (`serie abierto <puerto>`,
`serie no disponible: <motivo> (puertos: COM4, COM5)`, `websocket abierto <url limpia>`, `websocket cerrado codigo=<c> motivo=<m>`,
`reintentando...` solo al cambiar la causa), `# <línea del ESP32>`, `-> ESP32: <comando>`, `<- ESP32: <respuesta>` (solo `respuesta`),
y cada `resumen_s`: `resumen: serie->ws=<n> (muestras=<m>) ws->serie=<n> descartes: sin_backend=<a> antes_presentacion=<b> no_utf8=<c> backend=<d>`.
Las `muestra` y `presentacion` no se imprimen. Cualquier texto con la URL usa `limpiar_url`. Para 4002 se añade
`(hay otro dispositivo conectado, p. ej. el simulador)` y para 4003 `(no llegó una presentación válida; ¿el firmware es la variante usb?)`.

### 3.4 `Esp32Virtual` (`scripts/verificacion/esp32_virtual.py`, todo SIMULADO)
```python
class Esp32Virtual:                          # cumple Serie
    def __init__(self, intervalo_s: float = 0.1, retardo_tara_s: float = 0.3, origen: str = "simulado"): ...
    def readline(self) -> bytes              # espera hasta 0.05 s; b"" si no hay línea; lanza OSError si `caer()` fue llamado
    def write(self, datos: bytes) -> int     # procesa líneas completas: presentar | tarar | iniciar | detener
    def close(self) -> None                  # detiene el hilo de muestras
    def caer(self) -> None                   # simula cable desenchufado: readline/write lanzan OSError
    def reiniciar(self) -> None              # vuelve a emitir la línea de arranque, sin prueba activa
    lineas_recibidas: list[str]              # lo que el ESP32 virtual ha recibido (para pruebas)
```
Línea de arranque: `# SwayScan swayscan-fw-0.2-usb (contrato 1.0) SIMULADO`; presentación `{"tipo":"presentacion","contrato":"1.0",
"firmware":"swayscan-fw-0.2-usb","origen":"simulado"}`; muestra `{"tipo":"muestra","prueba_id":…,"seq":n,"t_ms":…,
"celdas_crudo":{"C1":330000,"C2":-289750,"C3":265000,"C4":-209750},"origen":"simulado"}` (valores inventados, SIMULADOS);
`tarar` -> `{"tipo":"respuesta","id":…,"resultado":"terminado","vacio_crudo":{"C1":120000.4,"C2":-84999.6,"C3":40000.2,"C4":-15000.1},
"lecturas":30}`. `presentar` detiene la prueba activa. Los JSON se emiten con `json.dumps(..., separators=(",", ":"))`.

### 3.5 Falsos de prueba (`backend/tests/falsos_puente.py`)
```python
class SerieFalso:        # cumple Serie
    def __init__(self, timeout_s: float = 0.01): ...
    def meter(self, *lineas: bytes|str) -> None     # encola lo que "emite el ESP32" (añade \n)
    def meter_en(self, retardo_s: float, linea) -> None     # lo encola tras un retardo (hilo)
    def fallar(self) -> None                        # a partir de ahora readline/write lanzan OSError
    escrito: list[bytes]; cerrado: bool; instantes_escritura: list[float]
class WsFalso:           # cumple Ws; recibe de `meter_comando(texto|bytes)` y registra lo enviado
    enviados: list[str]; instantes_envio: list[float]; cerrado_con: tuple[int, str] | None
    def meter_comando(self, trama: str | bytes) -> None
    def cerrar_desde_backend(self, codigo: int, motivo: str = "") -> None   # el iterador lanza ConnectionClosed (websockets.frames.Close)
class ConectorWsFalso:   # cumple ConectarWs; guion de intentos
    def __init__(self, guion: list[str | Exception] = ()): ...   # "ok" abre un WsFalso nuevo; una Exception se lanza; al agotarse, "ok"
    conexiones: list[WsFalso]; intentos: int; instantes: list[float]
async def esperar(cond: Callable[[], bool], timeout_s: float = 2.0) -> bool
```
`cargar_puente()` no hace falta: el módulo inserta `scripts/` en `sys.path` y los tests hacen `import puente_usb`.
Todos los textos de los tests llevan la marca `SIMULADO` en un comentario o en el nombre del dato.

## 4. Estrategia de pruebas
- **Unitarias (`pytest` desde `backend/`, sin hardware, Docker ni red externa; escritas antes de la implementación):**
  - `test_puente_helpers.py` (RF-01, RF-15, RF-08, RF-10): valores por defecto del parser y de las constantes; `limpiar_url` con
    usuario/clave; `clasificar_linea` (vacía, `#`, no UTF-8, mensaje con `\r\n`); `tipo_de`; `formato_resumen`; el código fuente
    no contiene `os.environ`, `getenv`, `dotenv` ni `.env` (búsqueda de texto en `puente_usb.py`).
  - `test_puente_reenvio.py` (RF-04 a RF-10): presentar exactamente una vez por apertura del WS y nunca hacia el WS; descarte hasta la
    `presentacion` (byte a byte); 100 líneas SIMULADAS idénticas y en orden con `#` y vacías intercaladas; comandos escritos tal cual
    + `\n`; binaria y salto de línea descartadas (2); `#` solo a la consola; descarte sin backend (20 muestras, sin reenvío tardío);
    no UTF-8 descartada y contada.
  - `test_puente_ciclo.py` (RF-02, RF-03, RF-11, RF-12, RF-13, RF-16): no abre WS si el serie falla; espera de reinicio (0.5 s -> abre
    < 1 s; sin línea -> 3 s ± 0.2 con `espera_reinicio_s` real de 3.0 en un único test y constante comprobada); rechazos 3 veces y
    conexión a la cuarta (con `reintento_s=0.2`); códigos 4001/4002/4003 con aviso; caída del serie cierra el WS < 1 s y se reabre;
    reinicio por `# SwayScan` con WS abierto; Ctrl+C simulado (`parar.set()`) ≤ 2 s, código 0, WS cerrado con 1000, serie cerrado,
    sin escrituras posteriores; también con serie y backend caídos.
  - `test_puente_consola.py` (RF-01, RF-14, RF-15): resumen periódico (con `resumen_s` corto) sin contenido de `muestra` y con contadores
    iguales a los del WS falso; eventos con hora; `--url` con `usuario:clave` no deja rastro; lista de puertos en el aviso (con `puertos_disponibles` parcheado).
  - `test_puente_rendimiento.py` (RNF-01, RNF-02, RNF-05): latencia p95 < 20 ms y máx < 100 ms con 10 msg/s (**escalado**: 6 s, 60
    mensajes; constante `DURACION_S` al inicio del archivo para subirla a 60 s a mano); 6000 muestras SIMULADAS seguidas sin
    perdidas, duplicados ni reordenamiento (a velocidad máxima, no a 10 Hz reales: prueba la lógica, no el reloj); memoria con
    `tracemalloc` (crecimiento < 10 MB entre 600 y 6000 mensajes) y sin cola con WS caído.
  - `test_esp32_virtual.py`: protocolo completo (arranque, presentar, tarar, iniciar, muestras con `seq` consecutivo, detener,
    `reiniciar`, `caer`); frecuencia ≈ 10 Hz con `intervalo_s=0.1` (± 20 %).
  - `test_puente_integracion.py` (RF-11, RF-16, RF-19, RNF-03, RNF-04): servidor `websockets.asyncio.server.serve("127.0.0.1", 0)`
    que exige la `presentacion` como primer mensaje y rechaza con 4002/4003 a demanda; puente + `Esp32Virtual` contra él; recuperación
    ≤ 3 s tras volver el servidor (con `reintento_s` real de 2 s); el servidor ve cierre `1000` al parar.
- **E2E opcional (`python scripts/verificar_entorno.py --con-puente`, Docker real, la autoriza la persona/agente principal):**
  filas `U01..U04` (§4.1). Sin la bandera las 68 filas siguen igual.
- **Estáticas:** `cd backend && .venv/Scripts/python.exe -m pytest -q` (≥ 406 + nuevas, todas pasan), `ruff check app tests`,
  `ruff check --config backend/pyproject.toml scripts` (desde la raíz), `python -m py_compile scripts/puente_usb.py
  scripts/verificacion/esp32_virtual.py scripts/verificacion/grupo_puente.py`.
- **Hardware (la persona; Claude no puede):** V-01 a V-09 de la spec §7.2, listados en `scripts/README-puente-usb.md`.

### 4.1 Filas de la verificación opcional (`grupo_puente`, todo SIMULADO)
| Id | Qué comprueba | Cubre |
|---|---|---|
| U01 | con el puente + `Esp32Virtual` en marcha, `GET /estado` muestra dispositivo conectado con `origen = simulado` (si ya había otro dispositivo conectado, todas las U salen `OMITIDA` y el grupo termina) | RF-18, RF-19 |
| U02 | `POST /dispositivo/tarar` -> 200 con `resultado = terminado` y `lecturas = 30` | RF-18 |
| U03 | `POST /pruebas` y ≈ 3 s después la prueba tiene ≥ 1 muestra válida y 0 inválidas | RF-18, RF-06 |
| U04 | `POST /pruebas/{id}/detener` -> la prueba queda `detenida` | RF-18 |
| U05 | limpieza: parar el puente, esperar a que `GET /estado` muestre el dispositivo desconectado y que los registros `simulado` creados se borran con la limpieza del orquestador | RF-18 |
Duración estimada < 40 s. La limpieza de registros reutiliza `_borrar_simulados_nuevos` del orquestador (no se añade código nuevo de borrado).

## 5. Riesgos y mitigaciones
- **R1 — `Ctrl+C` en Windows con `asyncio`:** `asyncio.run` no entrega bien `KeyboardInterrupt` y los hilos de `readline` no se
  cancelan. Mitigación: manejador de `SIGINT` que fija `parar`; `readline` con timeout de 0.1 s; `to_thread` no se espera más de ≈ 0.2 s al cerrar. La
  señal real solo se prueba a mano (V-09); los tests prueban el camino de `parar`.
- **R2 — `to_thread` y el pool por defecto:** un hilo bloqueado en `readline` ocupa un hilo; con timeout corto no se acumulan. No se usa un
  `ThreadPoolExecutor` propio (YAGNI).
- **R3 — Cierre del serie desde otra tarea mientras un hilo lee:** se cancela primero el lector y se espera su fin (≤ 0.1 s) antes de `close()`.
- **R4 — `open_timeout` y `ping` del cliente:** con `ping_interval=None` el puente no inicia pings (el backend ya los envía, `--ws-ping-interval 2` en uvicorn);
  el cierre por ping lo detecta el iterador. Riesgo bajo; si la placa real da cierres inesperados se revisa tras V-04.
- **R5 — Pérdida de la `presentacion` por carrera:** si la `presentacion` llega entre dos lecturas antes de que el WS esté abierto, se descarta
  y la sesión se queda sin presentación -> 4003 a los 5 s y reconexión (RF-05, aceptado en la spec). Para reducirlo, `presentar` se escribe justo tras abrir el WS.
- **R6 — Tests con tiempos reales:** RF-03 (3 s) y RNF-03 usan relojes reales (≈ 8 s en total); el resto escala `reintento_s`/`espera_reinicio_s`.
  Los criterios de 10 min (RNF-02/05) y 60 s (RNF-01) se prueban **escalados**; se declara en el archivo y en la matriz. Si la persona exige el tiempo completo, basta subir una constante.
- **R7 — Retirar `pyserial` del backend:** quien tenga un venv antiguo sigue teniéndolo (inocuo). Quien cree un venv nuevo desde `backend/requirements.txt` no tendrá
  `pyserial`: debe instalar `scripts/requirements.txt` para usar el puente o `probar_usb.py`. Se documenta en el README del puente y en el raíz. Requiere reconstruir la imagen
  (`docker compose build backend`) para comprobar RF-21 y revalidar el E2E (la hace el agente principal con permiso).
- **R8 — Ruff sobre `scripts/`:** `E501` a 100 columnas y reglas activas (BLE001, SIM117): los `except Exception` llevan `# noqa: BLE001 - motivo`.
- **R9 — Dos dispositivos (simulador + puente):** el backend cierra con 4002; el puente lo indica y reintenta cada 2 s. Riesgo de bucle de ruido en la consola: mitigado con "un aviso por cambio de causa".
- **R10 — El criterio de 10 Hz depende del firmware, no del puente:** el puente no puede mejorarlo; V-04 lo mide con la placa real.

## 6. Decisiones propuestas (para `docs/contexto/decisiones.md`; las revisa la persona a posteriori)
**D-012 — Decisiones técnicas del plan de la spec 004 (puente-usb)  (propuesta):**
1. **Puente en `asyncio` con serie y WebSocket inyectables;** `import serial` perezoso; el cierre con Ctrl+C usa `signal.signal` + `call_soon_threadsafe` (compatible con Windows).
2. **Dependencias de los scripts en `scripts/requirements.txt`** (`pyserial==3.5`, `websockets==17.4`), instaladas en el venv del backend de la PC; `pyserial` se retira del
   backend (`requirements.txt` y `pyproject.toml`). Alternativa descartada: venv aparte para scripts (más trabajo, sin ventaja: `websockets` y `pytest` ya están en el venv del backend).
3. **Pruebas de scripts en `backend/tests/`** (precedente: `test_mecanica_simulada.py`), sin carpeta de pruebas nueva.
4. **ESP32 virtual como `Esp32Virtual` sobre la interfaz `Serie`,** reutilizado por tests y verificación; comprobación E2E opcional con `--con-puente`, filas `U01..U05` y estado `OMITIDA` en `Tabla`.
5. **Contrato de transporte USB 1.0** en `docs/contratos/transporte-usb-v1.md` (ya decidido en la spec, D-011).
6. **Los criterios de duración larga de los RNF (60 s, 10 min) se verifican escalados** en `pytest`; los valores reales se miden en la placa (V-04) o subiendo una constante.
