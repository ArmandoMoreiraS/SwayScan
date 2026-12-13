# Tareas 002 — Adquisición y control de pruebas

- **Plan:** [plan.md](plan.md) (los apartados "§" se refieren al plan)
- Leyenda: `[ ]` pendiente · `[x]` hecha · `[P]` paralelizable
- Reglas generales (valen para todas): comentarios, docstrings y nombres en español; no tocar `firmware/`, `frontend/`, `backend/.env`, `.env` ni `.env.example`;
  **nunca leer ni imprimir `.env`/`backend/.env`**; no ejecutar `curl`, `docker compose config` (sin `-q`) ni `docker compose down -v`; no añadir dependencias
  (todo es stdlib + lo que ya está en `backend/requirements.txt`); cambios mínimos, no reformatear archivos existentes.
- Comandos de verificación desde `backend/` con el venv: `.venv/Scripts/python.exe -m pytest -q` y `.venv/Scripts/python.exe -m ruff check app tests`
  (Git Bash en Windows). Ruff activa BLE001 y SIM117: usar `except Exception:  # noqa: BLE001 - motivo` donde se capture genérico y anidar `with` en una línea.
  Los tests de API/WS usan `with TestClient(app) as cliente:` (sin el `with` quedan hilos colgados). Los tests de dominio usan `asyncio.run(...)` (no hay pytest-asyncio).
- Las tareas no ejecutan Docker ni HTTP. La verificación E2E es el único script `scripts/verificar_entorno.py` (T31, la autoriza la persona).
- Orden: contratos/migración (T01–T03) → dominio con tests primero (T04–T11) → migraciones y repo (T12–T14) → API/WS (T15–T19) → contenedores (T20–T21) → simulador (T22–T23) → verificación (T24–T29) → docs y ejecución (T30–T31).

## T01 — Contrato ESP32 ↔ backend v1.0  `[x]` `[P]`
- **Cubre:** RF-01, RF-02, RF-03, RF-04, RF-05, RF-06, RF-07, RF-17..RF-20, RNF-01, RNF-13
- **Depende de:** —
- **Archivos:** `docs/contratos/esp32-backend-v1.md` (nuevo)
- **Qué hacer:** documentar, con encabezado "ESP32 ↔ backend — versión 1.0 — 2026-12-12", el contrato de plan §3.1 completo: transporte (`/ws/dispositivo`, JSON texto, campo `tipo`),
  secuencia (conexión → `presentacion` ≤ 5 s → comandos/muestras), cada mensaje con tabla de campos (tipo, unidades kg con 3 decimales, `seq` desde 0, `t_ms` del dispositivo vs hora de recepción del backend
  como magnitudes distintas), sin campo total, comandos con `id`, respuestas y timeouts (2 s / 5 s), códigos de cierre 4001/4002/4003, reglas de descarte/conteo/pérdidas/frecuencia medida,
  tipo desconocido ignorado, política de versiones (MAYOR.MENOR; mayor distinto → rechazo; campos nuevos opcionales ignorables), el dispositivo arranca sin prueba. Ejemplos JSON de cada mensaje
  **marcados SIMULADOS** (copiar los de §3.1). Sección "Cambios" con la entrada 1.0. Nota: el firmware real lo cumplirá en la 006 (hoy habla Serial v1 a 5 Hz).
- **Hecho cuando:** el archivo existe; `grep -c "presentacion\|muestra\|respuesta\|iniciar\|detener\|tarar" docs/contratos/esp32-backend-v1.md` > 10 y contiene "SIMULADO" y "4001", "4002", "4003".

## T02 — Contrato REST v1.1  `[x]` `[P]`
- **Cubre:** RF-16, RF-27
- **Depende de:** —
- **Archivos:** `docs/contratos/rest-v1.md` (modificar)
- **Qué hacer:** cambiar el encabezado a "REST v1 — versión 1.1 — 2026-12-12". Dejar `GET /health` **sin tocar**. Añadir, tras él, secciones para `POST /pruebas`, `POST /pruebas/{id}/detener`,
  `POST /dispositivo/tarar` y `GET /estado` según plan §3.2: cuerpo, objeto `prueba`, tabla de errores con código HTTP y `codigo`, formato de error `{"error":{...}}`, 422 estándar de FastAPI, ejemplo de
  éxito y de **cada** error (dispositivo_no_conectado, prueba_activa, operacion_en_curso, postgres_no_disponible, dispositivo_rechazo, dispositivo_sin_respuesta, prueba_no_activa, validación),
  origen `simulado` en las respuestas, públicos mientras rija D-006. Ajustar la frase inicial ("solo cubre salud") por "salud y control de pruebas". Añadir en "Cambios": "1.1 (2026-12-12): aditivo, …".
- **Hecho cuando:** `git diff docs/contratos/rest-v1.md` no modifica la sección de `GET /health` (solo encabezado, frase inicial y adiciones); el archivo menciona los cuatro recursos y los 8 códigos de error.

## T03 — Migración 0001 (tabla `pruebas`)  `[x]` `[P]`
- **Cubre:** RF-26, RF-27, RF-28
- **Depende de:** —
- **Archivos:** `backend/migrations/0001_pruebas.sql` (nuevo)
- **Qué hacer:** copiar literalmente el SQL de plan §3.3 (tabla `pruebas` + índice `pruebas_estado_idx`), con un comentario inicial `-- 0001: registro de la prueba (spec 002)`. Sin `IF NOT EXISTS`, sin transacciones explícitas (`BEGIN/COMMIT`), sin datos.
- **Hecho cuando:** el archivo existe, `grep -c "CREATE TABLE pruebas" backend/migrations/0001_pruebas.sql` = 1 y no contiene `BEGIN`/`COMMIT`.

## T04 — Tests de mensajes del dispositivo  `[x]` `[P]`
- **Cubre:** RF-01, RF-02, RF-03, RF-04, RF-18, RNF-11, RNF-13
- **Depende de:** —
- **Archivos:** `backend/tests/test_mensajes_dispositivo.py` (nuevo)
- **Qué hacer:** con `from app.domain import mensajes_dispositivo as m` (módulo de T05; plan §3.4) escribir tests: `decodificar` (JSON válido con `tipo`, texto no JSON, JSON lista, sin `tipo`, `tipo` no str → None);
  `contrato_compatible` ("1.0"→True, "1.7"→True, "2.0"→False, "x"→False, ""→False); `parsear_presentacion` (válida → `Presentacion`; falta `firmware`; `origen`="otro"; `calibracion` vacía → devuelve `str`);
  `validar_muestra(msg, "simulado")` con muestra válida (devuelve `MuestraDisp`, `celdas_kg` con 4 claves) y casos que devuelven `str`: falta `seq`, `seq` negativo, `seq` bool, `t_ms` str, falta `celdas_kg`, 3 celdas,
  5 celdas, claves distintas de C1..C4, valor "abc", valor `float("nan")`, `float("inf")`, `origen` distinto del declarado, `prueba_id` no UUID; y un caso con valores negativos finitos que **sí** es válido;
  `parsear_respuesta` (aceptado, rechazado con motivo, terminado, sin `id`); `comando("iniciar","c1","uuid")` == `{"tipo":"iniciar","id":"c1","prueba_id":"uuid"}` y `comando("tarar","c3")` no incluye `prueba_id`.
- **Hecho cuando:** el archivo existe y `pytest tests/test_mensajes_dispositivo.py --collect-only -q` colecta ≥ 20 tests (fallan hasta T05).

## T05 — Implementar `mensajes_dispositivo` y `errores`  `[x]`
- **Cubre:** RF-01..RF-06, RF-18, RNF-11
- **Depende de:** T04
- **Archivos:** `backend/app/domain/mensajes_dispositivo.py` (nuevo), `backend/app/domain/errores.py` (nuevo)
- **Qué hacer:** implementar exactamente las firmas de plan §3.4. `errores.py`: `class ErrorDominio(Exception)` con atributos `codigo, mensaje, status, prueba_id`. `mensajes_dispositivo.py`: dataclasses frozen, `CONTRATO_VERSION="1.0"`, `CELDAS`.
  Las funciones `parsear_*`/`validar_muestra` devuelven el objeto o un `str` con el motivo (p. ej. `"campo_ausente:seq"`). Reglas: `seq`/`t_ms` enteros no bool ≥ 0; `celdas_kg` dict con claves exactamente `set(CELDAS)`, valores `int|float` no bool y
  `math.isfinite`; `origen` ∈ {real, simulado} y == `origen_declarado`; `prueba_id` parseable con `uuid.UUID`; `contrato_compatible`: `^\d+\.\d+$` y mayor == 1. `decodificar` usa `json.loads` (acepta NaN) y captura `ValueError`. No validar rangos físicos.
- **Hecho cuando:** `cd backend && .venv/Scripts/python.exe -m pytest tests/test_mensajes_dispositivo.py -q` pasa y `ruff check app tests` sin errores.

## T06 — Tests del seguimiento de prueba  `[x]` `[P]`
- **Cubre:** RF-14, RF-19, RF-20, RNF-01, RNF-11
- **Depende de:** —
- **Archivos:** `backend/tests/test_prueba.py` (nuevo)
- **Qué hacer:** con `from app.domain.prueba import SeguimientoPrueba, Contadores, EstadoPrueba` (T07) y `datetime.now(timezone.utc)`: crear un seguimiento y probar `registrar_valida(seq, t)`:
  secuencia 0..4 → todas "valida", `validas==5`, `recibidas==5`, `perdidas==0`; primera con seq=3 → `perdidas==3`; salto 4→8 → `perdidas+=3`; repetir seq → "duplicada" (`duplicadas==1`, `validas` no sube, `recibidas` sí);
  seq menor al último → "fuera_de_orden"; `registrar_invalida()` suma `invalidas` y `recibidas`; `descartadas == invalidas+fuera_de_orden+duplicadas`; `frecuencia_hz()` es `None` con 0/1 válidas y ≈10.0 (±0.01)
  con 11 válidas en t=0.0,0.1,…,1.0; ignora duplicadas en el cálculo; `a_dict(EstadoPrueba.ACTIVA, None)` contiene las claves de plan §3.2 (`id, condicion, duracion_s, estado, inicio, fin, origen, calibracion, firmware, contrato_dispositivo, contadores`) y `contadores` con
  `frecuencia_hz` redondeada a 2 decimales y `estado` como texto (`"activa"`).
- **Hecho cuando:** el archivo existe y colecta ≥ 9 tests (fallan hasta T07).

## T07 — Implementar `domain/prueba.py`  `[x]`
- **Cubre:** RF-14, RF-19, RF-20, RNF-01, RNF-11
- **Depende de:** T06
- **Archivos:** `backend/app/domain/prueba.py` (nuevo)
- **Qué hacer:** implementar `EstadoPrueba` (StrEnum), `Contadores` (dataclass; `descartadas` property; `a_dict(frecuencia_hz)` con las 8 claves de §3.2) y `SeguimientoPrueba` (§3.4). Reglas de secuencia de plan §3.1:
  `_ultimo_seq=None` inicial; primera aceptada con `seq>0` → `perdidas += seq`; `seq == ultimo` → duplicada; `< ultimo` → fuera_de_orden; `> ultimo+1` → `perdidas += seq-ultimo-1`; todas incrementan `recibidas`; solo las aceptadas incrementan `validas`
  y guardan `t_primera`/`t_ultima`. `frecuencia_hz()`: `(validas-1)/(t_ultima-t_primera)` o `None` si `validas<2` o diferencia ≤ 0. `a_dict(estado, fin)` según el objeto prueba de §3.2 (fechas con `.isoformat()`, `fin` None si no hay).
  Puro: sin I/O ni relojes (los tiempos entran por parámetro).
- **Hecho cuando:** `pytest tests/test_prueba.py -q` pasa y `ruff check app tests` sin errores.

## T08 — Dobles de prueba y tests del servicio (dispositivo y muestras)  `[x]`
- **Cubre:** RF-02, RF-03, RF-17, RF-18, RF-19, RF-23, RF-25, RNF-08, RNF-11
- **Depende de:** T05, T07
- **Archivos:** `backend/tests/falsos.py` (nuevo), `backend/tests/test_servicio_dispositivo.py` (nuevo)
- **Qué hacer:** `falsos.py`: `class RepoMemoria` (implementa `RepoPruebas`: `registros: dict[str, dict]`; `crear` genera `str(uuid4())` y devuelve `(id, datetime.now(timezone.utc))` con estado `"activa"`; `cerrar` actualiza estado/fin/contadores;
  `cerrar_huerfanas` pasa las `activa` a `interrumpida` y devuelve cuántas; flags `falla_crear` y `falla_cerrar` que lanzan `RuntimeError("pg caida")`), y `class ConexionFalsa` (`enviados: list[dict]`, `cerrada: tuple|None`, `servicio=None`,
  `auto: str|None="aceptado"`; `async enviar_json(msg)` guarda el mensaje y, si `servicio` y `auto` están definidos, llama `servicio.procesar_mensaje(json.dumps({"tipo":"respuesta","id":msg["id"],"resultado": "terminado" if msg["tipo"]=="tarar" else auto}))`
  (si `auto is None` no responde; si `auto=="rechazado"` incluye `"motivo":"x"`); `async cerrar(codigo, motivo)` guarda). Helper `presentacion(origen="simulado", contrato="1.0") -> Presentacion` y `muestra_json(prueba_id, seq, t_ms=0, origen="simulado") -> str`.
  `test_servicio_dispositivo.py` (con `ServicioPruebas` de T09 y relojes inyectados): `registrar_dispositivo` acepta (devuelve None; `estado()["dispositivo"]` conectado con firmware/origen/calibración), rechaza versión `"2.0"` (`"version_contrato_incompatible"`, estado no conectado),
  rechaza segunda conexión (`"dispositivo_ya_conectado"`, la primera sigue); sin dispositivo `estado()` tiene las claves de §3.2 con `conectado False` y `prueba_activa None`; `dispositivo_desconectado` de otra conexión no desconecta; muestra sin prueba activa →
  `estado()["descartadas_sin_prueba"]` +1 y ningún registro en `RepoMemoria`; JSON inválido y `tipo` desconocido → se cuentan (sin excepción); `resumen_descartes()` devuelve texto con el número tras 20 descartes y `None` en la siguiente llamada sin nuevos; con 20 descartes llamar `resumen_descartes()` una vez produce una sola cadena (no 20).
