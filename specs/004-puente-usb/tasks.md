# Tareas 004 — Puente USB entre el ESP32 (Serial) y el backend (WebSocket)

- **Plan:** [plan.md](plan.md) (los apartados "§" se refieren al plan)
- Leyenda: `[ ]` pendiente · `[x]` hecha · `[P]` paralelizable
- Reglas generales (valen para todas): comentarios, docstrings y nombres en español; no tocar `firmware/` (salvo T18, solo el README), `frontend/`, `backend/app/`, `.env`,
  `backend/.env`, `.env.example`, `docker-compose.yml`, migraciones ni el contrato ESP32↔backend salvo lo indicado; **nunca leer ni imprimir `.env`/`backend/.env`**; no ejecutar
  `curl`, `docker compose config` (sin `-q`) ni `docker compose down -v`; no ejecutar Docker en las tareas T01–T19 (T20 la hace el agente principal con permiso de la persona);
  cambios mínimos, no reformatear archivos existentes. Todo mensaje o valor numérico de ejemplo es inventado y se marca *SIMULADO*; no copiar cifras de `firmware/calibracion/resultados/`.
- Comandos desde `backend/` con el venv (Git Bash en Windows): `.venv/Scripts/python.exe -m pytest -q <archivo>` y `.venv/Scripts/python.exe -m ruff check app tests`.
  Scripts, desde la raíz del repositorio: `backend/.venv/Scripts/python.exe -m ruff check --config backend/pyproject.toml scripts` y `... -m py_compile <archivo>`.
  Ruff activa BLE001 y SIM117: `except Exception:  # noqa: BLE001 - motivo` donde se capture genérico, y `with` anidados en una línea. Líneas de ≤ 100 columnas.
  No hay `pytest-asyncio`: las pruebas asíncronas usan `asyncio.run(...)`. Los tests no importan `serial` (pyserial puede no estar instalado en un venv nuevo).
- Orden: contratos y dependencias (T01–T03) → tests de lo puro (T04) e implementación (T05) → tests del puente (T06–T09) → implementación del puente (T10–T13) →
  ESP32 virtual (T14–T15) → integración (T16) → verificación E2E opcional (T17) → documentación (T18) → comprobaciones finales (T19–T21).
- Contrato de interfaz que usan T03–T16: plan §3.2 (constantes y CLI), §3.3 (firmas de `puente_usb.py`), §3.4 (`Esp32Virtual`), §3.5 (falsos de prueba).
- Los tests importan el puente con `import puente_usb` (el módulo `falsos_puente.py` inserta `scripts/` en `sys.path`; ver T03). Pytest corre desde `backend/`.

## T01 — Contrato del transporte USB 1.0  `[x]` `[P]`
- **Cubre:** RF-20 (parte), §6 de la spec (principio III)
- **Depende de:** —
- **Archivos:** `docs/contratos/transporte-usb-v1.md` (nuevo), `docs/contratos/esp32-backend-v1.md` (modificar una línea)
- **Qué hacer:** crear el documento con el encabezado `# Transporte USB (firmware ↔ puente) — versión 1.0 — 2026-12-13` y las secciones: 1 Transporte (115200 8N1, un JSON por línea
  con `\n`, `\r\n` tolerado); 2 Líneas de depuración `#` y línea de arranque `# SwayScan <firmware> (contrato <v>)`; 3 Mensajes (los del contrato ESP32↔backend 1.0 viajan sin cambios en
  los dos sentidos, enlace a `esp32-backend-v1.md`); 4 Mensaje propio `{"tipo":"presentar"}` (puente → ESP32, nunca al backend) y su efecto (detiene prueba/tara y responde `presentacion`);
  5 Secuencia (apertura del puerto reinicia el ESP32; esperar la línea `# SwayScan` o 3 s; tras abrir el WebSocket enviar `presentar`; descartar hasta la `presentacion`; reenvío 1:1);
  6 Reglas del puente (descartes, sin backend no hay colas, líneas > 511 caracteres las ignora el ESP32); 7 Versiones y "Cambios" (1.0: transcrito del README del firmware, sin cambios de comportamiento).
  Incluir la secuencia SIMULADA del README del firmware. En `docs/contratos/esp32-backend-v1.md` añadir **una sola línea** al final de la sección 1 (Transporte): "Etapa 1 (USB): los mensajes viajan por Serial
  mediante el puente; ver [transporte-usb-v1.md](transporte-usb-v1.md). El contrato no cambia." No cambiar su versión ni su fecha.
- **Hecho cuando:** `grep -c "presentar" docs/contratos/transporte-usb-v1.md` ≥ 5; contiene `SIMULADO`, `# SwayScan` y `511`; `git diff --stat docs/contratos/esp32-backend-v1.md` muestra ≤ 2 líneas añadidas y 0 borradas.