- **Hecho cuando:** los archivos existen y `pytest tests/test_servicio_dispositivo.py --collect-only -q` colecta ≥ 8 tests (fallan hasta T09).

## T09 — Implementar `ServicioPruebas` (parte 1: dispositivo, muestras, estado)  `[x]`
- **Cubre:** RF-02, RF-03, RF-14, RF-17, RF-18, RF-19, RF-20, RF-21, RF-22, RF-25, RNF-06, RNF-08
- **Depende de:** T08
- **Archivos:** `backend/app/acquisition/servicio.py` (nuevo)
- **Qué hacer:** crear el módulo con las constantes, los `Protocol` y la clase de plan §3.4. En esta tarea: `__init__` (sin objetos asyncio; atributos `_dispositivo`, `_info`, `_activa`, `_ocupado=False`, `_pendientes: dict`, `_contador_cmd`, `_ultima_tara`, `_descartadas_sin_prueba`,
  `_ult_resumen`), `registrar_dispositivo` (versión incompatible → `"version_contrato_incompatible"`; ya hay dispositivo → `"dispositivo_ya_conectado"`; si no, guarda la info y `conectado_desde`), `dispositivo_desconectado` (async; si `conn` es la actual: limpia, falla los `_pendientes`;
  si había prueba activa llamará a `_finalizar(..., INTERRUMPIDA, enviar_detener=False)` — método de T11: dejar aquí un stub que lance `NotImplementedError` solo si hay prueba), `procesar_mensaje` (síncrono: `decodificar`; `muestra` → si no hay prueba activa o el `prueba_id` no coincide → `_descartadas_sin_prueba += 1`;
  si coincide → `validar_muestra` y `registrar_valida(seq, self._reloj())` o `registrar_invalida()`; `respuesta` → `parsear_respuesta` y resolver `_pendientes[id]` si existe (si no, cuenta como inválido); JSON inválido/tipo desconocido/presentación repetida → inválida si hay prueba activa, si no `_descartadas_sin_prueba += 1`),
  `estado()` (§3.2; contadores en vivo con `a_dict`) y `resumen_descartes()` (devuelve p. ej. `"Descartadas sin prueba activa: N en el último intervalo"` con la diferencia desde la última llamada, `None` si 0).
  No importar FastAPI. Muestras: ningún `await`, ninguna escritura a disco ni reenvío (RF-21).
- **Hecho cuando:** `pytest tests/test_servicio_dispositivo.py -q` pasa y `ruff check app tests` sin errores.

## T10 — Tests del servicio (control de la prueba)  `[x]`
- **Cubre:** RF-05..RF-15, RF-22, RF-23, RF-24, RF-26, RF-27, RNF-03, RNF-04, RNF-11
- **Depende de:** T09
- **Archivos:** `backend/tests/test_servicio_pruebas.py` (nuevo)
- **Qué hacer:** usando `falsos.py` y `asyncio.run(...)` (cada test define `async def escenario()`), con `monkeypatch.setattr` de `servicio.TIMEOUT_INICIAR_S`/`TIMEOUT_DETENER_S`/`TIMEOUT_TARA_S` a 0.2 en los de timeout. Casos:
  1) `iniciar(1, 30)` con dispositivo → `{"prueba":{...}}` con `estado "activa"`, `origen "simulado"`, el repo tiene 1 registro `activa`, la conexión recibió `{"tipo":"iniciar","id":..., "prueba_id": <mismo uuid>}`; `estado()["prueba_activa"]["id"]` coincide.
  2) sin dispositivo → `ErrorDominio` `dispositivo_no_conectado` (409) y repo vacío. 3) `falla_crear` → `postgres_no_disponible` (503) y la conexión no recibió comandos.
  4) segundo `iniciar` → `prueba_activa` (409, `prueba_id` del activo), repo con 1 registro. 5) `asyncio.gather(iniciar, iniciar, return_exceptions=True)` → exactamente 1 éxito y 1 `ErrorDominio`; repo con 1 registro.
  6) `auto="rechazado"` → `dispositivo_rechazo` (502) con `prueba_id`, registro `fallida`, `estado()["prueba_activa"] is None`. 7) `auto=None` → `dispositivo_sin_respuesta` (504), registro `fallida`.
  8) detener con muestras previas → estado `detenida`, `fin` no nulo, contadores = los de las muestras enviadas con `procesar_mensaje`, registro `detenida`, `advertencias == []`, la conexión recibió `detener`; una muestra posterior suma a `descartadas_sin_prueba`.
  9) detener sin prueba → `prueba_no_activa` (409); con otro UUID → igual y la prueba activa sigue. 10) `iniciar(2, 0.2)` y `await asyncio.sleep(0.5)` → registro `completada`, conexión recibió `detener`, sin prueba activa.
  11) `dispositivo_desconectado(conn)` con prueba activa → registro `interrumpida`, sin dispositivo ni prueba. 12) detener con `auto=None` → prueba `detenida` y `advertencias` contiene `"dispositivo_sin_confirmar_detener"`.
  13) `falla_cerrar=True` al detener → `advertencias` contiene `"registro_no_cerrado"`. 14) PG caída durante la prueba (`falla_crear` no afecta; muestras siguen contando). 15) `tarar` ok → `resultado "terminado"`, `estado()["dispositivo"]["ultima_tara"]` no nulo; con prueba activa → `prueba_activa` (409) y sin comando `tarar`;
  sin dispositivo → `dispositivo_no_conectado`; `auto=None` → `dispositivo_sin_respuesta`. 16) `arrancar()` con un registro `activa` previo en el repo → queda `interrumpida`; con `repo.cerrar_huerfanas` que lanza no propaga la excepción.
- **Hecho cuando:** el archivo existe y colecta ≥ 16 tests (fallan hasta T11).

## T11 — Implementar `ServicioPruebas` (parte 2: iniciar, detener, temporizador, tarar)  `[x]`
- **Cubre:** RF-05..RF-15, RF-22, RF-23, RF-24, RF-26, RF-27, RNF-03, RNF-04
- **Depende de:** T10
- **Archivos:** `backend/app/acquisition/servicio.py` (modificar)
- **Qué hacer:** añadir `_enviar_comando(tipo, timeout, prueba_id=None) -> Respuesta|None` (crea `id` `c<n>`, `Future` en `_pendientes` **antes** de `await conn.enviar_json(comando(...))`, `asyncio.wait_for`; `None` si vence; siempre limpia `_pendientes`;
  `resultado` distinto del esperado ("aceptado"; "terminado" para tarar) se trata como rechazo); `iniciar`, `detener`, `tarar`, `_finalizar`, `arrancar` y completar `dispositivo_desconectado`, siguiendo plan §1 y §3.2/§3.4:
  - `iniciar`: si `_ocupado` → `ErrorDominio("prueba_activa",..,409, prueba_id)` si hay `_activa`, si no `("operacion_en_curso",..,409)`; sin dispositivo → `dispositivo_no_conectado` 409; poner `_ocupado=True` **antes de cualquier await** y liberarlo en `finally`;
    `await asyncio.to_thread(repo.crear, ...)` (excepción → `postgres_no_disponible` 503, sin comandos); crear `SeguimientoPrueba`, asignarlo a `_activa`; enviar `iniciar` (timeout 2 s); si rechazo/sin respuesta → `_activa=None`, `repo.cerrar(..., "fallida", ...)` (errores solo al log) y `ErrorDominio("dispositivo_rechazo",..,502,id)` / `("dispositivo_sin_respuesta",..,504,id)`;
    si ok → `asyncio.create_task(self._temporizador(prueba))` (guardado en `self._tarea`) y devolver `{"prueba": prueba.a_dict(ACTIVA, None)}`.
  - `_temporizador`: `await asyncio.sleep(duracion_s)` y `await self._finalizar(prueba, COMPLETADA, enviar_detener=True)`.
  - `_finalizar(prueba, estado, enviar_detener) -> list[str]` (advertencias): idempotente (si `self._activa is not prueba` devuelve `[]`); **primero** `self._activa=None` y `fin=ahora()`; cancelar el temporizador si no es la tarea actual; si `enviar_detener` enviar `detener` (2 s; sin respuesta/rechazo → advertencia `dispositivo_sin_confirmar_detener`);
    `await asyncio.to_thread(repo.cerrar, ...)` (fallo → advertencia `registro_no_cerrado`, log `warning` sin datos sensibles). Devuelve las advertencias.
  - `detener(prueba_id)`: si no hay `_activa` o `str(id) != _activa.id` → `prueba_no_activa` 409; si no `_finalizar(..., DETENIDA, True)` y `{"prueba": ..a_dict(DETENIDA, fin), "advertencias": [...]}`.
  - `tarar`: `_ocupado` → igual que arriba; sin dispositivo → 409; con `_activa` → `prueba_activa` 409 (sin enviar comando); enviar `tarar` (5 s); ok → `_ultima_tara=ahora()` y `{"resultado":"terminado","ultima_tara": iso}`; rechazo/sin respuesta → 502/504.
  - `dispositivo_desconectado` → con prueba: `_finalizar(prueba, INTERRUMPIDA, enviar_detener=False)`.
  - `arrancar`: `try: n = await asyncio.to_thread(repo.cerrar_huerfanas)` y log; `except Exception:  # noqa: BLE001`.
  El `fin` de las respuestas es el mismo `datetime` que se pasa a `repo.cerrar`.
- **Hecho cuando:** `cd backend && .venv/Scripts/python.exe -m pytest -q` pasa completo (config, health, mensajes, prueba, servicio) y `ruff check app tests` sin errores.

## T12 — Tests del ejecutor de migraciones  `[x]` `[P]`
- **Cubre:** RF-28, RNF-11
- **Depende de:** —
- **Archivos:** `backend/tests/test_migraciones.py` (nuevo)
- **Qué hacer:** con `from app.infra import migraciones` y `tmp_path`: crear archivos `0002_b.sql`, `0001_a.sql`, `notas.txt`, `10_mal.sql` y comprobar que `listar(tmp_path)` devuelve `[("0001_a", ruta), ("0002_b", ruta)]` ordenado y que un archivo `.sql` con nombre inválido (`10_mal.sql`, `0003_Mal.sql`) lanza `ValueError`
  (mensaje con el nombre). `pendientes(todas, {"0001_a"})` → solo `0002_b`. `listar` sobre una carpeta vacía → `[]`. Test de que `migraciones.MIGRACIONES_DIR.name == "migrations"` y que contiene `0001_pruebas.sql` (T03).
- **Hecho cuando:** colecta ≥ 5 tests (fallan hasta T13).

## T13 — Implementar el ejecutor de migraciones  `[x]`
- **Cubre:** RF-28, RNF-10
- **Depende de:** T12, T03
- **Archivos:** `backend/app/infra/migraciones.py` (nuevo)
- **Qué hacer:** `MIGRACIONES_DIR = Path(__file__).resolve().parents[2] / "migrations"`; `listar` (regex `^\d{4}_[a-z0-9_]+\.sql$`; `ValueError(f"Nombre de migración inválido: {nombre}")` en otros `.sql`; ordenado); `pendientes`; `aplicar(s, directorio=MIGRACIONES_DIR) -> list[str]`:
  `psycopg.connect(host, port, user, password, dbname, connect_timeout=5)` (argumentos con nombre), `SELECT pg_advisory_lock(80020002)`, `CREATE TABLE IF NOT EXISTS schema_migraciones (...)` (plan §3.3), leer versiones aplicadas, y por cada pendiente `with conexion.transaction():` ejecutar el SQL del archivo (`cursor.execute(texto)`, sin parámetros) e `INSERT INTO schema_migraciones(version)`.
  Si una migración falla: dejar que la transacción haga rollback y relanzar una `RuntimeError(f"Migración fallida: {nombre} ({tipo_excepcion})")` sin texto del SQL ni credenciales. `main() -> int`: `from app.config import settings`; imprime `Migraciones aplicadas: N (pendientes: ...)` o `Migraciones al día (0 pendientes)`; captura `Exception  # noqa: BLE001`, imprime solo el mensaje seguro a stderr y devuelve 1; bloque `if __name__ == "__main__": raise SystemExit(main())`.
  Nunca imprimir `settings` ni la excepción original de psycopg.
- **Hecho cuando:** `pytest tests/test_migraciones.py -q` pasa; `python -m app.infra.migraciones` sin BD local imprime un error de una línea sin credenciales y sale con código 1 (comprobar con `echo $?`).

## T14 — Repositorio PostgreSQL  `[x]`
- **Cubre:** RF-08, RF-12, RF-13, RF-24, RF-26, RF-27, RNF-12
- **Depende de:** T03, T09
- **Archivos:** `backend/app/infra/pruebas_repo.py` (nuevo)
- **Qué hacer:** `class RepoPostgres` con `__init__(self, s: Settings)` y los tres métodos de `RepoPruebas` (plan §3.4), sincrónicos, abriendo una conexión por operación (`psycopg.connect(host, port, user, password, dbname, connect_timeout=2)`, argumentos con nombre; `with` de conexión y cursor).
  `crear`: `INSERT INTO pruebas (condicion, duracion_s, calibracion, firmware_version, contrato_dispositivo, origen) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id, inicio_en` → `(str(id), inicio_en)`. `cerrar`: `UPDATE pruebas SET estado=%s, fin_en=%s, recibidas=%s, validas=%s, invalidas=%s, fuera_de_orden=%s, duplicadas=%s, perdidas=%s, frecuencia_hz=%s WHERE id=%s AND estado='activa'`.
  `cerrar_huerfanas`: `UPDATE pruebas SET estado='interrumpida', fin_en=now() WHERE estado='activa'` → `cursor.rowcount`. Todo con parámetros `%s` (nunca f-strings en SQL). No capturar excepciones aquí (las trata el servicio). No loguear credenciales.
- **Hecho cuando:** `python -m py_compile app/infra/pruebas_repo.py` y `ruff check app tests` pasan; (la prueba contra PostgreSQL real la hace F09/F13/F31 de T31).

## T15 — Tests de la API REST de pruebas  `[x]`
- **Cubre:** RF-08..RF-16, RF-27, RNF-11
- **Depende de:** T11
- **Archivos:** `backend/tests/conftest.py` (modificar: añadir al final), `backend/tests/test_api_pruebas.py` (nuevo)
- **Qué hacer:** en `conftest.py` añadir una fixture `autouse` `servicio_en_memoria` que importe `from app.main import app`, `ServicioPruebas`, `RepoMemoria` (de `tests/falsos.py`) y haga `app.state.servicio = ServicioPruebas(RepoMemoria())` y devuelva el servicio (no tocar las líneas `os.environ.setdefault` existentes).
  `test_api_pruebas.py`: `with TestClient(app) as c:`; registrar una `ConexionFalsa` (con `conn.servicio = servicio`) vía `servicio.registrar_dispositivo(conn, presentacion())`. Casos: `GET /estado` sin dispositivo (claves de §3.2); con dispositivo; `POST /pruebas` válido → 201, `prueba.estado=="activa"`, `origen=="simulado"`;
  422 para: sin cuerpo, sin `condicion`, `condicion` 0 y 5 y `"1"`, sin `duracion_s`, 0, -1, `"x"`, `true`; sin dispositivo → 409 y `error.codigo=="dispositivo_no_conectado"`; segundo POST → 409 `prueba_activa` con `error.prueba_id`; `POST /pruebas/{id}/detener` → 200 `detenida` y `advertencias==[]`;
  detener otra vez → 409 `prueba_no_activa`; id no UUID → 422; `POST /dispositivo/tarar` → 200 `terminado`; tarar con prueba activa → 409 `prueba_activa`; con `conn.auto="rechazado"` iniciar → 502 `dispositivo_rechazo` con `prueba_id`; `repo.falla_crear=True` → 503 `postgres_no_disponible`;
  el cuerpo de error siempre tiene la forma `{"error":{"codigo","mensaje"}}`; `GET /health` sigue devolviendo las tres claves (monkeypatch de `db_checks` como en `test_health.py`).
- **Hecho cuando:** el archivo existe y colecta ≥ 14 tests (fallan hasta T16).

## T16 — Implementar la API REST de pruebas  `[x]`
- **Cubre:** RF-08..RF-16, RF-27, RNF-02
- **Depende de:** T15
- **Archivos:** `backend/app/api/pruebas.py` (nuevo), `backend/app/main.py` (modificar)
- **Qué hacer:** `APIRouter` con los 4 recursos de plan §3.2. Modelo de cuerpo: `class IniciarPrueba(BaseModel)` con `condicion: Annotated[int, Field(strict=True, ge=1, le=4)]` y `duracion_s: Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]`.
  Dependencia `def get_servicio(request: Request) -> ServicioPruebas: return request.app.state.servicio`. `POST /pruebas` → `status_code=201`; `POST /pruebas/{prueba_id}/detener` con `prueba_id: UUID`; `POST /dispositivo/tarar`; `GET /estado`. Cada uno delega en el servicio y devuelve su dict.
  En `main.py` (cambios mínimos): `app.include_router(pruebas.router)` y un `@app.exception_handler(ErrorDominio)` que devuelva `JSONResponse(status_code=e.status, content={"error": {"codigo", "mensaje", + "prueba_id" solo si no es None}})`. No tocar el resto de `main.py`.
- **Hecho cuando:** `pytest tests/test_api_pruebas.py -q` pasa, `pytest -q` completo pasa y `ruff check app tests` sin errores.

## T17 — Tests del WebSocket del dispositivo  `[x]` `[P]`
- **Cubre:** RF-02, RF-03, RF-17, RF-18, RF-25, RNF-11
- **Depende de:** T11
- **Archivos:** `backend/tests/test_ws_dispositivo.py` (nuevo)
- **Qué hacer:** `with TestClient(app) as c:` y `c.websocket_connect("/ws/dispositivo")` (el servicio lo instala la fixture de T15). Casos: presentación válida → `GET /estado` muestra dispositivo conectado con firmware/origen/calibración enviados;
  conexión que no se presenta: `monkeypatch.setattr("app.ws.dispositivo.TIMEOUT_PRESENTACION_S", 0.3)` → el servidor cierra (la siguiente lectura lanza `WebSocketDisconnect` con `code == 4003`); primer mensaje que no es presentación → cierre 4003; `contrato:"2.0"` → cierre 4001 y estado sin dispositivo;
  segunda conexión con otra ya presentada → cierre 4002 y la primera sigue conectada (estado); al cerrar el WS el estado vuelve a "no conectado"; enviar una muestra sin prueba activa → `descartadas_sin_prueba == 1` en `GET /estado`; un texto no JSON no cierra la conexión.
- **Hecho cuando:** el archivo existe y colecta ≥ 6 tests (fallan hasta T18).

## T18 — Implementar el WebSocket del dispositivo  `[x]`
- **Cubre:** RF-02, RF-03, RF-07, RF-17, RF-25, RNF-05, RNF-06
- **Depende de:** T17
- **Archivos:** `backend/app/ws/dispositivo.py` (nuevo), `backend/app/main.py` (modificar)
- **Qué hacer:** `TIMEOUT_PRESENTACION_S = 5.0`; `class ConexionWS` que envuelve `WebSocket` e implementa `enviar_json` (`ws.send_json`) y `cerrar(codigo, motivo)` (`ws.close(code=codigo, reason=motivo)`, ignorando excepciones). Ruta `@router.websocket("/ws/dispositivo")`: `await ws.accept()`;
  `texto = await asyncio.wait_for(ws.receive_text(), TIMEOUT_PRESENTACION_S)` (timeout/error → `close(4003, "presentacion_invalida")` y return); `decodificar` → debe ser `tipo=="presentacion"` y `parsear_presentacion` devolver `Presentacion`, si no 4003; `motivo = servicio.registrar_dispositivo(conn, p)`;
  si hay motivo → `close` con 4001 (`version_contrato_incompatible`) o 4002 (`dispositivo_ya_conectado`) y return (sin llamar a `dispositivo_desconectado`); si ok: bucle `while True: servicio.procesar_mensaje(await ws.receive_text())`; `except WebSocketDisconnect`/`except Exception:  # noqa: BLE001`; `finally: await servicio.dispositivo_desconectado(conn)` (solo si se registró).
  El servicio sale de `ws.app.state.servicio`. En `main.py` solo añadir `app.include_router(dispositivo.router)` (junto a los existentes). `/ws/stream` no se toca.
- **Hecho cuando:** `pytest tests/test_ws_dispositivo.py -q` pasa, `pytest -q` completo pasa y `ruff check app tests` sin errores.

## T19 — `lifespan`, servicio real y log agregado  `[x]`
- **Cubre:** RF-22, RF-24, RNF-08
- **Depende de:** T14, T16, T18
- **Archivos:** `backend/app/main.py` (modificar)
- **Qué hacer:** definir `@asynccontextmanager async def lifespan(app)`: si `not hasattr(app.state, "servicio")` crear `ServicioPruebas(RepoPostgres(settings))`; configurar el logger `swayscan` a nivel INFO con un `StreamHandler` si no tiene handlers; lanzar `asyncio.create_task(servicio.arrancar())` (cierra huérfanas sin bloquear el arranque) y
  una tarea de fondo que cada 10 s llame `servicio.resumen_descartes()` y, si devuelve texto, lo registre con `logger.warning`; cancelar ambas tareas al cerrar. Pasar `lifespan=lifespan` a `FastAPI(...)`. No cambiar CORS ni routers.
- **Hecho cuando:** `pytest -q` pasa completo (los `with TestClient` ejecutan el lifespan con el servicio en memoria de la fixture; no debe aparecer ningún intento de conexión a PostgreSQL ni tardar > 5 s) y `ruff check app tests` sin errores.

## T20 — Dockerfile: ping del WebSocket  `[x]` `[P]`
- **Cubre:** RF-23, RNF-05
- **Depende de:** —
- **Archivos:** `backend/Dockerfile` (modificar)
- **Qué hacer:** en el `CMD` añadir `"--ws-ping-interval", "2", "--ws-ping-timeout", "2"` tras `"--reload"` y un comentario en español (detección de caída del dispositivo en ≤ 4 s, RNF-05). No tocar nada más.
- **Hecho cuando:** `grep -n "ws-ping" backend/Dockerfile` muestra las dos opciones y `grep -n latest backend/Dockerfile` sin resultados.

## T21 — `docker-compose.yml`: migraciones y simulador opcional  `[x]`
- **Cubre:** RF-28, RF-32, RNF-10, RNF-12
- **Depende de:** T13, T20, T22
- **Archivos:** `docker-compose.yml` (modificar)
- **Qué hacer:** según plan §3.5: añadir arriba (antes de `services:`) `x-backend: &backend` con `build: ./backend` e `image: swayscan-backend:dev`; en `backend` sustituir `build: ./backend` por `<<: *backend` (resto igual) y añadir en `depends_on` `migraciones: {condition: service_completed_successfully}`;
  servicio `migraciones` (`<<: *backend`, `command: ["python","-m","app.infra.migraciones"]`, `environment` con exactamente las mismas variables de BD (con `${VAR:?...}`) que `backend`, **sin** `CORS_ORIGINS`, `volumes: ["./backend:/app"]`, `depends_on` postgres `service_healthy`, `restart: "no"`);
  servicio `simulador` (`<<: *backend`, `profiles: ["simulador"]`, `command: ["python","/scripts/simulador_esp32.py","--url","ws://backend:8000/ws/dispositivo"]`, `volumes: ["./scripts:/scripts:ro"]`, `depends_on: [backend]`, `restart: "no"`, sin variables de entorno, comentario: datos SIMULADOS y que no arranca con `up -d`).
  Mantener `postgres`/`mongo` sin `ports:` y los puertos publicados en `127.0.0.1`. Sin `latest`. Comentarios breves en español.
- **Hecho cuando:** `python -c "import yaml; d=yaml.safe_load(open('docker-compose.yml')); assert 'migraciones' in d['services'] and d['services']['simulador']['profiles']==['simulador']; assert 'ports' not in d['services']['postgres'] and 'ports' not in d['services']['mongo']"` (con el Python del venv; PyYAML está en `requirements.txt`) no falla; `grep -in latest docker-compose.yml` sin resultados.
  (`docker compose config -q` lo ejecuta la verificación I01 en T31.)

## T22 — Simulador del ESP32 (núcleo)  `[x]`
- **Cubre:** RF-02, RF-04, RF-05, RF-06, RF-07, RF-29, RF-30, RF-32, RNF-01, RNF-13
- **Depende de:** T01
- **Archivos:** `scripts/simulador_esp32.py` (nuevo; la carpeta `scripts/` no existe)
- **Qué hacer:** módulo con docstring en español que declare que **todos sus datos son SIMULADOS** (no representan a una persona ni derivan de mediciones) y la fórmula de la señal (plan §3.6). Implementar la clase `Simulador` y `MODOS` (plan §3.6) y `main()` con `argparse` (`--url` obligatorio, `--modo`, `--hz`, `--version-contrato`, `--cantidad`, `--desconecta-tras`) que corre `asyncio.run(Simulador(...).ejecutar())` y sale limpio con Ctrl+C.
  En esta tarea: modo `normal` completo. `ejecutar()`: `websockets.asyncio.client.connect(url)`; envía `presentacion` (`contrato`, `firmware="simulador-0.1"`, `origen="simulado"`, `calibracion="SIMULADO"`), activa `presentado`; bucle de lectura de comandos (JSON): `iniciar` → responde `aceptado` y arranca la tarea de muestras con `prueba_id` y `seq=0`; `detener` (mismo `prueba_id`) → responde `aceptado` y para la tarea;
  `tarar` → espera 0.5 s y responde `terminado`; cada comando se guarda en `comandos` con `recibido_en=time.monotonic()`. Muestras: `{"tipo":"muestra","prueba_id","seq","t_ms","celdas_kg":{C1..C4 con 3 decimales},"origen":"simulado"}` a `--hz` con planificación absoluta (`proximo += 1/hz`; `await asyncio.sleep(max(0, proximo - now))`).
  Al cerrarse la conexión (normal o por el backend) guardar `cierre` (código y motivo de `ConnectionClosed`) y activar `terminado`; la tarea de muestras se cancela. No reconecta. No lee variables de entorno ni `.env`. Contadores en `enviadas` (claves: `validas, invalidas, saltadas, duplicadas, fuera_de_orden, sin_prueba`).