## T02 — Dependencias de los scripts y retirada de `pyserial` del backend  `[x]` `[P]`
- **Cubre:** RF-21, RNF-06
- **Depende de:** —
- **Archivos:** `scripts/requirements.txt` (nuevo), `backend/requirements.txt`, `backend/pyproject.toml`
- **Qué hacer:** crear `scripts/requirements.txt` con cabecera de comentario (en español: "Dependencias de los scripts que corren en la PC (puente USB, simulador, verificación). Se instalan en el
  mismo venv del backend: `backend/.venv/Scripts/python.exe -m pip install -r scripts/requirements.txt`. No van en la imagen del backend.") y exactamente dos líneas de paquetes, cada una con un comentario de
  licencia: `pyserial==3.5  # BSD-3-Clause` y `websockets==17.4  # BSD-3-Clause`. En `backend/requirements.txt` borrar la línea `pyserial==3.5` (y solo esa). En `backend/pyproject.toml`
  borrar la línea `"pyserial",` de `dependencies`. No tocar nada más (ni `config.py`, que sigue teniendo `serial_port`; ni el comentario de `serial_reader.py`).
- **Hecho cuando:** `grep -ci pyserial backend/requirements.txt backend/pyproject.toml` da 0 en ambos; `grep -c "==" scripts/requirements.txt` = 2; `git diff --stat` muestra solo líneas borradas (1 + 1) en los archivos del backend;
  `cd backend && .venv/Scripts/python.exe -m pytest -q` sigue pasando (el venv local conserva `pyserial`; es inocuo).

## T03 — Falsos y utilidades de prueba del puente  `[x]` `[P]`
- **Cubre:** RF-17
- **Depende de:** —
- **Archivos:** `backend/tests/falsos_puente.py` (nuevo)
- **Qué hacer:** implementar `SerieFalso`, `WsFalso`, `ConectorWsFalso` y `esperar` con las firmas de plan §3.5. Al inicio del módulo: `RAIZ = Path(__file__).resolve().parents[2]` y
  `sys.path.insert(0, str(RAIZ / "scripts"))` si no está (así los tests hacen `import puente_usb`). `SerieFalso`: `queue.Queue` de líneas; `readline()` hace `get(timeout=timeout_s)` y devuelve `b""` si vence, `OSError("simulado")`
  si `fallar()` fue llamado; `write(datos)` guarda en `escrito` (y en `instantes_escritura` con `time.monotonic()`), lanza `OSError` si falló; `close()` pone `cerrado = True`; `meter` añade `\n`; `meter_en` usa `threading.Timer`.
  `WsFalso`: `asyncio.Queue` de tramas entrantes; `send(texto)` guarda en `enviados` e `instantes_envio` (lanza `ConnectionClosed` si ya se cerró); `__aiter__` entrega las tramas y, tras `cerrar_desde_backend(codigo, motivo)`,
  lanza `websockets.exceptions.ConnectionClosed(Close(codigo, motivo), None)` (`from websockets.frames import Close`) y expone `close_code`/`close_reason`; `close(code=1000, reason="")` registra `cerrado_con` y despierta al iterador.
  `ConectorWsFalso.__call__(url)` es una corrutina que sigue el `guion` (`"ok"` crea un `WsFalso` y lo guarda en `conexiones`; una `Exception` se lanza) y registra `intentos` e `instantes`. `esperar(cond, timeout_s)` sondea cada 5 ms.
  Un docstring indica que todo lo que emiten es SIMULADO. Sin tests propios (los usan T04–T09); solo debe importarse sin errores.
- **Hecho cuando:** `cd backend && .venv/Scripts/python.exe -c "import falsos_puente"` (con `PYTHONPATH=tests`) no da error y `ruff check app tests` pasa.

## T04 — Tests de las funciones puras del puente  `[x]`
- **Cubre:** RF-01, RF-08, RF-10, RF-15, RNF-06
- **Depende de:** T03
- **Archivos:** `backend/tests/test_puente_helpers.py` (nuevo)
- **Qué hacer:** con `import falsos_puente  # noqa: F401` primero y luego `import puente_usb as p`: (1) constantes y parser por defecto: `p.construir_parser().parse_args([])` da `puerto "COM3"`, `baudios 115200`,
  `url "ws://localhost:8000/ws/dispositivo"`; y con `["--puerto","COM9","--baudios","9600","--url","ws://x:1/ws/dispositivo"]` esos valores; `ESPERA_REINICIO_S == 3.0`, `REINTENTO_S == 2.0`, `RESUMEN_S == 10.0`, `PRESENTAR == '{"tipo":"presentar"}'`;
  (2) `limpiar_url("ws://usuario:clave@localhost:8000/ws/dispositivo")` no contiene `usuario` ni `clave` y conserva host, puerto y ruta; una URL sin credenciales queda igual; (3) `clasificar_linea`: `b"\n"`/`b"\r\n"` -> `("vacia","")`;
  `b"# Tara terminada.\r\n"` -> `("depuracion","# Tara terminada.")`; `b'{"tipo":"muestra"}\r\n'` -> `("mensaje",'{"tipo":"muestra"}')`; `b"\xff\xfe\n"` -> `("no_utf8", ...)`; (4) `tipo_de`: JSON con tipo -> el tipo; texto que no es JSON, JSON que no es objeto o `tipo` no
  string -> `None`; (5) `formato_resumen(Contadores(...), "12:00:00")` contiene los números de cada contador y las palabras `sin_backend`, `antes_presentacion`, `no_utf8` y `backend`, en una sola línea; (6) el texto de `scripts/puente_usb.py` no contiene
  `os.environ`, `getenv`, `dotenv` ni `".env"`; y `"import serial"` solo aparece con sangría (import perezoso dentro de una función, no en la columna 0).
- **Hecho cuando:** `pytest tests/test_puente_helpers.py --collect-only -q` colecta ≥ 8 tests (fallan hasta T05).

## T05 — Implementar las funciones puras de `puente_usb.py`  `[x]`
- **Cubre:** RF-01, RF-08, RF-10, RF-15, RNF-06
- **Depende de:** T04
- **Archivos:** `scripts/puente_usb.py` (nuevo; solo la parte pura)
- **Qué hacer:** docstring del módulo (español: qué hace, uso `python scripts/puente_usb.py [--puerto COM3] [--baudios 115200] [--url ...]`, "No lee variables de entorno ni `.env`", enlace a `docs/contratos/transporte-usb-v1.md`). Imports de la
  biblioteca estándar (`argparse, asyncio, json, signal, sys, time, dataclasses, datetime, typing, urllib.parse`) y `websockets` solo dentro de las funciones que lo necesiten o al inicio (está siempre disponible); **nunca `import serial` en la columna 0**.
  Implementar las constantes (plan §3.2), `Config`, `Serie`, `Ws`, `AbrirSerie`, `ConectarWs` (Protocol/alias), `Contadores` (con `a_dict`), `limpiar_url` (usar `urllib.parse.urlsplit` y rehacer el `netloc` sin `usuario:clave@`),
  `clasificar_linea`, `tipo_de`, `formato_resumen` (formato exacto de plan §3.3) y `construir_parser`. Dejar `Puente`, `abrir_serie_real`, `conectar_ws_real`, `puertos_disponibles` y `main` como `# TODO(T10..T13)` con `raise NotImplementedError`.
- **Hecho cuando:** `pytest tests/test_puente_helpers.py -q` pasa; `ruff check --config backend/pyproject.toml scripts` sin errores.

## T06 — Tests de reenvío y filtrado  `[x]` `[P]`
- **Cubre:** RF-04, RF-05, RF-06, RF-07, RF-08, RF-09, RF-10, RF-17
- **Depende de:** T03, T05
- **Archivos:** `backend/tests/test_puente_reenvio.py` (nuevo)
- **Qué hacer:** helper `async def correr(serie, conector, pausa_s, **cfg)` que crea `Puente(Config(espera_reinicio_s=0.05, reintento_s=0.05, resumen_s=1000, **cfg), lambda c: serie, conector, salida=lista.append)`, lanza `ejecutar(parar)`,
  emite antes la línea de arranque `# SwayScan swayscan-fw-0.2-usb (contrato 1.0) SIMULADO` (`serie.meter`), espera con `esperar(...)` y detiene con `parar.set()`. Todos los mensajes llevan la marca SIMULADO en el comentario. Tests (uno por criterio): (a) RF-04:
  dos aperturas del WS (el segundo intento tras `cerrar_desde_backend(1011)`) -> `serie.escrito` contiene exactamente dos veces `b'{"tipo":"presentar"}\n'` y ningún `WsFalso.enviados` contiene `presentar`; (b) RF-05: tras `presentar` el serie emite una `muestra` atrasada y luego la
  `presentacion` -> el WS recibe primero la `presentacion` (idéntica a la línea) y la `muestra` atrasada no (cuenta `desc_antes_presentacion == 1`); (c) RF-06: 100 líneas SIMULADAS (mezcla de `muestra`, `respuesta` y una línea que no es JSON) con `#` y vacías intercaladas -> `enviados[1:]` (tras la presentacion) son exactamente las 100,
  mismo orden, sin `\r\n`; (d) RF-07: 3 comandos SIMULADOS (`iniciar`, `detener`, `tarar`), una trama `bytes` y un texto con `\n` interno -> `serie.escrito` (sin el `presentar`) son los 3 comandos + `\n` y `desc_backend == 2`; (e) RF-08: `# Tara terminada.` aparece en la salida y no en `enviados`; (f) RF-09:
  con `ConectorWsFalso(["ConnectionRefusedError"...])` (excepciones) mientras el serie emite 20 muestras, luego el WS abre -> ninguna de las 20 llega y `desc_sin_backend == 20`; (g) RF-10: una línea `b"\xff\xfe\n"` no se reenvía y `desc_no_utf8 == 1`.
- **Hecho cuando:** `pytest tests/test_puente_reenvio.py --collect-only -q` colecta ≥ 7 tests (fallan hasta T10–T11).

## T07 — Tests de arranque, reconexión, reinicio y cierre  `[x]` `[P]`
- **Cubre:** RF-02, RF-03, RF-11, RF-12, RF-13, RF-16, RF-17
- **Depende de:** T03, T05
- **Archivos:** `backend/tests/test_puente_ciclo.py` (nuevo)
- **Qué hacer:** reutilizar el patrón de T06 (`correr`). Tests: (a) RF-02: `abrir_serie` que lanza `OSError` -> `ConectorWsFalso.intentos == 0` tras 0.3 s, y la salida contiene el nombre del puerto; (b) RF-03 con tiempos reales: serie que emite `# SwayScan ...` a los 0.5 s (`meter_en`) y
  `espera_reinicio_s=3.0` -> el WS se abre antes de 1.0 s tras arrancar; sin emitir la línea -> se abre a 3.0 ± 0.2 s; las líneas leídas durante la espera no se reenvían; (c) RF-11: `ConectorWsFalso([OSError(), OSError(), OSError()])` con `reintento_s=0.2` -> conexión efectiva en el 4.º intento
  entre 0.5 y 0.9 s (3 × 0.2 ± margen) y `presentar` escrito; códigos de cierre 4001, 4002, 4003 (`cerrar_desde_backend`): la salida muestra el código y, para 4002, el texto "otro dispositivo", para 4003 "presentación"; tras cada cierre el puente reintenta; mismo test comprueba `REINTENTO_S == 2.0`;
  (d) RF-12: `serie.fallar()` -> el `WsFalso` queda con `cerrado_con is not None` en < 1 s y, con otro `SerieFalso` disponible (la fábrica devuelve uno nuevo la segunda vez), se espera el reinicio, se abre un WS nuevo y se escribe `presentar` en el serie nuevo; con el puerto inexistente la salida incluye la lista de puertos
  (`monkeypatch.setattr(puente_usb, "puertos_disponibles", lambda: ["COM4","COM5"])`) pero solo los nombres; (e) RF-13: con WS abierto, el serie emite `# SwayScan swayscan-fw-0.2-usb (contrato 1.0) SIMULADO` -> el primer WS queda cerrado, se abre un segundo y su primer mensaje es la `presentacion`; (f) RF-16:
  `parar.set()` con ambos falsos conectados -> `ejecutar` termina en ≤ 2 s devolviendo `0`, el WS cerrado con `(1000, ...)`, `serie.cerrado`, y `serie.escrito` no cambia después de `parar`; también con serie y backend caídos (`OSError` y `ConectorWsFalso` con excepciones) termina igual en ≤ 2 s.
- **Hecho cuando:** `pytest tests/test_puente_ciclo.py --collect-only -q` colecta ≥ 8 tests (fallan hasta T10–T13).

## T08 — Tests de consola y secretos  `[x]` `[P]`
- **Cubre:** RF-01, RF-14, RF-15, RF-17
- **Depende de:** T03, T05
- **Archivos:** `backend/tests/test_puente_consola.py` (nuevo)
- **Qué hacer:** (a) RF-14: con `resumen_s=0.2` y el serie emitiendo 30 `muestra` SIMULADAS, la salida contiene ≥ 2 líneas `resumen:`; ninguna línea de salida contiene `celdas_crudo` ni `"seq"`; los números del último resumen coinciden con `len(ws.enviados)` (menos la presentación), con
  `Contadores` y con las muestras que recibió el WS falso; las líneas de eventos empiezan con `[HH:MM:SS]`; una línea `# ...` del ESP32 y un comando del backend (`-> ESP32: ...`) aparecen; una `respuesta` del ESP32 aparece como `<- ESP32: ...`; (b) RF-14: reintentos fallidos repetidos con la misma causa (5 `OSError`
  iguales) producen un único aviso de reintento; cambiar la causa (otra excepción) produce otro; (c) RF-15: con `--url ws://usuario:clave@localhost:8000/ws/dispositivo` (a través de `main([...], abrir_serie=..., conectar_ws=...)` o `Config` directo) y varios reintentos fallidos, `"clave"` y `"usuario"` no están en ninguna línea de salida; (d) RF-01: `main(["--puerto","COM9"], ...)`
  imprime el puerto, los baudios y la URL con los valores efectivos (y con valores por defecto sin argumentos). Para que `main` termine en el test, la fábrica de serie fallida + `parar` o un manejador que dispare `SIGINT` no es necesario: `main` acepta un parámetro opcional `parar: asyncio.Event | None = None` — añádelo a la firma de `main` en T13 (los tests lo pasan ya fijado).
- **Hecho cuando:** `pytest tests/test_puente_consola.py --collect-only -q` colecta ≥ 4 tests (fallan hasta T12–T13).

## T09 — Tests no funcionales (latencia, ritmo y memoria; escalados)  `[x]` `[P]`
- **Cubre:** RNF-01, RNF-02, RNF-05
- **Depende de:** T03, T05
- **Archivos:** `backend/tests/test_puente_rendimiento.py` (nuevo)
- **Qué hacer:** constantes al inicio del archivo con comentario: `DURACION_S = 6` (RNF-01: la spec pide 60 s; se escala) y `MUESTRAS_RITMO = 6000` (RNF-02: 6000 muestras SIMULADAS metidas de golpe en lugar de 10 min reales). Tests: (a) RNF-01: `meter` una `muestra` SIMULADA cada 100 ms durante `DURACION_S` desde un hilo
  guardando `time.monotonic()` de cada una, y un comando por el WS cada 100 ms; latencia serie→WS = `instantes_envio[i] - t_meter[i]`, WS→serie = `instantes_escritura[i] - t_comando[i]`; p95 < 0.020 s y máximo < 0.100 s en ambos sentidos (descartando la presentación); (b) RNF-02: 6000 muestras con `seq` consecutivo -> el WS recibe 6000, en orden,
  0 duplicadas (`seq` únicos y crecientes); (c) RNF-05: con `tracemalloc`, tras 600 y tras 6000 mensajes la diferencia de memoria traza < 10 MB; con el conector fallando siempre y el serie emitiendo 6000 líneas, `Contadores.desc_sin_backend == 6000` y no hay estructura con crecimiento (el test comprueba `asyncio.all_tasks()` constante y que `serie` no acumula nada
  — el puente no expone colas; basta el contador y la memoria < 10 MB).
- **Hecho cuando:** `pytest tests/test_puente_rendimiento.py --collect-only -q` colecta ≥ 4 tests (fallan hasta T10–T13); cada test dura < 15 s una vez implementado.

## T10 — Implementar el ciclo de vida del serie (`Puente`, parte 1)  `[x]`
- **Cubre:** RF-02, RF-03, RF-08, RF-10, RF-12
- **Depende de:** T06, T07, T09 (tests escritos) y T05
- **Archivos:** `scripts/puente_usb.py` (completar `Puente`)
- **Qué hacer:** implementar `Puente.__init__` (guarda dependencias, `contadores = Contadores()`, `_ws = None`, `_presentado = False`, `_reiniciar = asyncio.Event()` creado en `ejecutar`, `_ultima_causa`), `ejecutar(parar)` con el bucle exterior de plan §1 (abrir serie con `abrir_serie` en `asyncio.to_thread`;
  `OSError` -> `self._avisar(...)` con la lista de `puertos_disponibles()` solo si el puerto no existe, `await _dormir(parar, reintento_s)`; `_dormir` espera `parar` con timeout y devuelve si se pidió parar), `_esperar_reinicio(serie, parar)` (lee con `to_thread(serie.readline)` hasta una línea que empiece por `MARCA_ARRANQUE` o `espera_reinicio_s`;
  muestra las `#` y no reenvía nada) y `_leer_serie(serie)` (bucle de lectura de plan §1: clasifica con `clasificar_linea`; vacía -> ignorar; `no_utf8` -> contar; depuración -> `self._mostrar(texto)` y, si empieza por `MARCA_ARRANQUE` con `self._ws` abierto, `self._reiniciar.set()`; mensaje -> `_reenviar_a_ws(texto)`).
  `_reenviar_a_ws` se deja con la lógica de descartes: sin `_ws` -> `desc_sin_backend`; no presentado y `tipo_de(texto) != "presentacion"` -> `desc_antes_presentacion`; si es la `presentacion` -> `_presentado = True` y se envía; si no, `await self._ws.send(texto)` con `serie_a_ws += 1` y `muestras += 1` cuando `tipo_de == "muestra"`;
  si `send` lanza `ConnectionClosed`/`OSError` se cuenta `desc_sin_backend`. `_gestionar_ws` se implementa en T11 (aquí un `await asyncio.Event().wait()` temporal). `_avisar` y `_mostrar` imprimen con `_hora()` (implementación completa de la consola en T12; aquí `self._salida(f"[{hora}] {texto}")`).
- **Hecho cuando:** `pytest tests/test_puente_reenvio.py -q -k "RF08 or no_utf8 or sin_backend"` y los tests de RF-02, RF-03 y RF-12 (caída del serie) de `test_puente_ciclo.py` pasan; `ruff check --config backend/pyproject.toml scripts` sin errores.

## T11 — Implementar el gestor del WebSocket y el reenvío de comandos (`Puente`, parte 2)  `[x]`
- **Cubre:** RF-04, RF-05, RF-06, RF-07, RF-09, RF-11, RF-13
- **Depende de:** T10
- **Archivos:** `scripts/puente_usb.py`
- **Qué hacer:** implementar `_gestionar_ws(serie, parar)`: bucle `while not parar.is_set()`: `ws = await self._conectar_ws(url)` (errores `OSError`, `websockets.exceptions.WebSocketException` y `asyncio.TimeoutError` -> `_avisar_causa(...)`, `_dormir(parar, reintento_s)`, `continue`); al abrir: `self._ws = ws`, `self._presentado = False`,
  `self._reiniciar.clear()`, mostrar `websocket abierto <limpiar_url(url)>`, `await to_thread(serie.write, (PRESENTAR + "\n").encode())`. Recibir con `async for trama in ws` en una tarea paralela a `self._reiniciar.wait()` (`asyncio.wait(..., FIRST_COMPLETED)`): `str` sin `\n` ni `\r` -> `to_thread(serie.write, trama.encode("utf-8") + b"\n")`,
  `ws_a_serie += 1` y mostrar `-> ESP32: <trama>`; `bytes` o texto con salto -> `desc_backend += 1`. Al cerrarse el WS (excepción `ConnectionClosed`, o `_reiniciar`): `self._ws = None`, mostrar `websocket cerrado codigo=<ws.close_code> motivo=<ws.close_reason>` con los avisos de 4002 y 4003 de plan §3.3, cerrar el WS con `close()` si sigue abierto y
  `await _dormir(parar, reintento_s)`. Un `OSError` al escribir en el serie **se propaga** (lo trata el bucle de T10, que cierra el WS con 1001). Conectar `_gestionar_ws` y `_leer_serie` en `ejecutar` como dos tareas con `asyncio.wait(..., FIRST_COMPLETED)` junto con `parar.wait()`; al terminar cancelar las otras, cerrar el WS (`1000` si `parar`, `1001` si cayó el serie) y cerrar el serie.
- **Hecho cuando:** `pytest tests/test_puente_reenvio.py tests/test_puente_ciclo.py -q` pasa completo salvo RF-16 (T13); `ruff` sin errores.

## T12 — Implementar la consola y el resumen periódico  `[x]`
- **Cubre:** RF-14, RF-15
- **Depende de:** T11
- **Archivos:** `scripts/puente_usb.py`
- **Qué hacer:** completar `_hora()` (`self._ahora().strftime("%H:%M:%S")`), `_mostrar(texto)` (una línea `[HH:MM:SS] texto`), `_avisar_causa(causa)` (solo imprime si `causa != self._ultima_causa`, y la actualiza; al abrir con éxito se pone `None`), y una tarea `_resumen_periodico(parar)` que cada `config.resumen_s` imprime
  `formato_resumen(self.contadores, hora)` (se lanza junto a las otras dos en `ejecutar` y se cancela con ellas); al terminar `ejecutar` imprime un último resumen. Asegurar que ningún texto impreso incluye el contenido de `muestra` ni `presentacion`, y que toda URL pasa por `limpiar_url`. Mostrar al arrancar `puerto`, `baudios` y la URL limpia (RF-01).
  Los avisos del serie incluyen solo nombres de puertos (`puertos_disponibles()` devuelve nombres).
- **Hecho cuando:** `pytest tests/test_puente_consola.py -q` pasa salvo (d) que depende de T13; `ruff` sin errores.

## T13 — Implementar `main`, el serie real, el WebSocket real y Ctrl+C  `[x]`
- **Cubre:** RF-01, RF-16, RNF-04, RNF-07
- **Depende de:** T12
- **Archivos:** `scripts/puente_usb.py`
- **Qué hacer:** `abrir_serie_real(config)`: `import serial` dentro de la función; `serial.Serial(config.puerto, config.baudios, timeout=LECTURA_TIMEOUT_S)` (8N1 es el valor por defecto de pyserial); `puertos_disponibles()`: `from serial.tools import list_ports` dentro de un `try` (cualquier fallo o `ImportError` -> `[]`), devuelve solo `p.device`;
  `conectar_ws_real(url)`: `await websockets.asyncio.client.connect(url, open_timeout=3, ping_interval=None)`. `main(argv=None, abrir_serie=abrir_serie_real, conectar_ws=conectar_ws_real, parar=None) -> int`: parsea con `construir_parser()`, crea `Config`, y ejecuta `asyncio.run(_principal(...))` donde `_principal` crea el `asyncio.Event` de parada
  (o usa el recibido), instala `signal.signal(signal.SIGINT, lambda *_: loop.call_soon_threadsafe(parar.set))` (restaurando el manejador al terminar) y llama a `Puente(...).ejecutar(parar)`; devuelve 0. Si `pyserial` no está instalado y se usa `abrir_serie_real`, el `ImportError` se traduce en un `OSError` con el texto "falta pyserial: pip install -r scripts/requirements.txt" (no
  se reintenta indefinidamente en silencio: se avisa una vez por la regla de cambio de causa). Terminar con `if __name__ == "__main__": raise SystemExit(main())`. Verificar que el cierre tarda ≤ 2 s (lectura con timeout 0.1 s y tareas canceladas).
- **Hecho cuando:** `pytest tests/test_puente_helpers.py tests/test_puente_reenvio.py tests/test_puente_ciclo.py tests/test_puente_consola.py tests/test_puente_rendimiento.py -q` pasa completo; `python scripts/puente_usb.py --help` (con `backend/.venv`) muestra los tres argumentos y sus valores por defecto; `ruff` y `py_compile` sin errores.

## T14 — Tests del ESP32 virtual  `[x]` `[P]`
- **Cubre:** RF-18, RF-19
- **Depende de:** T03
- **Archivos:** `backend/tests/test_esp32_virtual.py` (nuevo)
- **Qué hacer:** `import falsos_puente  # noqa: F401` y `from verificacion.esp32_virtual import Esp32Virtual` (`scripts/` ya está en `sys.path`; añadir también `scripts/` si hace falta con la misma inserción). Tests con `Esp32Virtual(intervalo_s=0.02, retardo_tara_s=0.05)`: (a) la primera línea leída empieza por `# SwayScan` y contiene `SIMULADO`;
  (b) `write(b'{"tipo":"presentar"}\n')` -> una línea JSON con `tipo == "presentacion"`, `contrato == "1.0"`, `origen == "simulado"`; (c) `tarar` con `id` `c1` -> `respuesta` con `id c1`, `resultado terminado`, `vacio_crudo` con `C1..C4` y `lecturas == 30`; (d) `iniciar` con `prueba_id` -> `respuesta aceptado` y luego `muestra` con `seq` 0,1,2…, `celdas_crudo` enteros en
  rango de 24 bits, `origen simulado`; sin `iniciar` no hay `muestra`; (e) `detener` -> `aceptado` y no salen más `muestra`; (f) `presentar` durante una prueba la detiene; (g) frecuencia: con `intervalo_s=0.1`, en 1.0 s salen entre 8 y 12 muestras; (h) `caer()` -> `readline` y `write` lanzan `OSError`; `reiniciar()` -> vuelve a salir la línea de arranque y se detienen las muestras;
  (i) una línea mal formada recibida no produce excepción (se ignora).
- **Hecho cuando:** `pytest tests/test_esp32_virtual.py --collect-only -q` colecta ≥ 8 tests (fallan hasta T15).

## T15 — Implementar `Esp32Virtual`  `[x]`
- **Cubre:** RF-18, RF-19
- **Depende de:** T14
- **Archivos:** `scripts/verificacion/esp32_virtual.py` (nuevo)
- **Qué hacer:** implementar la clase de plan §3.4. Docstring: "Todo lo que produce es SIMULADO; no representa la plataforma". Estado: `queue.Queue[bytes]` de salida, hilo demonio de muestras (se crea al `iniciar`, se detiene con `detener`, `presentar`, `reiniciar` o `close`), `threading.Lock` para escribir en la cola. `write` acumula en un búfer, parte por `\n`, ignora líneas vacías, mayores de 511 caracteres (emite `# línea demasiado larga`) o que no son JSON (emite `# línea ignorada`), y despacha por
  `tipo`: `presentar` (detiene prueba, emite `presentacion`), `tarar` (tras `retardo_tara_s`, en un temporizador, emite la `respuesta`; con prueba activa responde `rechazado`), `iniciar` (`respuesta aceptado` y arranca el hilo con `seq` desde 0 y `t_ms` desde `time.monotonic()`), `detener` (`aceptado`). `readline()` hace `get(timeout=0.05)` y devuelve `b""` si vence; tras `caer()` lanza `OSError`.
  La línea de arranque se encola en `__init__` y en `reiniciar()`. Los valores de las celdas son los de plan §3.4 (SIMULADOS) con una pequeña variación determinista por `seq` (p. ej. `+ (seq % 5)`), siempre enteros. Sin importar `serial` ni `websockets`.
- **Hecho cuando:** `pytest tests/test_esp32_virtual.py -q` pasa; `ruff check --config backend/pyproject.toml scripts` y `py_compile` sin errores.

## T16 — Prueba de integración con un servidor WebSocket local  `[x]`
- **Cubre:** RF-11, RF-16, RF-19, RNF-03, RNF-04
- **Depende de:** T13, T15
- **Archivos:** `backend/tests/test_puente_integracion.py` (nuevo)
- **Qué hacer:** un servidor mínimo `websockets.asyncio.server.serve(manejador, "127.0.0.1", 0)` (puerto 0, `server.sockets[0].getsockname()[1]`) que simula lo esencial del backend (SIMULADO): lee el primer mensaje con timeout de 5 s y, si no es una `presentacion` válida, cierra con 4003; permite activar `rechazar_con = 4002` para cerrar con 4002 nada más aceptar; guarda los
  mensajes recibidos y envía comandos a demanda. El puente real (`conectar_ws_real`) corre con `Esp32Virtual` como serie. Tests: (a) conexión: el servidor recibe como primer mensaje la `presentacion` con `origen "simulado"` y firmware `swayscan-fw-0.2-usb`; el servidor nunca recibe `presentar`; (b) comandos: el servidor envía `tarar` -> recibe la `respuesta`; envía `iniciar` ->
  recibe `aceptado` y ≥ 5 `muestra` con `seq` consecutivo; `detener` -> `aceptado`; (c) RF-11/4002: con `rechazar_con = 4002` el puente imprime `4002` y reintenta; al quitar el rechazo se conecta solo; (d) RNF-03: se para el servidor y se vuelve a arrancar en el mismo puerto (`serve(..., puerto)`); con `reintento_s = 2.0` real el servidor vuelve a ver una `presentacion` ≤ 3 s después de levantarse
  (tolerancia + 0.5 s); (e) RF-16/RNF-04: `parar.set()` -> el puente termina en ≤ 2 s y el servidor registra un cierre con código `1000`; el `Esp32Virtual` queda cerrado (`close()` llamado) y `lineas_recibidas` no recibe nada tras la parada; (f) RF-12 con el virtual: `virtual.caer()` -> el servidor ve la conexión cerrada y, entregando un virtual nuevo en la
  fábrica, la `presentacion` vuelve a llegar ≤ 2 s + 3 s + 1 s (con `espera_reinicio_s` reducido el test no pasa de 6 s). Los tests con tiempo real se agrupan para que el archivo dure < 40 s.
- **Hecho cuando:** `pytest tests/test_puente_integracion.py -q` pasa; `pytest -q` (completo) pasa: 406 anteriores + los nuevos, 0 fallos.

## T17 — Verificación E2E opcional con el ESP32 virtual (`--con-puente`)  `[x]`
- **Cubre:** RF-18, RF-19
- **Depende de:** T15, T13
- **Archivos:** `scripts/verificacion/grupo_puente.py` (nuevo), `scripts/verificacion/nucleo.py` (modificar `Tabla`), `scripts/verificar_entorno.py` (modificar)
- **Qué hacer:** (1) en `Tabla` de `nucleo.py`: añadir `self.omitidas: set[int]` en `__init__`, método `omitir(self, id, descripcion, requisitos, motivo)` que registra la fila con `ok=True`, `detalle="OMITIDA: <motivo>"` y guarda su índice en `omitidas`, y en `imprimir` mostrar `OMITIDA` en lugar de `PASA` para esos
  índices; `todo_ok` no cambia. No alterar el formato de las filas ya existentes (68 filas siguen idénticas). (2) `grupo_puente.py`: `def ejecutar(tabla: Tabla) -> None` con las filas `U01..U04` de plan §4.1: si `GET /estado` ya muestra un dispositivo conectado (usar `conectado_a()` de `nucleo`), registrar las 4 con `tabla.omitir(...)` y volver. Si no, ejecutar en un hilo/tarea
  `Puente(Config(url="ws://127.0.0.1:8000/ws/dispositivo"), lambda c: virtual, conectar_ws_real, salida=lambda _: None)` con un `Esp32Virtual()`; U01 espera con `esperar_a(conectado_a, 15)` y comprueba `origen == "simulado"` en `estado_a()`; U02 usa `http_a("POST", "/dispositivo/tarar")` y comprueba `resultado == "terminado"` y `lecturas == 30`; U03 `POST /pruebas`
  (mismo cuerpo que usan las filas de `grupo_flujo_a.py`; léelo antes), espera ≈ 3 s y comprueba muestras válidas ≥ 1 e inválidas = 0 en el objeto de la prueba; U04 `POST /pruebas/{id}/detener` y el estado final `detenida`. En un `finally`: detener la prueba si quedó activa (`detener_prueba`), `parar.set()`, esperar al puente y a la desconexión (`esperar_a(lambda: no conectado)`). Todo con `comprobar(...)` y datos SIMULADOS.
  Usa las mismas funciones del núcleo que `grupo_flujo_a.py`; no escribir SQL propio. (3) `verificar_entorno.py`: `--con-puente` (`action="store_true"`, ayuda: "añade la comprobación opcional del puente USB con un ESP32 virtual SIMULADO (U01..U04)"); `_ejecutar_grupos(tabla, solo, con_puente=False)` llama a `grupo_puente.ejecutar(tabla)` **después de** los grupos existentes y solo si `con_puente`; actualizar el docstring (uso y que la bandera es opcional). Sin la bandera nada cambia.
- **Hecho cuando:** `py_compile` de los tres archivos y `ruff check --config backend/pyproject.toml scripts` sin errores; `python scripts/verificar_entorno.py --help` (no ejecuta Docker) muestra `--con-puente`; `git diff` de `nucleo.py` no modifica funciones existentes salvo `Tabla`; (la ejecución real es T20).

## T18 — README del puente y enlaces  `[x]` `[P]`
- **Cubre:** RF-20, RNF-07
- **Depende de:** T01 (para el enlace), T13 (para los argumentos reales)
- **Archivos:** `scripts/README-puente-usb.md` (nuevo), `firmware/swayscan/README.md` (añadir enlace), `README.md` (raíz, añadir sección breve)
- **Qué hacer:** `scripts/README-puente-usb.md` en español con: (1) qué es y diagrama de una línea (`ESP32 -USB- puente -ws- backend`); (2) requisitos: Python 3.11, `backend/.venv` y `backend/.venv/Scripts/python.exe -m pip install -r scripts/requirements.txt` (aclarar que `pyserial` ya no está en el backend); (3) comando
  `python scripts/puente_usb.py [--puerto COM3] [--baudios 115200] [--url ws://localhost:8000/ws/dispositivo]` con la tabla de valores por defecto y la nota de que no lee `.env`; (4) antes de arrancar: **cerrar el Monitor Serie y `probar_usb.py`**, **parar el simulador** (código 4002), backend levantado; (5) tabla "qué significa la consola" (eventos, `#`, `-> ESP32`, `<- ESP32`, `resumen`);
  (6) tabla de cierres `4001/4002/4003` y qué hacer; (7) cómo se recupera de cada caída (backend, cable, botón EN, puerto ocupado); (8) cómo reconocer la conexión correcta (`GET /estado`, origen `real`); (9) Ctrl+C; (10) comprobación sin hardware: `cd backend && .venv/Scripts/python.exe -m pytest tests/test_puente_*.py` y
  `python scripts/verificar_entorno.py --con-puente` (opcional); (11) tabla de verificaciones **V-01..V-09** de spec §7.2 tal cual (con "Resultado esperado"). En `firmware/swayscan/README.md` añadir en la sección "Etapa 1" una línea con enlaces a `../../scripts/README-puente-usb.md` y a `../../docs/contratos/transporte-usb-v1.md` (no tocar código del firmware). En el `README.md` raíz añadir 5–8 líneas bajo la sección de scripts/uso (buscar el encabezado
  adecuado) con el comando del puente y el enlace.
- **Hecho cuando:** `grep -c "V-0" scripts/README-puente-usb.md` ≥ 9; contiene `4002`, `pip install -r scripts/requirements.txt` y `Ctrl+C`; `git diff firmware/swayscan/` solo modifica `README.md`.

## T19 — Comprobaciones estáticas y de pruebas (agente principal)  `[x]`
- **Cubre:** RF-17, RNF-06
- **Depende de:** T01–T18
- **Archivos:** — (solo comandos)
- **Qué hacer:** desde `backend/`: `.venv/Scripts/python.exe -m pytest -q` (todas pasan; el total es 406 + los nuevos de T04, T06–T09, T14 y T16) y `.venv/Scripts/python.exe -m ruff check app tests`; desde la raíz: `backend/.venv/Scripts/python.exe -m ruff check --config backend/pyproject.toml scripts` y `py_compile` de `scripts/puente_usb.py`,
  `scripts/verificacion/esp32_virtual.py`, `scripts/verificacion/grupo_puente.py`, `scripts/verificar_entorno.py`. Búsquedas: `grep -rn "environ\|dotenv\|getenv" scripts/puente_usb.py` vacío; `grep -rn "^import serial\|^from serial" scripts/puente_usb.py backend/tests` vacío; comprobar que existe al menos un test marcado por cada RF-02..RF-16 (cruzar con la matriz §5).
  Confirmar que `backend/app/` no ha cambiado (`git diff --stat backend/app` vacío).
- **Hecho cuando:** todos los comandos terminan sin errores y la matriz de §5 tiene cobertura en tests para RF-02..RF-17.

## T20 — Reconstrucción sin `pyserial` y E2E con el puente (agente principal, con permiso de la persona)  `[x]`
- **Cubre:** RF-18, RF-19, RF-21, RNF-06
- **Depende de:** T19
- **Archivos:** — (solo comandos; usa Docker)
- **Qué hacer:** (1) `docker compose up -d --build backend` (la imagen se reconstruye con el `requirements.txt` sin `pyserial`); `docker compose exec backend pip list` no contiene `pyserial` (filtrar solo esa búsqueda, sin imprimir variables de entorno) y `GET /health` da `ok`; (2) `python scripts/verificar_entorno.py` (las **68 filas** pasan como antes); (3) `python scripts/verificar_entorno.py --con-puente` con el simulador
  parado: filas `U01..U04` en PASA y el resto sin cambios; con el simulador conectado (opcional) `U01..U04` salen `OMITIDA`. Comprobar que `.env` no cambió (la propia verificación lo hace) y que el entorno queda como estaba.
- **Hecho cuando:** salida con 0 filas FALLA en los dos casos (y 68 + 4 filas con la bandera); `docker compose exec backend pip list` sin `pyserial`.

## T21 — Verificaciones con la placa real V-01..V-09 (la persona)  `[ ]`
- **Cubre:** RF-19, RF-20, RNF-01 a RNF-04, RNF-07 (con hardware)
- **Depende de:** T20
- **Archivos:** —
- **Qué hacer:** seguir la tabla V-01..V-09 de `spec.md` §7.2 / `scripts/README-puente-usb.md` con `swayscan-fw-0.2-usb` subido, entorno levantado, simulador parado y `probar_usb.py`/Monitor Serie cerrados. Anotar el resultado en `docs/contexto/estado.md`.
- **Hecho cuando:** V-01..V-09 cumplen su "Resultado esperado". Claude no puede hacerlas.

## 5. Matriz requisito → tareas
| Requisito | Tareas |
|---|---|
| RF-01 | T04, T05, T08, T12, T13 |
| RF-02 | T07, T10 |
| RF-03 | T07, T10 |
| RF-04 | T06, T11, T16 |
| RF-05 | T06, T10, T11 |
| RF-06 | T06, T10, T11, T17 |
| RF-07 | T06, T11 |
| RF-08 | T04, T06, T10 |
| RF-09 | T06, T10, T11 |
| RF-10 | T04, T06, T10 |
| RF-11 | T07, T11, T16 |
| RF-12 | T07, T10, T11, T16 |
| RF-13 | T07, T10, T11 |
| RF-14 | T08, T12 |
| RF-15 | T04, T08, T12 |
| RF-16 | T07, T11, T13, T16 |
| RF-17 | T03, T06, T07, T08, T19 |
| RF-18 | T14, T15, T17, T20 |
| RF-19 | T14, T15, T16, T17, T21 |
| RF-20 | T01, T18, T21 |
| RF-21 | T02, T20 |
| RNF-01 | T09, T21 |
| RNF-02 | T09 |
| RNF-03 | T16, T21 |
| RNF-04 | T13, T16, T21 |
| RNF-05 | T09 |
| RNF-06 | T02, T04, T05, T19, T20 |
| RNF-07 | T13, T18, T21 |