- **Hecho cuando:** `python -m py_compile scripts/simulador_esp32.py`, `python scripts/simulador_esp32.py --ayuda` equivalente (`--help`) imprime los argumentos sin conectar, y `ruff check --config backend/pyproject.toml scripts/simulador_esp32.py` sin errores.

## T23 — Simulador: modos de fallo  `[x]`
- **Cubre:** RF-03, RF-06, RF-11, RF-17, RF-18, RF-19, RF-23, RF-31, RNF-01
- **Depende de:** T22
- **Archivos:** `scripts/simulador_esp32.py` (modificar)
- **Qué hacer:** implementar los modos de plan §3.6 sobre el núcleo: `sin_presentacion` (se conecta y no envía nada hasta que el backend cierra; `presentado` nunca se activa); `version_incompatible` (`contrato="2.0"`); `sin_prueba` (tras presentarse envía `cantidad` muestras con `prueba_id` nulo a `--hz`, incrementa `enviadas["sin_prueba"]`, luego queda inactivo);
  `invalidas` (en prueba, cada 3ª muestra es inválida rotando los 4 tipos del plan; incrementa `invalidas`/`validas`; el `seq` de las inválidas no avanza el contador de válidas: las válidas siguen su `seq` propio 0,1,2… sin huecos); `salta_seq` (al llegar a `seq==5` incrementa el siguiente `seq` en 3 y `saltadas=3`);
  `duplica` (tras cada 5ª muestra la reenvía idéntica; `duplicadas` += 1); `desordena` (cada 10 muestras envía la `n+1` antes que la `n`; `fuera_de_orden` += 1); `desconecta` (tras `desconecta_tras` muestras llama a `ws.transport.abort()` sin cierre limpio); `rechaza_iniciar` (responde `rechazado` con motivo `"simulado"` a `iniciar` y no envía muestras; `detener`/`tarar` normales);
  `no_responde` (ignora todos los comandos, no responde ni envía muestras). Validar que `--modo` ∈ `MODOS` (error claro si no). Cada mensaje de presentación y de muestra lleva `origen:"simulado"`.
- **Hecho cuando:** `py_compile` y `ruff check --config backend/pyproject.toml scripts` sin errores; `python scripts/simulador_esp32.py --url ws://127.0.0.1:1/x --modo inexistente` termina con error de argumento sin traza de conexión. (El comportamiento contra el backend lo comprueban F05..F32 en T31.)

## T24 — Núcleo de la verificación  `[x]`
- **Cubre:** RF-33, RF-36, RNF-07, RNF-09
- **Depende de:** T22
- **Archivos:** `scripts/verificacion/__init__.py` (vacío), `scripts/verificacion/nucleo.py` (nuevo)
- **Qué hacer:** utilidades compartidas, solo stdlib (+ `websockets` ya instalada), sin imprimir jamás valores de `.env`:
  `RAIZ = Path(__file__).resolve().parents[2]`; `class Tabla` con `registrar(id, descripcion, requisitos, ok, detalle="")`, `imprimir()` (columnas Id | Comprobación | Requisitos | PASA/FALLA | Detalle; antes de imprimir **sustituye por `***` cualquier valor secreto** presente en el texto) y `todo_ok()`;
  `def comprobar(tabla, id, descripcion, requisitos, fn)` que ejecuta `fn() -> (bool, str)` capturando `Exception  # noqa: BLE001` (FALLA con el nombre de la excepción, nunca el mensaje completo si pudiera contener secretos);
  `docker(*args, timeout=120, entrada=None) -> (rc, salida)` (`subprocess.run(["docker","compose",*args], cwd=RAIZ, capture_output, text, encoding="utf-8", errors="replace")`; si `docker` no está en `PATH` y existe `C:\Users\Mariana\AppData\Local\Programs\DockerDesktop\resources\bin`, añadirlo a `PATH` del proceso);
  `psql(sql) -> str` (`docker("exec","-T","postgres","sh","-c",'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tA -c "<sql>"')` con comillas escapadas; devuelve stdout recortado; el SQL solo contiene literales fijos o UUID validados con regex);
  `mongo_eval(js) -> str` (`mongosh -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin --quiet --eval ...` dentro del contenedor);
  `base_url() -> str` (de `docker compose port backend 8000`; caché), `http(metodo, ruta, cuerpo=None, timeout=10) -> (status, json_o_texto, segundos)` con `urllib.request` (capturar `HTTPError` para devolver su cuerpo y código; `ConnectionError`/`URLError` → status 0);
  `esperar(cond, timeout, intervalo=0.25) -> bool`; `esperar_salud_ok(timeout)`; `num_registros() -> int` (`SELECT count(*) FROM pruebas`); `ids_registros() -> set[str]`; `secretos() -> list[str]` (lee `.env` de la raíz en memoria y devuelve los valores de `POSTGRES_PASSWORD` y `MONGO_PASSWORD`; devuelve `[]` si no existen; nunca los imprime ni escribe);
  `contiene_secreto(texto) -> bool`; `estado() -> dict` (GET /estado); `class SimActivo` y `async def con_simulador(modo="normal", espera_presentacion=True, **kw)` (context manager asíncrono: crea `Simulador(ws_url(), modo, **kw)`, lo ejecuta en una `asyncio.Task`, espera `presentado` ≤ 5 s si `espera_presentacion`, `yield` del simulador y cancela la tarea al salir);
  `ws_url() -> str` (`ws://127.0.0.1:<puerto de base_url>/ws/dispositivo`); `async def http_a(...)` = `await asyncio.to_thread(http, ...)`. Importar el simulador con `sys.path.insert(0, str(RAIZ / "scripts"))` y `from simulador_esp32 import Simulador`.
- **Hecho cuando:** `python -m py_compile scripts/verificacion/nucleo.py` y `ruff check --config backend/pyproject.toml scripts` sin errores; `python -c "import sys; sys.path.insert(0,'scripts'); from verificacion import nucleo; t=nucleo.Tabla(); t.registrar('X','prueba','RF-00',True); t.imprimir()"` imprime una fila PASA sin tocar Docker.

## T25 — Verificación: grupo de infraestructura (T16 de la 001)  `[x]`
- **Cubre:** RF-34, RF-36 (y los RF/RNF de la 001 de la tabla I01..I12 del plan §4.1)
- **Depende de:** T24
- **Archivos:** `scripts/verificacion/grupo_infra.py` (nuevo)
- **Qué hacer:** `def ejecutar(tabla)` que registra, con `comprobar`, las filas **I01..I12** de plan §4.1 usando `docker(...)`, `http(...)`, `esperar(...)`:
  I01 `docker("config","-q")` rc 0 (salida descartada). I02 escribe un archivo temporal (`tempfile.TemporaryDirectory`) con el contenido de `.env` sin la línea `POSTGRES_PASSWORD` y ejecuta `docker("--env-file", tmp, "config", "-q")`: rc ≠ 0, la salida contiene `POSTGRES_PASSWORD` y `not contiene_secreto(salida)`; borra el temporal.
  I03 inserta dato de prueba (`CREATE TABLE verif_tmp(x int); INSERT ...` en Postgres; `db.verif_tmp.insertOne({x:1})` en Mongo con `mongo_eval`), guarda `max(aplicada_en)` de `schema_migraciones`, `docker("down")` (**sin `-v`**), `t0`, `docker("up","-d")`, `esperar_salud_ok(120)`, tiempo ≤ 120 s, datos presentes, `max(aplicada_en)` igual, y borra `verif_tmp` en ambas bases (en `finally`).
  I04 máximo de 3 `GET /health` < 1.0 s. I05/I06 con `docker("ps","--format","json")` (una línea JSON por servicio o lista; parsear ambos casos; campo `Publishers`): postgres/mongo sin publisher con `PublishedPort` > 0; backend y frontend con `URL` `127.0.0.1`.
  I07/I08: `docker("stop","postgres")`, `/health` en ≤ 3 s con `postgres=="no_disponible"` y `estado=="degradado"`; `docker("start","postgres")`; `esperar` salud `ok` ≤ 60 s; `StartedAt` del backend (`docker inspect -f {{.State.StartedAt}} $(docker compose ps -q backend)` vía `subprocess`) sin cambios; ídem `mongo`. I09 ambas paradas a la vez (≤ 3 s, ambas `no_disponible`) y recuperación.
  I10 `GET` a `http://127.0.0.1:<puerto de docker("port","frontend","4200")>/` → 200 y contiene `<app-root`. I11 `docker("logs","--no-color")` y el cuerpo de `/health` no contienen secretos (detalle solo "no encontrado"/"ENCONTRADO"). I12 `/health` ok y los logs del backend no contienen `SerialException`.
  Cada comprobación que detenga servicios debe reiniciarlos en `finally` (el entorno debe quedar sano aunque falle).
- **Hecho cuando:** `py_compile` y `ruff check --config backend/pyproject.toml scripts` sin errores; `grep -n "down" scripts/verificacion/grupo_infra.py` no contiene `-v`; (ejecución real en T31).

## T26 — Verificación: flujo A (conexión, control y ciclo de vida)  `[x]`
- **Cubre:** RF-02, RF-03, RF-05, RF-08..RF-10, RF-12..RF-16, RF-26..RF-28, RF-35, RNF-01..RNF-03, RNF-06
- **Depende de:** T24, T23
- **Archivos:** `scripts/verificacion/grupo_flujo_a.py` (nuevo)
- **Qué hacer:** `def ejecutar(tabla)` que registra las filas **F01, F03, F04, F05, F06, F07, F08, F09, F10, F11, F12, F13, F14, F15, F16, F17, F35** de plan §4.1. Cada una implementada como función `async` ejecutada con `asyncio.run` dentro de `comprobar`, con `con_simulador(...)`, `http_a(...)` y `psql(...)`:
  F01 `SELECT to_regclass('pruebas')` y `to_regclass('schema_migraciones')` no nulos (F02, la migración rota, también aquí: crea carpeta temporal con copia de `backend/migrations/*.sql` + `0099_rota.sql` con `SELECT esto_no_es_sql;`, ejecuta `docker("run","--rm","--no-deps","-v",f"{tmp}:/app/migrations","migraciones")`, rc ≠ 0, salida contiene `0099_rota`, y `schema_migraciones` no contiene `0099`; si Docker no puede montar, falla con detalle).
  F03/F04 sin simulador. F05 `con_simulador("sin_presentacion", espera_presentacion=False)`: tras 1 s el estado no muestra dispositivo. F06 `version_incompatible`: tras ≤ 3 s `sim.cierre[0]==4001` y estado sin dispositivo. F07 `normal`: estado con `origen "simulado"`, `calibracion "SIMULADO"`, `firmware` que empieza por `simulador`.
  F08 lote de cuerpos inválidos → todos 422 y `num_registros()` sin cambio. F09 `POST /pruebas {"condicion":2,"duracion_s":30}` → 201, UUID, `segundos < 1`, el comando `iniciar` en `sim.comandos` con el mismo `prueba_id` y `recibido_en - t_peticion ≤ 0.5`, fila en PG con condición 2, duración 30, `activa`, `SIMULADO`, `simulado`.
  F10 segundo POST → 409 `prueba_activa` con `prueba_id` igual y registros iguales. F11 tarar → 409 y ningún `tarar` en `sim.comandos`. F12 dejar correr hasta cumplir 10 s totales (prueba de duración 10 s): dos consultas de `/estado` con `recibidas` crecientes, medición de `/health`+`/estado` < 1 s; al terminar `frecuencia_hz` ∈ [9.5, 10.5] (leerla de la prueba antes de que termine, p. ej. a los 8 s).
  F13 nueva prueba larga (60 s), a los 2 s `POST detener` → 200 `detenida`; `recibidas` leído de la respuesta no cambia en una segunda consulta de PG 1 s después; registro `detenida` con `fin_en` no nulo y `recibidas`/`perdidas` iguales a los de la respuesta; `detener` en `sim.comandos`; estado sin prueba. F14 detener otra vez → 409 `prueba_no_activa`.
  F15 duración 3 s sin detener: a los 4.5 s estado sin prueba, registro `completada`, `detener` en `sim.comandos`. F16 tarar sin prueba → 200 `terminado`, `ultima_tara` no nulo en `/estado`, `tarar` en `sim.comandos`. F17 las respuestas de iniciar/detener/estado de las pruebas anteriores tenían `origen "simulado"` (se guardan en variables). F35 todos los `sim.comandos` tienen `tipo` e `id`, y `prueba_id` en iniciar/detener.
  Reglas: cada escenario termina deteniendo la prueba activa que haya creado (`POST detener` en `finally`) y cancelando su simulador.
- **Hecho cuando:** `py_compile` y `ruff check --config backend/pyproject.toml scripts` sin errores; el archivo define exactamente las funciones de las 17 filas (comprobar con `grep -c "comprobar(" scripts/verificacion/grupo_flujo_a.py` ≥ 17).

## T27 — Verificación: flujo B (recepción de muestras)  `[x]`
- **Cubre:** RF-07, RF-17, RF-18, RF-19, RF-20, RF-21, RF-35, RNF-08
- **Depende de:** T24, T23
- **Archivos:** `scripts/verificacion/grupo_flujo_b.py` (nuevo)
- **Qué hacer:** `def ejecutar(tabla)` con las filas **F18, F19, F20, F21, F22, F23, F33, F34** de plan §4.1 (mismo estilo que T26):
  F18 `normal` sin prueba 5 s: `descartadas_sin_prueba` igual antes/después y el simulador no envía (`enviadas` todo 0). F19 leer `descartadas_sin_prueba` antes, `con_simulador("sin_prueba", cantidad=20)`, esperar hasta que suba en 20 (≤ 8 s); `num_registros()` igual; `docker("logs","--no-color","backend")` con menos de 20 líneas que contengan `Descartadas`.
  F20 iniciar (duración 4 s) con `invalidas`, esperar `completada`; contadores de la respuesta/registro PG: `invalidas == sim.enviadas["invalidas"]`, `validas == sim.enviadas["validas"]`, `sim.terminado` no activado (conexión abierta). F21 `salta_seq` → `perdidas == 3`. F22 `duplica` → `duplicadas == sim.enviadas["duplicadas"]` y `validas` = enviadas únicas. F23 `desordena` → `fuera_de_orden == sim.enviadas["fuera_de_orden"]`.
  Para leer contadores finales: tras `completada`, `psql("SELECT recibidas,validas,invalidas,fuera_de_orden,duplicadas,perdidas FROM pruebas WHERE id='<uuid>'")` (UUID de la respuesta de iniciar, validado con regex).
  F33: durante una prueba abrir `websockets` a `ws://127.0.0.1:<puerto>/ws/stream` y comprobar que no llega ningún mensaje en 2 s (`asyncio.wait_for(recv, 2)` → TimeoutError = PASA); `mongo_eval("db.getCollectionNames().length")` == 0 (`MONGO_DB` desde el propio contenedor: `db.getSiblingDB(process.env.MONGO_INITDB_DATABASE)`).
  F34: el simulador envía además un mensaje de `tipo` desconocido por su socket (exponer en `Simulador` un método `async enviar_crudo(texto)` si no existe; añadirlo en esta tarea si falta) y la conexión sigue abierta (estado conectado tras 1 s); y ninguna respuesta de `/estado` de este grupo contiene secretos.
- **Hecho cuando:** `py_compile` y `ruff check --config backend/pyproject.toml scripts` sin errores; `grep -c "comprobar(" scripts/verificacion/grupo_flujo_b.py` ≥ 8.

## T28 — Verificación: flujo C (fallos y recuperación)  `[x]`
- **Cubre:** RF-06, RF-09, RF-11, RF-22, RF-23, RF-24, RF-25, RF-32, RF-35, RNF-04, RNF-05
- **Depende de:** T24, T23, T21
- **Archivos:** `scripts/verificacion/grupo_flujo_c.py` (nuevo)
- **Qué hacer:** `def ejecutar(tabla)` con las filas **F24, F25, F26, F27, F28, F29, F30, F31, F32** de plan §4.1:
  F24 `rechaza_iniciar`: POST → 502 con `error.codigo=="dispositivo_rechazo"` y `error.prueba_id`; `psql` estado de ese id = `fallida`; `/estado.prueba_activa` nulo. F25 `no_responde`: POST → 504 en ≤ 2.5 s, registro `fallida`; `POST /dispositivo/tarar` → 504 en ≤ 5.5 s.
  F26 con `normal`: dos `POST /pruebas` simultáneos con `threading.Thread`/`asyncio.gather(asyncio.to_thread…)`: un 201 y un 409; `num_registros()` +1; detener la creada. F27 dos simuladores: el segundo (`espera_presentacion=False`) recibe `cierre[0]==4002` y el primero sigue conectado en `/estado`; con prueba activa del primero, sigue `activa`.
  F28 `docker("stop","postgres")`; POST → 503 `postgres_no_disponible`; `sim.comandos` sin `iniciar`; `docker("start","postgres")` y `esperar_salud_ok(60)` en `finally`. F29 prueba larga (60 s), `docker("stop","postgres")`, comprobar que `recibidas` de `/estado.prueba_activa.contadores` crece en 2 s, `docker("start","postgres")`, esperar PG, `POST detener` (aceptar `advertencias` con `registro_no_cerrado`), y si el registro quedó `activa` en PG, el escenario lo cierra con `UPDATE pruebas SET estado='interrumpida' WHERE id='<uuid>'`.
  F30 `desconecta` (`desconecta_tras=10`): tras iniciar prueba larga, en ≤ 5 s el estado no muestra dispositivo ni prueba y el registro es `interrumpida`; nuevo simulador `normal`: tras 3 s `enviadas` sin muestras ni prueba activa (RF-07). F31 prueba larga activa, `docker("restart","backend")`, `esperar_salud_ok(90)`, registro `interrumpida` y `/estado.prueba_activa` nulo (el simulador en proceso se cancela).
  F32: `docker("ps","--format","json")` no lista `simulador` tras el `up -d` normal; `docker("--profile","simulador","up","-d","simulador")`; `esperar` ≤ 15 s `/estado.dispositivo.conectado` con `origen "simulado"`; `docker("pause","simulador")`; `esperar` ≤ 5 s a que `conectado` sea falso (medir); `docker("unpause","simulador")`; `finally`: `docker("rm","-sf","simulador")` (con `--profile simulador`).
  Todo `finally` restaura PG/Mongo/backend/simulador.
- **Hecho cuando:** `py_compile` y `ruff check --config backend/pyproject.toml scripts` sin errores; `grep -n "down" scripts/verificacion/grupo_flujo_c.py` sin `-v`; `grep -c "comprobar(" scripts/verificacion/grupo_flujo_c.py` ≥ 9.

## T29 — Orquestador `verificar_entorno.py`  `[x]`
- **Cubre:** RF-33, RF-35, RF-36, RF-37, RNF-07, RNF-09
- **Depende de:** T25, T26, T27, T28
- **Archivos:** `scripts/verificar_entorno.py` (nuevo)
- **Qué hacer:** `main() -> int`: `sys.path.insert(0, str(RAIZ/"scripts"))`; `argparse` con `--solo {infra,flujo}` opcional. Pasos: (1) comprobar que `.env` existe (sin leerlo para imprimir); guardar **antes**: hash SHA-256 de `.env`, `git status --porcelain` y la salida de `git rev-parse HEAD`; `docker("up","-d")` y `esperar_salud_ok(120)`; guardar `ids_antes = ids_registros()` y `n_antes = num_registros()` y, por cada UUID de `ids_antes`, sus filas completas (`SELECT md5(t::text) FROM pruebas t ORDER BY id`) para F37.
  (2) `try:` ejecutar `grupo_infra.ejecutar(tabla)` y `grupo_flujo_a/b/c.ejecutar(tabla)` (según `--solo`); `finally:` limpieza **siempre**: `docker("start","postgres","mongo")`, `docker("up","-d")`, `docker("--profile","simulador","rm","-sf","simulador")`, `esperar_salud_ok(120)`; borrar los registros que no estaban en `ids_antes` y tengan `origen='simulado'` (`DELETE FROM pruebas WHERE origen='simulado' AND id NOT IN (...)` con UUID validados; si `ids_antes` está vacío, `DELETE FROM pruebas WHERE origen='simulado'`).
  (3) registrar **F36** (hash de `.env` y `git status --porcelain` iguales que antes; la salida no contiene secretos), **F37** (`/health` ok, `num_registros()==n_antes`, md5 de los registros previos iguales, el servicio `simulador` no está en `docker ps`) y **T** (duración total ≤ 600 s). (4) `tabla.imprimir()`; devolver 0 solo si `tabla.todo_ok()`. Nunca `down -v`; nunca imprimir `.env`. `if __name__ == "__main__": raise SystemExit(main())`. Imprimir al inicio una línea indicando que usa datos SIMULADOS y que no borra volúmenes.
- **Hecho cuando:** `python -m py_compile scripts/verificar_entorno.py` y `ruff check --config backend/pyproject.toml scripts` sin errores; `python scripts/verificar_entorno.py --help` imprime la ayuda sin ejecutar Docker; `grep -n -- "-v" scripts/verificar_entorno.py scripts/verificacion/*.py` no muestra `down ... -v`.

## T30 — README: simulador, verificación y migraciones  `[x]`
- **Cubre:** RF-28, RF-32, RF-38
- **Depende de:** T21, T29
- **Archivos:** `README.md` (añadir secciones, no reescribir el resto)
- **Qué hacer:** tras "Entorno con Docker (desarrollo)" añadir: **Migraciones** (qué son, `backend/migrations/NNNN_nombre.sql`, se aplican solas al `docker compose up -d`, comando sin contenedores `cd backend && python -m app.infra.migraciones`, inmutables, qué pasa si fallan);
  **Simulador del ESP32** (datos **SIMULADOS**, señal no representativa, desde el host: `backend/.venv/Scripts/python scripts/simulador_esp32.py --url ws://127.0.0.1:8000/ws/dispositivo`, como servicio opcional: `docker compose --profile simulador up -d simulador` / `docker compose --profile simulador rm -sf simulador`, tabla de modos de fallo, aviso de que la recarga del backend corta la conexión);
  **Control de pruebas por REST** (enlaces a `docs/contratos/rest-v1.md` y `esp32-backend-v1.md`); **Verificación automática** (`python scripts/verificar_entorno.py`, qué hace, ≤ 10 min, deja el entorno sano, no borra volúmenes, no imprime secretos, qué filas I01..I12/F01..F37 comprueba y que **quedan manuales**: consola del navegador, indicación visual, recarga en caliente, acceso remoto, clon limpio, Linux, volumen vacío).
- **Hecho cuando:** el README contiene literalmente `python scripts/verificar_entorno.py`, `--profile simulador` y `python -m app.infra.migraciones`.

## T31 — Verificación E2E con Docker (persona + agente principal)  `[x]`
- **Cubre:** RF-01..RF-38 (comprobables), RNF-01..RNF-13
- **Depende de:** T01–T30
- **Archivos:** ninguno (el resultado se anota en `docs/contexto/estado.md`)
- **Qué hacer / criterios:**
  1. **La persona autoriza** en los permisos de Claude el comando `python scripts/verificar_entorno.py` (y, si lo pide, `backend/.venv/Scripts/python.exe scripts/verificar_entorno.py`).
  2. Primera vez: `docker compose up -d --build` (reconstruye la imagen por el cambio del `CMD`; necesita unos MB de disco) y comprobar que `docker compose ps` muestra `migraciones` terminada (exit 0) y `backend` arriba.
  3. Ejecutar `python scripts/verificar_entorno.py`: PASA si el código de salida es 0 y todas las filas I01..I12, F01..F37 y T son PASA; en 2.º intento tras un fallo, corregir y repetir.
  4. Pruebas estáticas: `cd backend && .venv/Scripts/python.exe -m pytest -q` y `ruff check app tests`, `ruff check --config backend/pyproject.toml scripts`.
  5. **Manuales (persona):** consola del navegador sin errores e indicación visual (RF-09/10 de la 001); recarga en caliente; RF-28 con volumen vacío (otro proyecto compose o `down -v` solo si los datos no importan); acceso remoto (RNF-08), clon limpio + README (RF-13 de la 001, RF-38); Linux (RNF-07).
  6. Aprobar **D-008** (plan §6) para que el agente principal la escriba en `docs/contexto/decisiones.md`; actualizar `estado.md`.
- **Hecho cuando:** la persona confirma la tabla y los manuales, y se anota en `docs/contexto/estado.md`.

## Matriz RF / RNF → tareas
| Requisito | Tareas |
|---|---|
| RF-01 | T01, T04, T05, T31 |
| RF-02 | T01, T04, T05, T08, T09, T17, T18, T22, T26 (F05, F07) |
| RF-03 | T01, T04, T05, T08, T09, T17, T18, T23, T26 (F06) |
| RF-04 | T01, T04, T05, T22 |
| RF-05 | T01, T10, T11, T22, T26 (F09, F35) |
| RF-06 | T01, T10, T11, T22, T23, T28 (F25) |
| RF-07 | T01, T18, T22, T27 (F18), T28 (F30) |
| RF-08 | T10, T11, T14, T15, T16, T26 (F08, F09) |
| RF-09 | T10, T11, T15, T16, T26 (F10), T28 (F26) |
| RF-10 | T10, T11, T15, T26 (F04) |
| RF-11 | T10, T11, T14, T15, T23, T28 (F24, F25, F28) |
| RF-12 | T10, T11, T15, T16, T26 (F13, F14) |
| RF-13 | T10, T11, T26 (F15) |
| RF-14 | T06, T07, T09, T15, T16, T26 (F03, F12) |
| RF-15 | T10, T11, T15, T16, T26 (F11, F16) |
| RF-16 | T02, T15, T16 |
| RF-17 | T01, T08, T09, T23, T27 (F19) |
| RF-18 | T04, T05, T08, T09, T23, T27 (F20) |
| RF-19 | T06, T07, T08, T09, T23, T27 (F21, F22, F23) |
| RF-20 | T01, T06, T07, T09, T26 (F12) |
| RF-21 | T09, T27 (F33) |
| RF-22 | T09, T10, T11, T28 (F29) |
| RF-23 | T08, T10, T11, T20, T23, T28 (F30) |
| RF-24 | T10, T11, T14, T19, T28 (F31) |
| RF-25 | T08, T09, T17, T18, T28 (F27) |
| RF-26 | T03, T10, T11, T14, T26 (F09, F13) |
| RF-27 | T02, T03, T10, T14, T26 (F09, F17) |
| RF-28 | T03, T12, T13, T21, T26 (F01, F02), T25 (I03), T30, T31 |
| RF-29 | T22, T26 (F07) |
| RF-30 | T22, T23, T30 |
| RF-31 | T23, T27, T28 |
| RF-32 | T21, T22, T28 (F32), T30 |
| RF-33 | T24, T29, T31 |
| RF-34 | T25 (I01..I12) |
| RF-35 | T26, T27, T28 |
| RF-36 | T24, T29 (F36) |
| RF-37 | T29 (F37) |
| RF-38 | T30, T31 |
| RNF-01 | T22, T26 (F12) |
| RNF-02 | T16, T26 (F09, F12), T25 (I04) |
| RNF-03 | T10, T11, T26 (F09, F13) |
| RNF-04 | T10, T11, T28 (F25) |
| RNF-05 | T20, T18, T28 (F30, F32) |
| RNF-06 | T09, T18, T26 (F12) |
| RNF-07 | T24, T25 (I11), T29 (F36), T27 (F34) |
| RNF-08 | T09, T19, T27 (F19) |
| RNF-09 | T29 (fila T), T31 |
| RNF-10 | T13, T25 (I03), T31 |
| RNF-11 | T04, T06, T08, T10, T12, T15, T17 |
| RNF-12 | T14, T21, T22 (sin dependencias nuevas: `websockets`, `psycopg`, stdlib) |
| RNF-13 | T01, T22 |

---

# Enmienda 2026-12-12 (D-009): lecturas crudas del HX711 — tareas T32–T44

- **Plan:** [plan.md §7](plan.md) (los apartados "§7.x" se refieren a él). **No se desmarca T01–T31**: la enmienda las modifica con tareas nuevas. T31 (E2E) se vuelve a ejecutar en T44 sobre la versión enmendada.
- Las reglas generales del inicio de este archivo siguen vigentes (español, no tocar `firmware/`, `frontend/`, `.env`; no `curl`, no `docker compose config` sin `-q`, no `down -v`; sin dependencias nuevas; cambios mínimos, sin reformatear).
- **Sin migración nueva**: `backend/migrations/0001_pruebas.sql` no se toca (plan §7.5). Tampoco cambian `app/ws/dispositivo.py`, `app/api/pruebas.py`, `app/infra/*`, `app/main.py`, `docker-compose.yml` ni `Dockerfile`.
- Orden: contratos (T32–T33) → tests (T34, T36–T38) → implementación de dominio (T35, T39) → simulador (T40) → verificación (T41–T42) → README (T43) → E2E (T44).
- Entre T34 y T39 la suite completa `pytest -q` **puede fallar** (los tests nuevos van antes que el código); cada tarea indica qué archivo debe pasar. Al terminar T39 debe pasar todo.

## T32 — Contrato ESP32 ↔ backend: lecturas crudas  `[x]` `[P]`
- **Cubre:** RF-01, RF-02, RF-04, RF-05, RF-06, RF-18, RNF-13
- **Depende de:** —
- **Archivos:** `docs/contratos/esp32-backend-v1.md` (modificar; la cabecera sigue siendo "versión 1.0")
- **Qué hacer** (plan §7.1, §7.4; enmienda §3):
  1. §3.1 `presentacion`: eliminar la fila `calibracion` y quitarla del ejemplo (usar el ejemplo de plan §7.1, `firmware` `simulador-0.2`); añadir la frase "El dispositivo no calibra ni conoce la calibración; la asigna el backend. Si envía `calibracion`, se ignora."
  2. §3.2 `muestra`: sustituir `celdas_kg` por `celdas_crudo` con la descripción: exactamente las claves `C1..C4` (montaje `C3 C2 / C4 C1`); valores **enteros** con signo de 24 bits (−8 388 608 … 8 388 607) tal como los entrega el HX711, **sin tara, sin factor, sin promediar** (una conversión por muestra); el signo depende del cableado de cada celda; un valor decimal (`1.5`, `1.0`), booleano o fuera de rango es inválido; sin rangos físicos. Mantener "no existe el campo `total`". Ejemplo **SIMULADO** de plan §7.1. Reescribir la frase "El total se calcula en el backend a partir de `celdas_kg`" como "El total, si se necesita, lo calcula el backend".
  3. §3.3 `respuesta`: para `tarar` con `resultado = "terminado"` añadir los campos obligatorios `vacio_crudo` (objeto `C1..C4`, media de las lecturas crudas en cuentas, número con decimales, dentro del rango de 24 bits) y `lecturas` (entero ≥ 1); una respuesta `terminado` sin ellos o con ellos inválidos se trata como `rechazado`. Ejemplo **SIMULADO** de plan §7.1.
  4. §4 comandos: `tarar` = "pide al dispositivo medir el vacío (plataforma descargada) y devolver sus medias crudas; el dispositivo **no** guarda ni aplica la tara"; añadir el campo opcional `lecturas` (int ≥ 1, lo fija el backend; ejemplo `{"tipo":"tarar","id":"c3","lecturas":30}`); espera máxima 5 s (a 10 SPS, 30 lecturas ≈ 3 s).
  5. §6: en "Estructura inválida" añadir "valor que no es entero o está fuera de −8 388 608 … 8 388 607".
  6. §8 Cambios: añadir la entrada "1.0 (2026-12-12, redefinida antes de su integración por la enmienda de la spec 003, D-009): `celdas_kg` → `celdas_crudo` (enteros de 24 bits), se elimina `presentacion.calibracion`, `tarar` devuelve `vacio_crudo` y `lecturas`."
  7. Párrafo inicial: sustituir "hoy el firmware habla el Serial v1 a 5 Hz" por "hoy el firmware habla el Serial v1 a 5 Hz con kg; la 006 enviará crudos a 10 Hz".
- **Hecho cuando:** `grep -c "celdas_kg" docs/contratos/esp32-backend-v1.md` ≤ 1 (solo la entrada de "Cambios"); `grep -c "celdas_crudo\|vacio_crudo\|8 388 607" docs/contratos/esp32-backend-v1.md` ≥ 6; `grep -n "calibracion" docs/contratos/esp32-backend-v1.md` solo aparece en frases que dicen que no se envía/se ignora o en "Cambios".

## T33 — Contrato REST v1.1: tarar con vacío y estado  `[x]` `[P]`
- **Cubre:** RF-14, RF-15, RF-16
- **Depende de:** —
- **Archivos:** `docs/contratos/rest-v1.md` (modificar; sigue "versión 1.1")
- **Qué hacer** (plan §7.2): (1) `POST /dispositivo/tarar`: éxito `200` con `{"resultado","ultima_tara","vacio_crudo","lecturas"}` (ejemplo de plan §7.2, **SIMULADO**); añadir al `502 dispositivo_rechazo` "o el dispositivo respondió `terminado` sin un vacío válido". (2) `GET /estado`: quitar `calibracion` de `dispositivo` (en el ejemplo con dispositivo, en el de sin dispositivo y en las frases que lo mencionen); añadir `ultimo_vacio` (`{"vacio_crudo":{C1..C4},"lecturas":n}` o `null`) con el ejemplo de plan §7.2; documentar que `ultima_tara` y `ultimo_vacio` son `null` hasta la primera tara, se conservan mientras el backend viva y solo cambian con una tara terminada y válida. (3) El objeto `prueba` mantiene `calibracion`: añadir "la asigna el backend: `SIMULADO` si el origen es `simulado`, `sin_calibracion` si es `real` (la 003 la sustituirá por la calibración vigente)". (4) Actualizar `firmware` de los ejemplos a `simulador-0.2`. (5) "Cambios": añadir "1.1 (2026-12-12, ajustada antes de su integración por la enmienda de la 003, D-009): `POST /dispositivo/tarar` devuelve `vacio_crudo` y `lecturas`; `GET /estado` elimina `dispositivo.calibracion` y añade `dispositivo.ultimo_vacio`." No tocar `GET /health`.
- **Hecho cuando:** `git diff docs/contratos/rest-v1.md` no modifica la sección de `GET /health`; `grep -c "ultimo_vacio\|vacio_crudo" docs/contratos/rest-v1.md` ≥ 5; en `GET /estado` no queda `"calibracion"` dentro de `dispositivo` (solo en el objeto `prueba`).

## T34 — Tests de mensajes: crudos de 24 bits y vacío de `tarar`  `[x]` `[P]`
- **Cubre:** RF-02, RF-04, RF-06, RF-18, RNF-11, RNF-13
- **Depende de:** —
- **Archivos:** `backend/tests/test_mensajes_dispositivo.py` (modificar)
- **Qué hacer** (plan §7.3, §7.4, §7.8): adaptar los tests existentes al nuevo contrato y añadir los nuevos. Sobre lo existente: `parsear_presentacion` se prueba **sin** `calibracion` (válida); una presentación con `calibracion` extra también es válida (se ignora); desaparece el caso "`calibracion` vacía"; `validar_muestra` usa la clave `celdas_crudo` con enteros (p. ej. `{"C1": 330000, "C2": -289750, "C3": 265000, "C4": -209750}`) y el resultado `MuestraDisp.celdas_crudo` (dict[str, int]); los casos de rechazo antiguos (3 celdas, 5 celdas, claves distintas, `"abc"`, `nan`, `inf`) pasan a `celdas_crudo`.
  Tests nuevos (parametrizados con `@pytest.mark.parametrize`; el valor se pone en `C1` y el resto son enteros válidos):
  - válidos: `0`, `-1`, `8388607`, `-8388608`, `123456`.
  - inválidos (devuelven `str`): `8388608`, `-8388609`, `1.5`, `1.0`, `True`, `False`, `"5"`, `None`, `float("nan")`, `float("inf")`, `[1]`.
  - una muestra con la clave antigua `celdas_kg` (y sin `celdas_crudo`) → `str` que contiene `celdas_crudo`.
  - `es_crudo_24`: `True` para `0`, `8388607`, `-8388608`; `False` para `True`, `1.0`, `8388608`, `"1"`.
  - `parsear_respuesta` de `tarar`: con `vacio_crudo` válido (`{"C1":120000.4,"C2":-84999.6,"C3":40000.2,"C4":-15000.1}`, `lecturas` 30) → `Respuesta` con ambos campos rellenos (`lecturas == 30`); sin ellos → `Respuesta` con `vacio_crudo is None` y `lecturas is None` (no es `str`); con 3 celdas, con un valor `True`, con un valor `8388608.0`, con `lecturas` 0, `True` o `1.0` → el campo inválido queda en `None`; una respuesta `aceptado` con campos extra no los lee (quedan `None`).
  - `comando("tarar", "c3", lecturas=30) == {"tipo":"tarar","id":"c3","lecturas":30}`; `comando("tarar","c3")` no incluye `lecturas`; `comando("iniciar","c1","uuid")` no cambia.
- **Hecho cuando:** `cd backend && .venv/Scripts/python.exe -m pytest tests/test_mensajes_dispositivo.py --collect-only -q` colecta ≥ 45 tests (fallan hasta T35) y `ruff check tests` sin errores.

## T35 — Implementar crudos de 24 bits en `mensajes_dispositivo`  `[x]`
- **Cubre:** RF-02, RF-04, RF-06, RF-18, RNF-13
- **Depende de:** T34
- **Archivos:** `backend/app/domain/mensajes_dispositivo.py` (modificar)
- **Qué hacer** (plan §7.3, §7.4), cambios mínimos sobre el archivo actual:
  - Añadir `CRUDO_MIN = -8_388_608`, `CRUDO_MAX = 8_388_607` y `def es_crudo_24(valor) -> bool: return type(valor) is int and CRUDO_MIN <= valor <= CRUDO_MAX` (docstring: `type(...) is int` excluye `bool` y `float`, como `1.0`).
  - `Presentacion`: eliminar el campo `calibracion`; en `parsear_presentacion` quitar `"calibracion"` del bucle de campos obligatorios y de la construcción (un `calibracion` extra se ignora).
  - `MuestraDisp`: `celdas_kg: dict[str, float]` → `celdas_crudo: dict[str, int]`. `validar_muestra`: lista de campos obligatorios con `celdas_crudo`; validarlo como dict con claves exactas `C1..C4` y cada valor con `es_crudo_24`, motivo `"campo_invalido:celdas_crudo"`; devolver `celdas_crudo={c: celdas[c] for c in CELDAS}`. Quitar `import math` si queda sin uso. Actualizar el docstring del módulo ("solo enteros de 24 bits; no se validan rangos físicos").
  - `Respuesta`: añadir `vacio_crudo: dict[str, float] | None = None` y `lecturas: int | None = None` (`motivo` también pasa a `= None`). `parsear_respuesta`: igual que ahora para `id`/`resultado`/`motivo`; además `vacio_crudo` solo se lee si `resultado == "terminado"`: dict con claves exactas `C1..C4`, cada valor `int`/`float` (no `bool`), finito y dentro de `[CRUDO_MIN, CRUDO_MAX]` → `{c: float(v)}`; si no, `None`. `lecturas` solo si `resultado == "terminado"`, `type(v) is int` y `>= 1`; si no, `None`. **Nunca** devolver `str` por estos dos campos.
  - `comando(tipo, id, prueba_id=None, lecturas=None)`: añade `"lecturas"` solo si `lecturas is not None`.
- **Hecho cuando:** `cd backend && .venv/Scripts/python.exe -m pytest tests/test_mensajes_dispositivo.py -q` pasa y `ruff check app/domain/mensajes_dispositivo.py tests/test_mensajes_dispositivo.py` sin errores (otros tests pueden seguir fallando hasta T39).

## T36 — Dobles de prueba, calibración asignada y estado (tests)  `[x]`
- **Cubre:** RF-02, RF-14, RF-26, RNF-11
- **Depende de:** T35
- **Archivos:** `backend/tests/falsos.py` (modificar), `backend/tests/test_prueba.py` (añadir al final), `backend/tests/test_servicio_dispositivo.py` (modificar)
- **Qué hacer** (plan §7.3, §7.5, §7.8):
  - `falsos.py`: `presentacion()` sin `calibracion` (`firmware="simulador-0.2"`, docstring "firmware simulado"); `muestra_json` usa `"celdas_crudo": {"C1": 1000, "C2": -1000, "C3": 2000, "C4": -2000}` y su docstring dice "enteros crudos"; `ConexionFalsa`: nuevos atributos `tara_resultado: str = "terminado"` y `tara_con_vacio: bool = True`; en `enviar_json`, para `tarar` el `resultado` es `self.tara_resultado` y, si es `"terminado"` y `tara_con_vacio`, la respuesta añade `"vacio_crudo": {"C1": 120000.4, "C2": -84999.6, "C3": 40000.2, "C4": -15000.1}` y `"lecturas": msg.get("lecturas", 1)`; si `auto` es `None` sigue sin responder. Actualizar el docstring de la clase. `RepoMemoria` no cambia (sigue guardando `calibracion`).
  - `test_prueba.py`: añadir tests de `from app.domain.prueba import calibracion_para`: `calibracion_para("simulado") == "SIMULADO"`, `calibracion_para("real") == "sin_calibracion"` y `calibracion_para("otro") == "sin_calibracion"`.
  - `test_servicio_dispositivo.py`: en el test que comprueba `estado()["dispositivo"]` conectado, sustituir `dispositivo["calibracion"] == "SIMULADO"` por `"calibracion" not in dispositivo`, `dispositivo["ultimo_vacio"] is None` y `dispositivo["ultima_tara"] is None`; en el de sin dispositivo, las claves esperadas de `dispositivo` pasan a `conectado, firmware, origen, contrato, conectado_desde, ultima_tara, ultimo_vacio` (sin `calibracion`) con `ultimo_vacio is None`.
- **Hecho cuando:** `cd backend && .venv/Scripts/python.exe -m pytest tests/test_prueba.py tests/test_servicio_dispositivo.py --collect-only -q` colecta sin errores de importación y `ruff check tests` sin errores (los tests nuevos fallan hasta T39).

## T37 — Tests del servicio: tarar con vacío y calibración del registro  `[x]`
- **Cubre:** RF-05, RF-06, RF-14, RF-15, RF-26, RNF-11
- **Depende de:** T36
- **Archivos:** `backend/tests/test_servicio_pruebas.py` (modificar)
- **Qué hacer** (plan §7.5, §7.6; mismo estilo `asyncio.run` + `falsos.py`):
  1. `iniciar` con `presentacion("simulado")`: el registro del `RepoMemoria` tiene `calibracion == "SIMULADO"` y `estado()["prueba_activa"]["calibracion"] == "SIMULADO"`. Otro test con `presentacion("real")`: `calibracion == "sin_calibracion"`.
  2. `tarar` ok: el comando `tarar` recibido por la `ConexionFalsa` tiene `lecturas == 30` (importar `from app.acquisition import servicio as modulo_servicio` y comprobar también `modulo_servicio.LECTURAS_TARA == 30`); el resultado contiene `resultado == "terminado"`, `ultima_tara`, `vacio_crudo == {"C1": 120000.4, "C2": -84999.6, "C3": 40000.2, "C4": -15000.1}` y `lecturas == 30`; `estado()["dispositivo"]["ultimo_vacio"] == {"vacio_crudo": {...mismo...}, "lecturas": 30}` y `"calibracion" not in estado()["dispositivo"]`.
  3. `tarar` con `conn.tara_con_vacio = False`: `ErrorDominio` `dispositivo_rechazo` (502); `ultimo_vacio is None` y `ultima_tara is None`.
  4. `tarar` con `conn.tara_resultado = "rechazado"`: `dispositivo_rechazo` (502).
  5. Tras una tara válida, una segunda con `tara_con_vacio=False` falla con 502 y **conserva** el `ultimo_vacio` y la `ultima_tara` anteriores.
  Mantener los tests de tarar existentes (prueba activa → 409 y sin comando, sin dispositivo → 409, sin respuesta → 504).
- **Hecho cuando:** `pytest tests/test_servicio_pruebas.py --collect-only -q` colecta ≥ 21 tests sin errores de importación (los nuevos fallan hasta T39) y `ruff check tests` sin errores.

## T38 — Tests de API REST y WebSocket del dispositivo  `[x]` `[P]`
- **Cubre:** RF-02, RF-14, RF-15, RF-16, RNF-11
- **Depende de:** T36
- **Archivos:** `backend/tests/test_api_pruebas.py` (modificar), `backend/tests/test_ws_dispositivo.py` (modificar)
- **Qué hacer** (plan §7.2):
  - `test_api_pruebas.py`: en el test de `GET /estado` sin dispositivo, las claves de `dispositivo` pasan a `conectado, firmware, origen, contrato, conectado_desde, ultima_tara, ultimo_vacio` (sin `calibracion`) con `ultimo_vacio is None`; en el test con dispositivo, `dispositivo["calibracion"] == "SIMULADO"` pasa a `"calibracion" not in dispositivo`; `POST /dispositivo/tarar` 200: `datos["vacio_crudo"]` tiene las claves `C1..C4`, `datos["lecturas"] >= 1` y, tras la tara, `GET /estado` devuelve `dispositivo.ultimo_vacio == {"vacio_crudo": datos["vacio_crudo"], "lecturas": datos["lecturas"]}`; test nuevo: con `conn.tara_con_vacio = False`, `POST /dispositivo/tarar` → 502 con `error.codigo == "dispositivo_rechazo"`. El objeto `prueba` de `POST /pruebas` sigue con `calibracion == "SIMULADO"`.
  - `test_ws_dispositivo.py`: la presentación de prueba (dict) ya **no** incluye `calibracion`; `dispositivo["calibracion"] == "SIMULADO"` pasa a `"calibracion" not in dispositivo`; test nuevo: una presentación **con** un campo extra `"calibracion": "X"` se acepta y el estado la muestra conectada sin `calibracion` (los campos desconocidos se ignoran).
- **Hecho cuando:** `pytest tests/test_api_pruebas.py tests/test_ws_dispositivo.py --collect-only -q` colecta sin errores y `ruff check tests` sin errores (algunos tests fallan hasta T39).

## T39 — Implementar calibración asignada y tarar con vacío en el servicio  `[x]`
- **Cubre:** RF-05, RF-06, RF-14, RF-15, RF-26, RF-27, RF-35
- **Depende de:** T35, T36, T37, T38
- **Archivos:** `backend/app/domain/prueba.py` (modificar), `backend/app/acquisition/servicio.py` (modificar)
- **Qué hacer** (plan §7.3, §7.5, §7.6; cambios mínimos, sin reformatear):
  - `prueba.py`: añadir tras los imports `CALIBRACION_SIMULADA = "SIMULADO"`, `CALIBRACION_AUSENTE = "sin_calibracion"` y `def calibracion_para(origen: str) -> str` (devuelve `CALIBRACION_SIMULADA` si `origen == "simulado"`, si no `CALIBRACION_AUSENTE`; docstring: "la 003 la sustituirá por la calibración vigente"). `SeguimientoPrueba` no cambia.
  - `servicio.py`: importar `calibracion_para`; añadir `LECTURAS_TARA = 30` con comentario ("lecturas del vacío que pide el backend; a 10 SPS ≈ 3 s, dentro de los 5 s de RNF-04"); atributo `self._ultimo_vacio: dict | None = None` en `__init__`;
    `_enviar_comando(self, tipo, timeout, prueba_id=None, lecturas=None)` pasa `lecturas` a `comando(tipo, id_cmd, prueba_id, lecturas)`;
    en `iniciar`: `calibracion = calibracion_para(info.origen)` y usarla en `self._repo.crear(...)` y en `SeguimientoPrueba(calibracion=calibracion, ...)` (en vez de `info.calibracion`);
    en `estado()`: eliminar la clave `"calibracion"` de `dispositivo` y añadir `"ultimo_vacio": self._ultimo_vacio` tras `"ultima_tara"`;
    en `tarar`: llamar `_enviar_comando("tarar", TIMEOUT_TARA_S, lecturas=LECTURAS_TARA)`; `respuesta is None` → 504 (igual); si `respuesta.resultado != "terminado"` **o** `respuesta.vacio_crudo is None` **o** `respuesta.lecturas is None` → `ErrorDominio("dispositivo_rechazo", "El dispositivo rechazó la tara o no devolvió un vacío válido", 502)`; si es válida: `self._ultima_tara = self._ahora()`, `self._ultimo_vacio = {"vacio_crudo": dict(respuesta.vacio_crudo), "lecturas": respuesta.lecturas}` y devolver `{"resultado": "terminado", "ultima_tara": iso, "vacio_crudo": dict(respuesta.vacio_crudo), "lecturas": respuesta.lecturas}`. Actualizar el docstring de `tarar`.
  - Comprobar que no se necesitan más cambios: `grep -rn "info.calibracion\|p.calibracion\|celdas_kg" backend/app` no debe dar resultados; `app/ws/dispositivo.py`, `app/api/pruebas.py` y `app/infra/pruebas_repo.py` no se modifican.
- **Hecho cuando:** `cd backend && .venv/Scripts/python.exe -m pytest -q` pasa **completo** y `ruff check app tests` sin errores; el `grep` anterior sin resultados.

## T40 — Simulador: crudos de 24 bits, tara con vacío, presentación sin calibración  `[x]` `[P]`
- **Cubre:** RF-02, RF-04, RF-06, RF-18, RF-29, RF-30, RF-31, RNF-13
- **Depende de:** T32
- **Archivos:** `scripts/simulador_esp32.py` (modificar)
- **Qué hacer** (plan §7.7; mantener la API pública de `Simulador` y los modos):
  1. Docstring del módulo: la señal sigue siendo SIMULADA; explicar que se genera en kg SIMULADOS (`10 + 0.5·sin(2π·0.3·t + fase_i)`) y se transforma en cuentas SIMULADAS `round(CERO_SIM[Ci] + SENS_SIM[Ci]·kg)`; que los ceros y sensibilidades (con signos distintos) son **inventados y no representan la plataforma ni una calibración**; que viaja `celdas_crudo` y no hay calibración.
  2. Constantes: eliminar `CALIBRACION`; `FIRMWARE = "simulador-0.2"`; `CERO_SIM = {"C1": 120000, "C2": -85000, "C3": 40000, "C4": -15000}`; `SENS_SIM = {"C1": 21000, "C2": -19500, "C3": 22500, "C4": -20500}`; `VACIO_SIM = {"C1": 120000.4, "C2": -84999.6, "C3": 40000.2, "C4": -15000.1}`; `LECTURAS_TARA_DEFECTO = 30`; `FALLOS_MUESTRA = ("sin_celdas", "celda_abc", "celda_nan", "tres_celdas", "celda_decimal", "celda_fuera_rango")`.
  3. `_presentacion()`: sin la clave `calibracion`.
  4. `_muestra()`: clave `celdas_crudo` con `self._celdas_crudo(t_ms / 1000.0)`; renombrar `_celdas_kg` → `_celdas_crudo` (`@staticmethod`, devuelve `dict[str, int]`): calcula los kg SIMULADOS con la misma fórmula que hoy y devuelve `int(round(CERO_SIM[c] + SENS_SIM[c] * kg))` por celda.
  5. `_muestra_invalida()`: trabajar sobre `celdas_crudo`; `sin_celdas` borra `celdas_crudo`; `celda_abc` pone `"abc"` en `C1`; `celda_nan` pone `float("nan")`; `tres_celdas` borra `C4`; **nuevos:** `celda_decimal` pone `1.5` en `C1`; `celda_fuera_rango` pone `8388608` en `C1`.
  6. `_procesar_comando`, rama `tarar`: tras `RETARDO_TARA_S` responde `terminado` con `vacio_crudo = dict(VACIO_SIM)` y `lecturas` = `comando["lecturas"]` si es `int` (no `bool`) ≥ 1, si no `LECTURAS_TARA_DEFECTO`. Para ello `_responder(ws, comando, resultado, motivo=None, extra=None)` acepta un dict `extra` que se mezcla en la respuesta. Los demás comandos y modos no cambian.
- **Hecho cuando:** `python -m py_compile scripts/simulador_esp32.py` y `ruff check --config backend/pyproject.toml scripts/simulador_esp32.py` sin errores; `python -c "import sys; sys.path.insert(0,'scripts'); import simulador_esp32 as s; c=s.Simulador._celdas_crudo(0.0); assert c=={'C1':330000,'C2':-289750,'C3':265000,'C4':-209750}, c; assert all(type(v) is int and -8388608<=v<=8388607 for v in c.values())"` no falla; `grep -n "\"calibracion\"" scripts/simulador_esp32.py` sin resultados; `grep -n "celdas_kg" scripts/simulador_esp32.py` solo en el docstring.

## T41 — Verificación flujo A: F07, F09, F16, F35 enmendadas  `[x]`
- **Cubre:** RF-02, RF-05, RF-06, RF-14, RF-15, RF-26, RF-29, RF-35
- **Depende de:** T39, T40
- **Archivos:** `scripts/verificacion/grupo_flujo_a.py` (modificar)
- **Qué hacer** (plan §7.9; cambios mínimos sobre las funciones existentes):
  - Docstring de cabecera: "calibración `SIMULADO`" → "calibración `SIMULADO` asignada por el backend".
  - **F07** (`_f07`, línea ≈196): la condición `disp.get("calibracion") == "SIMULADO"` pasa a `"calibracion" not in disp and "ultimo_vacio" in disp`; el detalle imprime `calibracion en el estado: no/sí` y `firmware`. Descripción de la fila: "Presentación: /estado muestra firmware (simulador*), origen simulado, sin calibración en el dispositivo y con ultimo_vacio".
  - **F09** (`_f09`): sin cambios de lógica (PG sigue exigiendo `calibracion == "SIMULADO"`, ahora asignada por el backend); ajustar la descripción a "… registro en PG con calibracion SIMULADO asignada por el backend …".
  - **F16** (`_f16`, ≈392–404): tras `POST /dispositivo/tarar` exigir `codigo == 200`, `cuerpo["resultado"] == "terminado"`, `cuerpo["vacio_crudo"]` con exactamente las claves `C1..C4` y valores `int`/`float` finitos, `cuerpo["lecturas"]` entero ≥ 1; en `/estado`, `dispositivo.ultimo_vacio == {"vacio_crudo": cuerpo["vacio_crudo"], "lecturas": cuerpo["lecturas"]}` y `ultima_tara` no nulo; el comando `tarar` en `sim.comandos` tiene `lecturas` entero ≥ 1. Detalle: "vacío C1..C4: sí/no; lecturas: n". Descripción: "Tarar sin prueba: 200 terminado con vacío crudo y lecturas, ultimo_vacio en /estado, comando con lecturas".
  - **F35** (`_f35`): además de lo actual, comprobar que cada comando `tarar` de `sim.comandos` incluye `lecturas` (entero ≥ 1).
  No cambiar ninguna otra fila ni el orden de registro.
- **Hecho cuando:** `python -m py_compile scripts/verificacion/grupo_flujo_a.py` y `ruff check --config backend/pyproject.toml scripts` sin errores; `grep -n "calibracion" scripts/verificacion/grupo_flujo_a.py` solo muestra la columna de PG de F09, la comprobación negativa de F07 y textos de descripción; `grep -c "comprobar(" scripts/verificacion/grupo_flujo_a.py` sigue ≥ 17.

## T42 — Verificación flujo B: F34 enmendada y filas nuevas F38 y F39  `[x]`
- **Cubre:** RF-06, RF-15, RF-18, RF-35, RNF-07
- **Depende de:** T39, T40
- **Archivos:** `scripts/verificacion/grupo_flujo_b.py` (modificar)
- **Qué hacer** (plan §7.9). Mismo estilo que `_f34` (cliente directo `websockets.asyncio.client.connect(ws_url())`, `json`, `http_a`, `estado_a`, `conectado_a`; importar de `.nucleo` lo que falte):
  - **F34:** quitar `"calibracion": "SIMULADO"` del dict `presentacion` (≈ línea 239). Nada más.
  - Helpers: `_presentar(ws)` envía `{"tipo":"presentacion","contrato":"1.0","firmware":"simulador-verif","origen":"simulado"}` y espera (≤ 3 s) a que `/estado` muestre el dispositivo conectado; `_responder(ws, cmd, resultado, **extra)` envía `{"tipo":"respuesta","id":cmd["id"],"resultado":resultado, **extra}`.
  - **F38** — "Muestras con decimal, fuera de rango o bool inválidas; negativas y extremos válidos" (RF-18, RF-35): con un cliente directo: presentar; lanzar `tarea = asyncio.create_task(http_a("POST","/pruebas",{"condicion":1,"duracion_s":30}))`; recibir con `asyncio.wait_for(ws.recv(), 3)` el comando `iniciar` y responder `aceptado`; esperar la tarea (201 y `prueba.id`); enviar, con `origen:"simulado"`, el `prueba_id` recibido y `t_ms` 0: `seq 0` válida `{"C1":-8388608,"C2":8388607,"C3":0,"C4":-1}`; cinco inválidas (cualquier `seq`) con `C1` = `1.5`, `8388608`, `-8388609`, `True` (bool de Python), `1.0` (float) y el resto de celdas enteras; y `seq 1` válida `{"C1":-1000,"C2":2000,"C3":-3000,"C4":4000}`. Esperar 0.5 s y comprobar en `/estado.prueba_activa.contadores`: `validas == 2`, `invalidas == 5`, `perdidas == 0`, `recibidas == 7`. Después `POST /pruebas/{id}/detener` en una tarea mientras se recibe `detener` y se responde `aceptado`; comprobar 200 `detenida` y conexión aún abierta (`ws.state.name == "OPEN"`). `finally`: si la prueba sigue activa, intentar detenerla (el registro lo borra el orquestador por ser simulado). Detalle: contadores obtenidos vs esperados.
  - **F39** — "tarar: `terminado` sin vacío válido se rechaza; con vacío válido se acepta" (RF-06, RF-15, RF-35): cliente directo; presentar; guardar `ultimo_antes = (await estado_a())["dispositivo"]["ultimo_vacio"]`; tres rondas, cada una con `tarea = asyncio.create_task(http_a("POST","/dispositivo/tarar"))`, `cmd = json.loads(await asyncio.wait_for(ws.recv(), 3))` (comprobar `cmd["tipo"]=="tarar"` y `lecturas` entero ≥ 1) y una respuesta distinta: (1) `terminado` sin campos extra → HTTP 502 y `error.codigo == "dispositivo_rechazo"`; (2) `terminado` con `vacio_crudo` de **3** celdas y `lecturas` 30 → 502; (3) `terminado` con `vacio_crudo = {"C1":100.5,"C2":-200.5,"C3":300.5,"C4":-400.5}` y `lecturas` 7 → 200 con ese vacío y `lecturas == 7`. Tras (1) y (2) comprobar que `ultimo_vacio` sigue siendo `ultimo_antes`; tras (3) que `/estado.dispositivo.ultimo_vacio == {"vacio_crudo": {...}, "lecturas": 7}`. Sin prueba activa en todo el escenario.
  - Registrar las dos filas **al final** de `ejecutar(tabla)` con `comprobar(tabla, "F38", "...", "RF-18, RF-35", ...)` y `comprobar(tabla, "F39", "...", "RF-06, RF-15, RF-35", ...)`, con el mismo mecanismo que las demás filas del archivo. Actualizar el docstring del módulo con "F38, F39".
- **Hecho cuando:** `python -m py_compile scripts/verificacion/grupo_flujo_b.py` y `ruff check --config backend/pyproject.toml scripts` sin errores; `grep -c "comprobar(" scripts/verificacion/grupo_flujo_b.py` ≥ 10; `grep -n "calibracion" scripts/verificacion/grupo_flujo_b.py` sin resultados.

## T43 — README: crudos, simulador y filas nuevas  `[x]`
- **Cubre:** RF-30, RF-38
- **Depende de:** T40, T41, T42
- **Archivos:** `README.md` (modificar solo las secciones del simulador y de la verificación)
- **Qué hacer:** en "Simulador del ESP32" (línea ≈97) sustituir la descripción de la señal y "calibración `SIMULADO`": la señal se genera en kg SIMULADOS (10 kg ± 0,5 kg con fases distintas) y se transforma en **cuentas crudas SIMULADAS** con un cero y una sensibilidad por celda inventados (con signos distintos), que no son los de la plataforma; sus mensajes llevan `origen: "simulado"` y **no** llevan calibración (el backend asigna `SIMULADO` al registro); `tarar` devuelve un vacío SIMULADO. Si el README tiene la tabla de modos, añadir en `invalidas` los 2 tipos nuevos (decimal, fuera de rango). En "Verificación automática": ahora I01..I12 y F01..F39; describir F38 (muestras con decimal/fuera de rango/bool inválidas; negativas y extremos válidos) y F39 (tarar sin vacío válido → 502). Añadir una frase: "El contrato ESP32↔backend v1.0 usa lecturas crudas de 24 bits (D-009); la conversión a kg es de la spec 003". No tocar el resto.
- **Hecho cuando:** `grep -c "F39\|crudas\|crudos" README.md` ≥ 3 y el README ya no dice que los mensajes del simulador llevan calibración `SIMULADO`.

## T44 — Verificación E2E de la enmienda (agente principal + persona)  `[x]`
- **Cubre:** RF-01..RF-38 afectados (ver matriz), RNF-01..RNF-13
- **Depende de:** T32–T43
- **Archivos:** ninguno (el resultado se anota en `docs/contexto/estado.md`)
- **Qué hacer / criterios** (la ejecuta el agente principal; usa el comando ya autorizado en T31):
  1. `cd backend && .venv/Scripts/python.exe -m pytest -q` y `ruff check app tests`; `ruff check --config backend/pyproject.toml scripts`; `python -m py_compile` de `scripts/simulador_esp32.py`, `scripts/verificar_entorno.py` y `scripts/verificacion/*.py`.
  2. `git diff --stat backend/migrations` vacío (no hay migración nueva) y `git status` sin cambios en `firmware/`, `frontend/`, `.env*`.
  3. `docker compose up -d --build` (la imagen cambia por el código del backend) y `docker compose ps` con `migraciones` terminada (exit 0) y `backend` arriba.
  4. `python scripts/verificar_entorno.py`: PASA si el código de salida es 0 y todas las filas (I01..I12, F01..F39 y T; 51 filas = las 49 anteriores + F38 y F39) son PASA. En un fallo: corregir la causa en la tarea correspondiente y repetir.
  5. Decisión pendiente de la persona antes de cerrar: valor de `LECTURAS_TARA` (plan §7.11; propuesto 30). Si cambia, ajustar la constante en `servicio.py`, el valor esperado en `test_servicio_pruebas.py` (T37) y los ejemplos de los contratos, y repetir 1 y 4.
  6. Manuales (persona): ninguno nuevo; siguen los de T31. Anotar en `docs/contexto/estado.md` el resultado (n.º de filas) y la fecha.
- **Hecho cuando:** `verificar_entorno.py` devuelve 0 con las 51 filas en PASA, `pytest` completo pasa y la persona confirma; se anota en `docs/contexto/estado.md`.

## Matriz de requisitos afectados por la enmienda → tareas
| Requisito | Qué cambia | Tareas |
|---|---|---|
| RF-01 | contrato con crudos y vacío, ejemplos SIMULADOS | T32 |
| RF-02 | presentación sin `calibracion` | T32, T34, T35, T36, T38, T39, T40, T41 (F07), T42 (F34) |
| RF-04 | muestra con `celdas_crudo` enteros de 24 bits | T32, T34, T35, T40 |
| RF-05 | comando `tarar` con `lecturas` | T32, T34, T35, T37, T39, T41 (F35) |
| RF-06 | respuesta `terminado` con `vacio_crudo` y `lecturas`; sin ellos = rechazo | T32, T34, T35, T37, T39, T40, T41 (F16), T42 (F39) |
| RF-14 | estado: `ultimo_vacio`, sin `calibracion` | T33, T36, T38, T39, T41 (F07, F16) |
| RF-15 | tarar devuelve y registra el vacío | T33, T37, T38, T39, T41 (F16), T42 (F39) |
| RF-16 | contrato REST v1.1 ajustado | T33 |
| RF-18 | enteros y rango de 24 bits (`bool`, `1.0` rechazados) | T32, T34, T35, T40, T42 (F38; F20 con los dos tipos nuevos) |
| RF-26 | `calibracion` asignada por el backend | T36, T37, T39, T41 (F09) |
| RF-28 | sin migración nueva (comprobado) | T39, T44 (`git diff` de `migrations`) |
| RF-29 | simulador cumple el contrato enmendado | T40, T41 |
| RF-30 | señal en cuentas SIMULADAS con cero y sensibilidad por celda | T40, T43 |
| RF-31 | modo `invalidas` con decimal y fuera de rango | T40 |
| RF-35 | filas F07, F09, F16, F35 enmendadas y nuevas F38, F39 | T41, T42, T44 |
| RF-33, RF-38 | verificación y documentación al día | T43, T44 |
| RNF-07 | F34 sin `calibracion`; sin secretos | T42 |
| RNF-11 | tests de dominio nuevos | T34, T36, T37, T38 |
| RNF-13 | crudos enteros de 24 bits | T32, T34, T35, T40 |
| Sin cambios (comprobados por T44) | RF-03, RF-07..RF-13, RF-17, RF-19..RF-25, RF-27, RF-32, RF-34, RF-36, RF-37, RNF-01..RNF-06, RNF-08..RNF-10, RNF-12 | T44 |
