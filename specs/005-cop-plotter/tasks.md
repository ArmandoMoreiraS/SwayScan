# Tareas 005 — COP en tiempo real y plotter en el frontend

- **Plan:** [plan.md](plan.md) (los apartados "§" se refieren al plan)
- Leyenda: `[ ]` pendiente · `[x]` hecha · `[P]` paralelizable
- Reglas generales (valen para todas): comentarios, docstrings y nombres en español; no tocar `firmware/`, `backend/migrations/`, `backend/requirements.txt`,
  `frontend/package.json`, `frontend/package-lock.json`, `.env`, `backend/.env`, `.env.example`, `docs/contratos/rest-v1.md`, `docs/contratos/esp32-backend-v1.md`
  ni `scripts/puente_usb.py` / `specs/004-*` (los lleva otro agente); **nunca leer ni imprimir `.env`/`backend/.env`**; no ejecutar `curl`, `docker compose config` (sin `-q`)
  ni `docker compose down -v`; no añadir dependencias (backend: stdlib + lo que ya está en `requirements.txt`; frontend: nada nuevo, **ninguna librería de gráficos**); cambios mínimos,
  no reformatear archivos existentes. **Todo valor numérico de ejemplo es inventado y se marca *SIMULADO***; no copiar cifras de `firmware/calibracion/resultados/`.
- Comandos de backend desde `backend/` con el venv: `.venv/Scripts/python.exe -m pytest -q` y `.venv/Scripts/python.exe -m ruff check app tests` (Git Bash en Windows). Ruff activa BLE001 y SIM117:
  `except Exception:  # noqa: BLE001 - motivo` donde se capture genérico y `with` anidados en una línea. Tests de API/WS con `with TestClient(app) as cliente:`; tests de dominio con
  `asyncio.run(...)` (no hay pytest-asyncio). Scripts: `ruff check --config backend/pyproject.toml scripts` y `python -m py_compile`.
- Comandos de frontend desde `frontend/` (Angular 21, vitest con globals `describe/it/expect/vi`): `npx ng test --watch=false` y `npm run build`. No ejecutan Docker ni red. Código en español; componentes standalone con `signals`;
  `strict` + `noPropertyAccessFromIndexSignature` (acceder a claves de índice con `obj['clave']`).
- Las tareas no ejecutan Docker ni HTTP. La verificación E2E es `scripts/verificar_entorno.py` (T27, la autoriza la persona).
- Orden: contrato (T01) → dominio y difusor con tests primero (T02–T06) → servicio y WebSocket (T07–T10) → simulador y E2E (T11–T13) → frontend: base, servicios, plotter, pantalla (T14–T25) → README y verificación (T26–T27).
  El bloque de frontend (T14–T25) no depende del de backend: pueden hacerse en paralelo.
- Convenciones de datos comunes: celdas `C1..C4`; `crudo` = enteros de 24 bits; ceros en `float`; mensajes del stream exactamente como plan §3.1 (claves en `snake_case`, no renombrar).

## T01 — Contrato `docs/contratos/ws-stream-v1.md`  `[x]` `[P]`
- **Cubre:** RF-08, RF-12, RF-17, RNF-06
- **Depende de:** —
- **Archivos:** `docs/contratos/ws-stream-v1.md` (nuevo)
- **Qué hacer:** documento "WebSocket backend → frontend — `ws-stream` versión 1.0 — 2026-12-13" con las secciones: 1 Transporte (`/ws/stream`, texto JSON con `tipo`, solo salida, mensajes del cliente ignorados, `wss://` tras el proxy), 2 Secuencia y orden por cliente
  (plan §3.1: `estado` primero, sin historial, `prueba_iniciada` → muestras → `prueba_terminada`, orden con desconexión), 3 Mensajes (una subsección por `tipo` con la tabla de campos **exactos** del plan §3.1: tipo, unidad, regla y nulos),
  4 Reglas de contenido de `muestra` (calibrada / carga_insuficiente / sin_calibracion, precisión 3 y 1 decimales, saturación, sin kg por celda), 5 Sistema de coordenadas (texto de la 003: cuadrado de 500 mm, origen al centro, montaje `C3 C2 / C4 C1`, +x hacia C1/C2 = ML +derecha, +y hacia C2/C3 = AP +anterior, apoyos C1 (+250,−250), C2 (+250,+250), C3 (−250,+250), C4 (−250,−250)),
  6 Descarte y clientes lentos (cola de 50 muestras por cliente, se descarta la más antigua, el control nunca se descarta), 7 Política de versiones (`"MAYOR.MENOR"`, menor = solo campos añadidos, el cliente ignora campos y `tipo` desconocidos, mayor ≠ 1 = incompatible), 8 Ejemplos (los 5 del plan §3.1, marcados **SIMULADO**), 9 Cambios ("1.0 (2026-12-13): primera versión").
  Aviso: herramienta de investigación y apoyo; el stream no lleva datos personales ni secretos.
- **Hecho cuando:** `grep -c "estado\|dispositivo\|prueba_iniciada\|muestra\|prueba_terminada" docs/contratos/ws-stream-v1.md` ≥ 20; contiene `SIMULADO`, `cop_estado`, `carga_insuficiente`, `sin_calibracion`, `"1.0"` y `50`; `git diff --stat docs/contratos/rest-v1.md docs/contratos/esp32-backend-v1.md` vacío.

## T02 — Tests de `domain/mensajes_stream.py`  `[x]` `[P]`
- **Cubre:** RF-01, RF-03, RF-04, RF-05, RF-07, RF-12, RF-17, RF-35
- **Depende de:** —
- **Archivos:** `backend/tests/test_mensajes_stream.py` (nuevo)
- **Qué hacer:** con `from app.domain.mensajes_stream import CONTRATO_STREAM, ConversionPrueba, mensaje_dispositivo, mensaje_estado, mensaje_prueba_iniciada, mensaje_prueba_terminada` (T03, plan §3.2), `from app.analysis.conversion import Modelo, convertir_muestra, CRUDO_MAX, CRUDO_MIN`
  y la mecánica SIMULADA de `tests/mecanica_simulada.py` (`CERO`, `SENS`, `crudo(masa, x, y, ...)`; si no expone un modelo, construir el ideal: `Modelo("polinomio_posicion_v1", SENS, (1,0,0,0,0,0), (0,250,0), (0,0,250))`; todo SIMULADO).
  Casos: (1) `CONTRATO_STREAM == "1.0"`; (2) `mensaje_dispositivo(True, "simulado", "fw")` y `(False, None, None)` tienen exactamente las claves `tipo, conectado, origen, firmware`; (3) `mensaje_prueba_iniciada` con un dict de prueba (el de `SeguimientoPrueba.a_dict`, construirlo a mano con las claves de la 002/003) tiene exactamente `tipo, prueba_id, condicion, duracion_s, inicio, origen, calibracion, conversion`;
  (4) `mensaje_prueba_terminada` tiene `tipo, prueba_id, estado, fin, contadores` y `contadores` es el mismo objeto del dict de entrada; (5) `mensaje_estado(disp, ini)` tiene `tipo, contrato, dispositivo, prueba` y `prueba` no contiene `tipo`; con `None` → `prueba is None`;
  (6) **`ConversionPrueba` calibrada** con 9.072 kg en (0,0), (200,200), (−200,−200), (200,−200): `peso_kg`, `cop_x_mm`, `cop_y_mm`, `saturada`, `celdas_saturadas` **idénticos** a los de `convertir_muestra(crudo, cero, modelo)`; `conversion == "calibrada"`, `cop_estado == "ok"`, `crudo is None`, `neto is None`; (7) peso < 2 kg (1.9) → `cop_estado == "carga_insuficiente"`, COP `None`, `peso_kg` numérico; vacío con ruido (`Q ≤ 0`) → igual;
  (8) **sin calibración** (`modelo=None`): `peso_kg`, `cop_x_mm`, `cop_y_mm` son `None`, `cop_estado == "sin_calibracion"`, `conversion == "sin_calibracion"`, `crudo` = las 4 celdas enteras; con `ultimo_vacio` → `neto[c] == round(crudo[c] − vacio[c], 1)`; sin él → `neto is None`; también `modelo` presente pero `cero=None` → sin_calibracion;
  (9) saturación: crudo `CRUDO_MAX` en C2 → `saturada True` y `celdas_saturadas == ["C2"]`; `CRUDO_MIN` en C3; `CRUDO_MAX − 1` no satura; ocurre también en sin_calibracion; (10) tiempo: 5 muestras con `t_ms = 5000 + 100·n` → `t_s == [0.0, 0.1, 0.2, 0.3, 0.4]` (3 decimales), la primera vale 0 aunque `t_ms` no lo sea; (11) precisión: `peso_kg` con ≤ 3 decimales y COP con ≤ 1 (`round(v, n) == v`); nunca hay COP numérico con `cop_estado != "ok"` (recorrer 20 combinaciones de masa/posición); (12) los dicts de entrada no cambian; (13) `muestra()` devuelve exactamente las claves de plan §3.1 para `muestra`; `json.dumps` del mensaje funciona (sin tuplas ni `numpy`);
  (14) rendimiento: 1000 llamadas a `muestra` en < 1 s y ninguna > 10 ms (`time.perf_counter`) (RNF-02).
- **Hecho cuando:** `pytest tests/test_mensajes_stream.py --collect-only -q` colecta ≥ 14 tests (fallan hasta T03).

## T03 — Implementar `domain/mensajes_stream.py`  `[x]`
- **Cubre:** RF-01, RF-03, RF-04, RF-05, RF-07, RF-12, RF-17, RNF-02
- **Depende de:** T02
- **Archivos:** `backend/app/domain/mensajes_stream.py` (nuevo)
- **Qué hacer:** implementar las firmas de plan §3.2 con los campos de plan §3.1. Puro: sin I/O, sin relojes, sin importar FastAPI ni `app.acquisition`; solo `app.analysis.conversion` (`Modelo`, `convertir_muestra`, `saturadas`) y `app.analysis.geometria.CELDAS`.
  `ConversionPrueba.muestra(seq, t_ms, celdas)`: la 1.ª llamada guarda `t0 = t_ms` (antes de convertir); `t_s = round((t_ms − t0)/1000, 3)`; si `tipo == "calibrada"` → `r = convertir_muestra(celdas, cero, modelo)`, `peso_kg = r.peso_kg`, `cop_* = r.cop_*`, `cop_estado = "ok"` si `r.cop_x_mm is not None` si no `"carga_insuficiente"`, `saturada`/`celdas_saturadas` (lista) de `r`, `crudo = None`, `neto = None`; si no → `peso_kg = cop_x_mm = cop_y_mm = None`, `cop_estado = "sin_calibracion"`, `saturadas(celdas)`, `crudo = {c: int(celdas[c])}`, `neto = {c: round(celdas[c] − ultimo_vacio[c], 1)}` o `None` sin vacío.
  `tipo` es `"calibrada"` solo si `modelo` y `cero` no son `None`. `mensaje_prueba_iniciada(prueba, conversion)`: toma de `prueba` `id → prueba_id`, `condicion`, `duracion_s`, `inicio`, `origen`, `calibracion` y añade `conversion`. `mensaje_prueba_terminada(prueba)`: `prueba_id = prueba["id"]`, `estado`, `fin`, `contadores`. `mensaje_estado`: `{"tipo":"estado","contrato":CONTRATO_STREAM,"dispositivo":…,"prueba": None o copia sin "tipo"}`.
  El módulo no modifica los diccionarios que recibe.
- **Hecho cuando:** `pytest tests/test_mensajes_stream.py -q` pasa y `ruff check app tests` sin errores.

## T04 — Tests del `Difusor` y la cola por cliente  `[x]` `[P]`
- **Cubre:** RF-13, RF-14, RNF-03, RF-35
- **Depende de:** —
- **Archivos:** `backend/tests/test_difusor.py` (nuevo)
- **Qué hacer:** con `from app.ws.difusor import Difusor, MAX_MUESTRAS_PENDIENTES` (T05, plan §3.2); tests con `asyncio.run`. Helper: `muestra(seq)` = `{"tipo":"muestra","seq":seq,…}` y `control(tipo)` = `{"tipo":tipo}`.
  Casos: (1) `MAX_MUESTRAS_PENDIENTES == 50`; (2) `registrar(inicial)` → el primer `await cliente.siguiente()` devuelve el texto JSON de `inicial` aunque se publiquen mensajes antes de consumirlo; (3) tres clientes reciben los mismos mensajes en el mismo orden (`publicar` 20 muestras y consumir); quitar uno (`quitar`) no afecta a los otros; (4) cliente que no consume con 200 `muestra` publicadas: `muestras_pendientes == 50`, al consumir recibe `seq` estrictamente crecientes y las **50 más nuevas** (150..199), `descartadas == 150`;
  (5) mezcla: 1 `prueba_iniciada`, 120 `muestra`, 1 `prueba_terminada` sin consumir → al consumir llegan `prueba_iniciada`, 50 muestras (en orden) y `prueba_terminada` (control intacto y en orden relativo); (6) mensajes de control (`estado`, `dispositivo`, `prueba_iniciada`, `prueba_terminada`) nunca se descartan con 1000 publicados; (7) un cliente que consume al ritmo de publicación no pierde ninguna; (8) `publicar` no es una corrutina, no lanza ni espera aunque haya clientes sin consumir y un cliente cerrado; (9) `resumen_descartes()` devuelve un texto con el total de descartes desde la última llamada y `None` si no hubo; el texto no contiene el contenido de los mensajes;
  (10) 1000 `publicar` con 3 clientes en < 1 s; (11) `siguiente()` espera hasta que haya mensaje (publicar tras `asyncio.sleep(0.01)` desde otra tarea).
- **Hecho cuando:** `pytest tests/test_difusor.py --collect-only -q` colecta ≥ 11 tests (fallan hasta T05).

## T05 — Implementar `ws/difusor.py`  `[x]`
- **Cubre:** RF-13, RF-14, RNF-03
- **Depende de:** T04
- **Archivos:** `backend/app/ws/difusor.py` (nuevo)
- **Qué hacer:** `MAX_MUESTRAS_PENDIENTES = 50`. `ClienteStream`: `_cola: collections.deque[tuple[str, str]]` (tipo, texto), `_evento = asyncio.Event()`, `_muestras: int`, `descartadas: int`. `encolar(tipo, texto)` síncrono: si `tipo == "muestra"` y `_muestras >= max` → borra de la `deque` la primera entrada de tipo `muestra` (índice, `del`), `_muestras −= 1`, `descartadas += 1`; luego `append` y `_evento.set()`; si es muestra `_muestras += 1`.
  `async siguiente()`: mientras la cola esté vacía `_evento.clear()` y `await _evento.wait()`; `popleft`; si era muestra `_muestras −= 1`; devuelve el texto. `Difusor`: `_clientes: set`, `registrar(inicial)` crea el cliente, **encola primero `inicial`** (tipo `inicial["tipo"]`) y después lo añade al conjunto; `quitar` (idempotente); `publicar(mensaje)`: `texto = json.dumps(mensaje, ensure_ascii=False)` **una vez**, `tipo = mensaje["tipo"]`, itera `list(self._clientes)` y `encolar`; todo en `try/except Exception  # noqa: BLE001` por cliente (un cliente roto se quita sin afectar a nadie); `resumen_descartes()`: suma de `descartadas` de todos los clientes (vivos) y de los quitados desde la última llamada → `"Muestras descartadas a clientes lentos del stream: N en el último intervalo"` o `None`. Sin importar FastAPI. Sin `await` en `publicar`.
- **Hecho cuando:** `pytest tests/test_difusor.py -q` pasa y `ruff check app tests` sin errores.

## T06 — `contexto()` entrega el modelo de la calibración vigente  `[x]` `[P]`
- **Cubre:** RF-02
- **Depende de:** —
- **Archivos:** `backend/app/infra/calibraciones_repo.py`, `backend/tests/falsos.py` (modificar), `backend/tests/test_servicio_contexto.py` (añadir un test)
- **Qué hacer:** (1) `RepoCalibracionesPostgres._contexto_origen`: el `SELECT` de la vigente pasa a `SELECT id, version, en_duda, creada_en, ficha FROM calibraciones WHERE origen=%s AND vigente`; el diccionario `vigente` añade `"modelo": (ficha.get("modelo") or {}).get("parametros") if isinstance(ficha, dict) else None`
  (ficha es `jsonb`; la clave `parametros` es `Modelo.a_dict()`). No cambiar nada más (mismos campos, mismo orden de consultas). (2) `falsos.RepoCalibracionesMemoria.contexto`: en el dict de `vigente` añadir `"modelo": ((vigente["ficha"] or {}).get("modelo") or {}).get("parametros")`.
  (3) Test en `test_servicio_contexto.py`: sembrar una vigente con ficha `{"modelo": {"tipo": "polinomio_posicion_v1", "parametros": {…Modelo.a_dict() SIMULADO…}}}` (usar `Modelo(...).a_dict()` de `app.analysis.conversion`) y comprobar que `repo_cal.contexto("simulado")["vigente"]["modelo"]` es ese dict; con ficha `{}` es `None`. Los tests existentes siguen pasando sin cambios.
- **Hecho cuando:** `pytest tests/test_servicio_contexto.py -q` y `pytest -q` completo pasan; `ruff check app tests` sin errores; `grep -n "modelo" backend/app/infra/calibraciones_repo.py` muestra el cambio en `_contexto_origen`.

## T07 — Tests de la conversión y publicación en el servicio  `[x]`
- **Cubre:** RF-01, RF-02, RF-03, RF-04, RF-05, RF-06, RF-07, RF-09 (`mensaje_estado`), RF-10, RF-11, RF-16, RF-17, RNF-02, RF-35
- **Depende de:** T03, T06
- **Archivos:** `backend/tests/falsos.py` (añadir `PublicadorFalso`), `backend/tests/test_servicio_publicacion.py` (nuevo)
- **Qué hacer:** en `falsos.py` añadir `class PublicadorFalso: mensajes: list[dict]; def publicar(self, mensaje): self.mensajes.append(mensaje)` y `def tipos(self) -> list[str]`. Tests en `test_servicio_publicacion.py` (patrón de `test_servicio_contexto.py`: `ServicioPruebas(repo, reloj=…, ahora=…, contexto=repo_cal, publicador=pub)`, `ConexionFalsa` con `generador`, `asyncio.run`; sembrar calibración vigente **con modelo ideal** SIMULADO en la ficha, validación `pasa` y cero como los helpers de `test_servicio_contexto.py`; la sensibilidad y el cero del modelo/cero deben coincidir con `tests/mecanica_simulada.py` para que el generador produzca pesos coherentes). Casos:
  (1) **orden:** prueba simulada con vigente y cero: `pub.tipos()` = `["dispositivo", "prueba_iniciada", "muestra"…, "prueba_terminada"]` y no hay nada después de `prueba_terminada` aunque `procesar_mensaje` reciba otra muestra de esa prueba; `prueba_iniciada.conversion == "calibrada"`, `calibracion == "cal-<versión>"`; (2) **coincidencia con la 003 (RF-01):** una muestra cruda conocida (masa 9.072 kg en (100, 100)) publica el mismo peso/COP que `convertir_muestra` con el modelo, cero y crudos;
  (3) **sin calibración (RF-03):** simulado sin vigente → `prueba_iniciada.conversion == "sin_calibracion"`, `calibracion == "SIMULADO"`; muestras con `peso_kg`/`cop_*` `None`, `crudo` con 4 enteros; tras un `tarar()` previo `neto` con 4 valores, sin él `None`; y contexto `None` (comportamiento 002) igual; vigente cuya ficha no trae modelo → `sin_calibracion` (R4);
  (4) carga < 2 kg → `carga_insuficiente` (RF-04); (5) saturación (RF-05); (6) tiempo relativo (RF-07) con `t_ms` crecientes de 100 en 100 desde un valor ≠ 0; (7) **muestra anterior al anuncio:** procesar una muestra de la prueba **entre** la confirmación del dispositivo y el retorno de `iniciar()` (ConexionFalsa que, al responder `iniciar`, procesa también una muestra) → en `pub.tipos()` `prueba_iniciada` aparece **antes** que esa muestra y ninguna se pierde;
  (8) **prueba fallida** (`auto=None`, o `"rechazado"`): `iniciar` lanza 504/502 y `pub.tipos()` no contiene `prueba_iniciada`, `muestra` ni `prueba_terminada`; (9) **estados finales:** `completada` (duración corta con `asyncio.sleep`), `detenida` (`detener`), `interrumpida` (`dispositivo_desconectado` con prueba activa) → `prueba_terminada.estado` correcto y `contadores` igual a `prueba.a_dict(...)["contadores"]` (válidas, perdidas, descartadas, frecuencia); orden del caso `interrumpida`: `prueba_terminada` → `dispositivo(conectado False)` (RF-11); `dispositivo(conectado True, origen, firmware)` al registrar;
  (10) **fallo aislado (RF-06):** `monkeypatch.setattr("app.domain.mensajes_stream.convertir_muestra", lambda *a, **k: 1/0)` y 20 muestras válidas: `prueba_activa.contadores.validas == 20`, la prueba sigue activa, `conexion.cerrada is None`, `pub.tipos()` no contiene `muestra`, y `resumen_publicacion()` devuelve **un** texto agregado ("20") y luego `None`; los crudos recibidos no cambian;
  (11) **PostgreSQL (RF-02):** tras iniciar, `repo_cal.falla = True` y siguen publicándose muestras convertidas; retirar la calibración (`repo_cal.calibraciones[id]["vigente"] = False`) a mitad no cambia el peso/COP de las muestras siguientes; con `repo_cal.falla = True` **antes** de iniciar → `ErrorDominio` 503 `postgres_no_disponible` y `pub.mensajes` sin `prueba_iniciada`;
  (12) **capturas (RF-16):** `capturar(0.05)` con generador no publica ninguna `muestra`; muestras inválidas, duplicadas, fuera de orden y sin prueba (`prueba_id` desconocido) tampoco; (13) **origen (RF-17):** todos los mensajes con datos llevan `origen == "simulado"`; (14) `mensaje_estado()` sin dispositivo → `dispositivo.conectado False`, `prueba None`; con prueba activa anunciada → `prueba` con los campos de `prueba_iniciada` sin `tipo`; antes del anuncio → `None`;
  (15) sin `publicador` (None) el servicio funciona igual (smoke con la prueba de (1)); (16) rendimiento: 600 `procesar_mensaje` con publicador falso en < 1 s.
- **Hecho cuando:** `pytest tests/test_servicio_publicacion.py --collect-only -q` colecta ≥ 16 tests (fallan hasta T08); `pytest -q` sigue pasando salvo ese archivo.

## T08 — Implementar la conversión y publicación en `ServicioPruebas`  `[x]`
- **Cubre:** RF-01, RF-02, RF-03, RF-04, RF-05, RF-06, RF-07, RF-09, RF-10, RF-11, RF-16, RF-17, RNF-02
- **Depende de:** T07
- **Archivos:** `backend/app/acquisition/servicio.py` (modificar)
- **Qué hacer:** cambios mínimos, sin reformatear. (1) `Protocol Publicador` con `publicar(self, mensaje: dict) -> None`; `ServicioPruebas.__init__` gana `publicador: Publicador | None = None` y los atributos `_publicador`, `_conversion: ConversionPrueba | None = None`, `_anuncio: dict | None = None` (mensaje `prueba_iniciada`), `_anunciada = False`, `_retenidas: list[dict] = []`, `_errores_conversion = 0`, `_ult_errores = 0`.
  (2) `_asociar_calibracion` devuelve además `"modelo"` (`Modelo.desde_dict(vigente["modelo"])` si `vigente` y `vigente.get("modelo")`, si no `None`; si hay vigente sin modelo, `logger.warning("La calibración vigente no trae modelo: la prueba se convierte sin calibración")`) y `"cero_valores"` (`dict(cero["valores"])` o `None`). Las ramas que devuelven `{}` no cambian.
  (3) `iniciar`: tras `_asociar_calibracion` (antes de `self._activa = prueba`), si hay publicador: `self._conversion = ConversionPrueba(prueba_id, info.origen, asociacion.get("modelo"), asociacion.get("cero_valores"), (self._ultimo_vacio or {}).get("vacio_crudo"))`, `_anunciada = False`, `_retenidas = []`. Si la confirmación del dispositivo falla (rama de error), limpiar `_conversion`/`_retenidas` y **no publicar nada**. Tras `respuesta.resultado == "aceptado"` y **antes** de `create_task(_temporizador)`:
  `self._anuncio = mensaje_prueba_iniciada(prueba.a_dict(EstadoPrueba.ACTIVA, None), self._conversion.tipo)`; `_anunciada = True`; `self._publicar(self._anuncio)`; para cada mensaje de `_retenidas` `self._publicar(m)`; vaciar la lista. Si el repo falla en `crear` (503) tampoco se publica nada (la conversión se limpia en el `finally`/`except` adecuado).
  (4) `_procesar_muestra`: sustituir `self._activa.registrar_valida(...)` por `if self._activa.registrar_valida(...) == "valida": self._publicar_muestra(muestra)`. `_publicar_muestra`: si `self._publicador is None or self._conversion is None` → return; `try: msg = self._conversion.muestra(muestra.seq, muestra.t_ms, muestra.celdas_crudo)` `except Exception:  # noqa: BLE001 - un fallo de conversión no descuenta la muestra` → `self._errores_conversion += 1; return`; si `_anunciada` → `_publicar(msg)` si no `_retenidas.append(msg)`. `_publicar(msg)`: `try: self._publicador.publicar(msg) except Exception:  # noqa: BLE001` → `_errores_conversion += 1`. **No hay `await`** ni escritura a disco; no se modifica `_procesar_muestra_captura`.
  (5) `_finalizar`: justo después de `self._activa = None` y de fijar `fin`: si `self._anunciada` y hay publicador → `self._publicar(mensaje_prueba_terminada(prueba.a_dict(estado, fin)))`; en cualquier caso resetear `_conversion = None`, `_anuncio = None`, `_anunciada = False`, `_retenidas = []`. (6) `registrar_dispositivo`: tras aceptar, `self._publicar(mensaje_dispositivo(True, p.origen, p.firmware))` (si hay publicador). `dispositivo_desconectado`: después del bloque `if self._activa is not None: … _finalizar(...)`, publicar `mensaje_dispositivo(False, None, None)` (**después** de `prueba_terminada`).
  (7) `mensaje_estado()`: `mensaje_estado({"conectado": …, "origen": …, "firmware": …}, self._anuncio if self._anunciada else None)`. `resumen_publicacion()`: como `resumen_descartes`, texto `"Errores de conversión/publicación del stream: N en el último intervalo"` o `None`. (8) Importar `Modelo`, `ConversionPrueba` y los constructores. Los parámetros existentes y todos los tests de la 002/003 deben seguir pasando.
- **Hecho cuando:** `pytest tests/test_servicio_publicacion.py -q` y `pytest -q` completo pasan; `ruff check app tests` sin errores; `git diff backend/app/acquisition/servicio.py` no contiene `await` nuevo dentro de `_procesar_muestra`/`_publicar_muestra`.

## T09 — Tests del WebSocket `/ws/stream`  `[x]`
- **Cubre:** RF-09, RF-13, RF-14, RF-15, RF-35
- **Depende de:** T05
- **Archivos:** `backend/tests/test_ws_stream.py` (nuevo)
- **Qué hacer:** `with TestClient(app) as cliente:` y el servicio en memoria de `conftest.py` (T10 lo amplía con el difusor: `app.state.difusor` y `ServicioPruebas(..., publicador=difusor)`). Para simular el dispositivo, abrir `cliente.websocket_connect("/ws/dispositivo")`, enviar la presentación (helper como `test_ws_dispositivo.py`) y responder a los comandos que llegan, o bien llamar a `app.state.servicio.procesar_mensaje(...)` directamente tras registrar una `ConexionFalsa` (más simple y determinista).
  Casos: (1) el primer mensaje de un cliente es `estado` con `contrato == "1.0"`, `dispositivo.conectado False` y `prueba None` sin dispositivo; (2) con dispositivo conectado (`origen simulado`) → `dispositivo.conectado True`; (3) **conexión a mitad de prueba:** con prueba activa anunciada, un cliente nuevo recibe primero `estado` con `prueba` (con `prueba_id` y `conversion`) y después solo muestras de **esa** prueba posteriores a su conexión (ninguna anterior);
  (4) tres clientes durante una prueba corta: mismas `seq` y mismo orden; cerrar el segundo a mitad no cambia lo del primero y el tercero (RF-13); (5) texto arbitrario, JSON y bytes enviados por el cliente se ignoran: la conexión sigue abierta y recibe el siguiente mensaje (RF-15); (6) cliente que no lee mientras se publican 200 muestras: otro cliente que sí lee recibe las 200; el lento, al leer, recibe `prueba_terminada` y sus `seq` son crecientes (RF-14); (7) tras `prueba_terminada` el cliente sigue conectado y recibe `dispositivo` al desconectarse el dispositivo; (8) desconexión de un cliente deja `len(app.state.difusor._clientes)` sin él (sin fugas).
- **Hecho cuando:** `pytest tests/test_ws_stream.py --collect-only -q` colecta ≥ 8 tests (fallan hasta T10).

## T10 — Implementar `/ws/stream`, `main.py` y `conftest.py`  `[x]`
- **Cubre:** RF-09, RF-13, RF-14, RF-15, RNF-03
- **Depende de:** T08, T09
- **Archivos:** `backend/app/ws/stream.py` (reemplazar el contenido), `backend/app/main.py`, `backend/tests/conftest.py` (modificar)
- **Qué hacer:** (1) `stream.py`: eliminar `ConnectionManager`/`manager` y el `TODO(spec)`. Manejador `@router.websocket("/ws/stream") async def stream(ws)`: `await ws.accept()`; `servicio = ws.app.state.servicio`; `difusor = ws.app.state.difusor`; `cliente = difusor.registrar(servicio.mensaje_estado())` (síncrono, **sin `await` entre construir el `estado` y registrar**);
  tarea de envío `async def enviar(): while True: await ws.send_text(await cliente.siguiente())` (si falla `send_text`, termina); bucle de recepción: `while True: msg = await ws.receive()`; si `msg["type"] == "websocket.disconnect"` → salir; cualquier otra trama se ignora (RF-15; sin log por mensaje). `finally`: cancelar la tarea de envío (`await asyncio.gather(..., return_exceptions=True)`) y `difusor.quitar(cliente)`. Si la tarea de envío termina antes (cliente roto), cerrar y salir.
  (2) `main.py`: en el `lifespan`, dentro del `if not hasattr(app.state, "servicio")`: `app.state.difusor = Difusor()` y `ServicioPruebas(RepoPostgres(settings), contexto=repo_calibracion, publicador=app.state.difusor)`; en `_avisar_descartes(servicio, difusor)` registrar con `logger.warning` también `servicio.resumen_publicacion()` y `difusor.resumen_descartes()` (cada uno solo si no es `None`; mantener el `INTERVALO_DESCARTES_S`); ajustar la creación de la tarea (`asyncio.create_task(_avisar_descartes(servicio, app.state.difusor))`). No cambiar nada más (CORS, routers, manejador de errores).
  (3) `conftest.py`: la fixture crea `difusor = Difusor()`, `servicio = ServicioPruebas(RepoMemoria(), publicador=difusor)`, y fija `app.state.difusor = difusor` (conserva `app.state.calibraciones`). Los tests existentes no deben cambiar.
- **Hecho cuando:** `pytest tests/test_ws_stream.py -q` y `pytest -q` completo pasan; `ruff check app tests` sin errores; `grep -rn "ConnectionManager" backend/app` sin resultados.

## T11 — Simulador: instante de envío por `seq` (opcional)  `[x]` `[P]`
- **Cubre:** RF-37 (latencia, RNF-01)
- **Depende de:** —
- **Archivos:** `scripts/simulador_esp32.py` (modificar)
- **Qué hacer:** `Simulador.__init__` gana el parámetro **opcional** `registrar_envios: bool = False` (al final de la firma, sin alterar los existentes) y el atributo `self.marcas_envio: dict[int, float] = {}`. En `_enviar_tick`, en la rama normal (justo antes de `await ws.send(json.dumps(mensaje))` de la muestra válida), si `self.registrar_envios`: `self.marcas_envio[seq] = time.monotonic()`.
  Nada más: el comportamiento por defecto (sin el parámetro) no cambia ni sus modos. Documentar el atributo en el docstring (`marcas_envio`: instante `time.monotonic()` del envío por `seq` de la prueba en curso; se vacía en cada `iniciar`; solo para la verificación de latencia). Vaciar el dict cuando llega el comando `iniciar`.
- **Hecho cuando:** `python -m py_compile scripts/simulador_esp32.py` y `ruff check --config backend/pyproject.toml scripts` sin errores; `git diff scripts/simulador_esp32.py` solo añade el parámetro, el atributo y las 2–3 líneas indicadas.

## T12 — Verificación: grupo `stream` (S01..S09)  `[x]`
- **Cubre:** RF-01, RF-03..RF-05, RF-07, RF-09..RF-17, RNF-01, RNF-02, RNF-06, RF-37, RNF-08
- **Depende de:** T10, T11
- **Archivos:** `scripts/verificacion/grupo_stream.py` (nuevo)
- **Qué hacer:** mismo estilo que `grupo_calibracion.py`/`grupo_flujo_b.py` (importar de `.nucleo`: `Tabla`, `comprobar`, `con_simulador`, `base_url`, `http_a`, `estado_a`, `esperar_a`, `conectado_a`, `contiene_secreto`, `es_uuid`, `ErrorVerificacion`; `websockets.asyncio.client.connect`; `asyncio.run` por fila; todo SIMULADO). Docstring: "Grupo stream de la verificación (spec 005; S01..S09). Todos los datos son SIMULADOS".
  Utilidades: `url_stream()` = `base_url().replace("http://", "ws://") + "/ws/stream"`; `class ClienteStream` (corrutina `leer_hasta(predicado, timeout)`) que guarda todos los mensajes JSON recibidos en una lista y su instante `time.monotonic()` de recepción, y todo texto en la lista de módulo `TEXTOS` (para S09; vaciarla en `ejecutar_*`); helper `cero_y_persona(sim, kg=70.0)`: `sim.quitar_pesa()`, `POST /dispositivo/tarar` (espera 200) y `sim.colocar_persona(kg)`. Constantes SIMULADAS: `MASA_PERSONA_KG = 70.0`, `CENTRO_MM = (10.0, -5.0)`, tolerancia COP `15 + 8` mm, tolerancia de peso 2 %.
  Dos funciones públicas: `filas_sin_calibracion(tabla)` (S01, S02, S07) y `filas_con_calibracion(tabla)` (S03, S04, S05, S06, S08, S09), cada fila con `comprobar(tabla, "S0x", descripcion, "RF-..", lambda: asyncio.run(_s0x()))` y descripciones/requisitos de plan §4.1. Cada fila abre su propio simulador con `con_simulador` y detiene la prueba (`detener_prueba`) en `finally`.
  Detalle: **S01** cliente sin dispositivo → primer mensaje `estado`, `contrato "1.0"`, `dispositivo.conectado False`; conectar simulador → mensaje `dispositivo` conectado con `origen simulado`; el cliente envía `"basura"` y sigue recibiendo. **S02** simulador sin carga (`quitar_pesa`), `tarar`, `POST /pruebas` condición 1 de 3 s → `prueba_iniciada` (`conversion sin_calibracion`, `calibracion SIMULADO`), ≥ 15 `muestra` con `peso_kg`/`cop_*` nulos, `crudo` de 4 enteros y `neto` de 4 valores, `prueba_terminada completada`.
  **S07** `Simulador(modo="rechaza_iniciar")` → `POST /pruebas` da 502 y el cliente no recibe `prueba_iniciada`; `Simulador(modo="desconecta", desconecta_tras=10)` → tras iniciar una prueba de 30 s llega `prueba_terminada interrumpida` y después `dispositivo conectado False`.
  **S03** `cero_y_persona`, dos clientes, prueba condición 2 de 10 s: orden `prueba_iniciada` → muestras → `prueba_terminada completada`; `contadores` == `GET /estado`/respuesta de REST (consultar `GET /estado` no sirve tras terminar; comparar con el objeto `prueba` devuelto por `POST /pruebas` más el `prueba_terminada`: `validas` ≥ 90 y `perdidas == 0`; y con la fila de PostgreSQL vía `psql_a`: `contadores->>'validas'`); ambos clientes con la misma lista de `seq`; `conversion calibrada`; todo `peso_kg` dentro del 2 % de 70 kg y COP dentro de ±23 mm de (10, −5) (se omiten las 3 primeras muestras si hace falta por estabilización, documentándolo en el detalle); decimales ≤ 3/1; primera `t_s == 0.0`.
  **S04** `quitar_pesa` tras `tarar`, prueba de 30 s, esperar muestras, `POST /pruebas/{id}/detener` → muestras con `cop_estado carga_insuficiente`, COP nulo, peso numérico; `prueba_terminada detenida`. **S05** `colocar_pesa(3000, 0, 0)` (SIMULADA): alguna `muestra.saturada` verdadera con `celdas_saturadas` no vacío; detener; `quitar_pesa`.
  **S06** (≈ 45 s): referencia = prueba de 10 s sin clientes (`frecuencia_hz` de `prueba_terminada`/REST); después prueba de 30 s con 3 clientes, uno de ellos `connect(..., max_queue=1)` **sin llamar a `recv`**, simulador con `registrar_envios=True`; durante la prueba medir 5 veces `GET /estado` (< 1 s cada una); al terminar: `perdidas == 0`, `descartadas == 0`, `|f − f_ref| ≤ 0.1`, p95 de (instante de recepción del cliente normal − `sim.marcas_envio[seq]`) ≤ 0.2 s, y el cliente que no leía, al empezar a leer, obtiene `prueba_terminada` y `seq` estrictamente crecientes.
  **S08** con la vigente simulada de C12: `POST /validaciones-rapidas` (201), un cliente conectado, `POST /validaciones-rapidas/{id}/capturas` `{"paso":"A5:vacio_ant"}` con el simulador sin carga → el cliente no recibe ninguna `muestra`; abandonar con `POST /validaciones-rapidas/{id}/abandonar` en `finally`. **S09** ningún texto de `TEXTOS` cumple `contiene_secreto` ni contiene `password`/`nombre`/`paciente`.
- **Hecho cuando:** `python -m py_compile scripts/verificacion/grupo_stream.py` y `ruff check --config backend/pyproject.toml scripts` sin errores; `grep -c "comprobar(" scripts/verificacion/grupo_stream.py` ≥ 9.

## T13 — Orquestador: ganchos, F33 enmendada y duración  `[x]`
- **Cubre:** RF-37, RNF-08
- **Depende de:** T12
- **Archivos:** `scripts/verificacion/grupo_calibracion.py`, `scripts/verificacion/grupo_flujo_b.py`, `scripts/verificar_entorno.py` (modificar; **punto de integración con la 004**, ver plan R8)
- **Qué hacer:** (1) `grupo_calibracion.ejecutar(tabla, ganchos: dict | None = None)`: tras registrar la fila `C03` llamar `ganchos["C03"](tabla)` y tras `C12` `ganchos["C12"](tabla)` si existen (antes de `C14`/`C13`; `.get`, sin cambiar el orden de las filas C existentes). Docstring: los ganchos permiten que otros grupos corran con la calibración simulada en el estado que necesitan.
  (2) `grupo_flujo_b.py`: reemplazar `_sin_mensajes_stream` por `_primer_mensaje_stream()` y reescribir `_f33`: durante una prueba de 30 s con el simulador, un cliente nuevo de `/ws/stream` recibe como **primer mensaje** `estado` y después al menos una `muestra` (leer hasta 3 s); mantener la comprobación de **0 colecciones en MongoDB**. Nueva descripción de la fila F33: "Sin series en MongoDB; /ws/stream envía estado y luego muestras durante una prueba" con requisito `RF-21 (002, enmendado por 005 RF-09/RF-12)`. No tocar las demás filas.
  (3) `verificar_entorno.py`: `from verificacion import grupo_calibracion, …, grupo_stream` (solo añadir el nombre a la línea de import), y en `_ejecutar_grupos` la llamada pasa a `grupo_calibracion.ejecutar(tabla, ganchos={"C03": grupo_stream.filas_sin_calibracion, "C12": grupo_stream.filas_con_calibracion})`. Actualizar los docstrings (el grupo S01..S09 corre dentro de la calibración; `--solo calibracion` también lo ejecuta; `--solo infra|flujo` no) sin añadir opciones `--solo`. **No** tocar `_preparar`, `_limpiar`, `_comprobaciones_finales`, `DURACION_*` ni `main` (el límite de 20 min con calibración ya cubre el grupo).
- **Hecho cuando:** `python -m py_compile scripts/verificar_entorno.py scripts/verificacion/*.py` y `ruff check --config backend/pyproject.toml scripts` sin errores; `python scripts/verificar_entorno.py --help` sigue mostrando las mismas opciones; `git diff scripts/verificar_entorno.py` solo toca el import, `_ejecutar_grupos` y docstrings; `git diff scripts/verificacion/grupo_flujo_b.py` solo toca F33 y su helper.

## T14 — Frontend: `ConfigService`, limpieza del esqueleto y `environment`  `[x]` `[P]`
- **Cubre:** RF-32, RF-31
- **Depende de:** —
- **Archivos:** `frontend/src/app/core/services/config.service.ts` (nuevo), `frontend/src/app/core/services/health.service.ts` (modificar), `frontend/src/app/core/services/realtime.service.ts` (eliminar), `frontend/src/environments/environment.ts` (modificar)
- **Qué hacer:** `ConfigService` (`providedIn: 'root'`): mueve de `HealthService` el campo `apiUrl$` (`http.get<{apiUrl: string}>('/config.json')` → `apiUrl`, `catchError(() => of(environment.apiUrl))`, `shareReplay(1)`), expuesto como `readonly apiUrl$: Observable<string>`. `HealthService` lo inyecta y lo usa en lugar de su campo privado (misma lógica, mismos timeouts). `git rm`-equivalente: borrar `realtime.service.ts` (no tiene consumidores; confirmar con `grep -rn "RealtimeService\|realtime.service" frontend/src`).
  `environment.ts`: quitar `wsUrl` (queda `{ production: false, apiUrl: 'http://localhost:8000' }`); `grep -rn "wsUrl" frontend/src` sin resultados.
- **Hecho cuando:** desde `frontend/`: `npx ng test --watch=false` (los specs de `HealthService` y `App` siguen pasando sin cambios) y `npm run build` sin errores; `grep -rn "wsUrl\|RealtimeService" frontend/src` vacío.

## T15 — Tests de modelos, decodificador y traducción de errores  `[x]` `[P]`
- **Cubre:** RF-23, RF-34, RF-36
- **Depende de:** —
- **Archivos:** `frontend/src/app/core/models/stream.spec.ts`, `frontend/src/app/core/services/errores.spec.ts` (nuevos)
- **Qué hacer:** con `import { decodificarMensaje, contratoCompatible, CONTRATO_STREAM_MAYOR } from './stream'` (T16) y `import { traducirError } from '../services/errores'` (T16), `HttpErrorResponse` de `@angular/common/http`. `stream.spec.ts`: un JSON válido de cada uno de los 5 `tipo` del plan §3.1 (ejemplos SIMULADOS) se decodifica con `tipo` y campos intactos; texto no JSON (`'hola'`), JSON que no es objeto (`'[1]'`, `'3'`), objeto sin `tipo` y `tipo: 'otro'` → `null`; campos extra se conservan/ignoran sin error; `contratoCompatible('1.0')` y `'1.7'` verdaderos, `'2.0'` y `'x'` falsos; `CONTRATO_STREAM_MAYOR === 1`.
  `errores.spec.ts`: `traducirError(new HttpErrorResponse({status: 409, error: {error: {codigo: 'sin_calibracion_vigente', mensaje: 'No hay una calibración vigente'}}}))` → `mensaje` igual al del backend e `indicacion` que menciona "validación rápida" o "calibración"; `cero_desactualizado` → indicación con "tarar"/"Tare"; `504 dispositivo_sin_respuesta` → indicación con "conexión"; `status: 0` → mensaje "Backend no alcanzable"; `422` → "Datos no válidos"; un código `409` desconocido → mensaje del backend e indicación `null`; cuerpo ausente o no JSON, o un `Error` cualquiera → mensaje genérico; **ninguna salida contiene** `"{"`, `"Traceback"` ni la URL; un test que recorre los códigos de la lista del plan §3.3 (`cero_desactualizado`, `validacion_rapida_requerida`, `calibracion_en_duda`, `sin_calibracion_vigente`, `dispositivo_sin_respuesta`, `dispositivo_rechazo`, `prueba_activa`, `operacion_en_curso`, `procedimiento_en_curso`, `dispositivo_no_conectado`, `postgres_no_disponible`) y comprueba `indicacion !== null`.
- **Hecho cuando:** `npx ng test --watch=false` colecta ≥ 14 tests nuevos (fallan hasta T16; el build no se rompe porque los archivos de test no entran en `ng build`).

## T16 — Implementar modelos, decodificador y `errores.ts`  `[x]`
- **Cubre:** RF-23, RF-34
- **Depende de:** T15
- **Archivos:** `frontend/src/app/core/models/stream.ts`, `frontend/src/app/core/models/rest.ts`, `frontend/src/app/core/services/errores.ts` (nuevos)
- **Qué hacer:** `stream.ts`: tipos de plan §3.3 (`Origen`, `MsgEstado`, `MsgDispositivo`, `MsgPruebaIniciada`, `MsgMuestra`, `MsgPruebaTerminada`, `MensajeStream`) con **exactamente** los campos de plan §3.1 (anulables donde allí se dice `null`; `crudo`/`neto` como `Record<string, number> | null`), `CONTRATO_STREAM_MAYOR = 1`, `contratoCompatible(contrato)` (`parseInt(contrato.split('.')[0]) === 1`; formato inválido → `false`) y `decodificarMensaje(texto)`: `JSON.parse` en `try/catch`; devuelve el objeto solo si es objeto no-array con `tipo` en los 5 conocidos; si no, `null`. Sin validar campo a campo (YAGNI).
  `rest.ts`: `ErrorLegible`, `PruebaRest` (`id, condicion, duracion_s, estado, inicio, fin, origen, calibracion, contadores {recibidas, validas, descartadas, perdidas, frecuencia_hz, …}`), `EstadoRest` (`dispositivo {conectado, firmware, origen, ultima_tara, …}`, `prueba_activa: PruebaRest | null`, `calibracion {disponible, vigente {real, simulado}, en_curso}` donde cada vigente es `{id, version, en_duda, validacion_rapida: {resultado, valida_hasta, vigente} | null} | null`, `cero {real, simulado}` con `{antiguedad_s, id, fuente} | null` o `null`) y `ResultadoTara` (`resultado, ultima_tara, cero_id, lecturas`), tal como los da la REST v1.2 (plan §3.3; todo lo que la pantalla no usa, omitido).
  `errores.ts`: `traducirError(error: unknown): ErrorLegible` con los textos de plan §3.3 (tabla `INDICACIONES: Record<string, string>`); lee `error.error?.error?.{codigo,mensaje}` solo si `error instanceof HttpErrorResponse`; `status === 0` → `{mensaje: 'Backend no alcanzable', indicacion: 'Compruebe que el backend esté en marcha', codigo: null}`; `422` → `'Datos no válidos'`; si no hay mensaje del backend → mensaje genérico por familia (`'No se pudo completar la operación'`); nunca incluye JSON ni URLs.
- **Hecho cuando:** `npx ng test --watch=false` pasa (T15 en verde) y `npm run build` sin errores.

## T17 — Tests del `StreamService`  `[x]` `[P]`
- **Cubre:** RF-32, RF-33, RF-34, RF-36
- **Depende de:** T14, T16 (usa `ConfigService` y los modelos; el test puede escribirse antes de T18)
- **Archivos:** `frontend/src/app/core/services/stream.service.spec.ts` (nuevo)
- **Qué hacer:** `class WebSocketFalso` con `url`, `onopen/onmessage/onclose/onerror` asignables, `readyState`, métodos `abrir()` (llama `onopen`), `recibir(texto)` (`onmessage({data: texto})`), `cerrarDesdeServidor()` (`onclose`), y `close()`; una lista estática `instancias` para contarlas. Configurar `TestBed` con `provideHttpClient(), provideHttpClientTesting()` y `{provide: WEBSOCKET_FACTORY, useValue: (url) => new WebSocketFalso(url)}`; `vi.useFakeTimers()` y `await vi.advanceTimersByTimeAsync(...)`. Responder `/config.json` con `{apiUrl: 'http://localhost:8000'}` mediante `HttpTestingController`.
  Casos: (1) `urlStream('http://localhost:8000') === 'ws://localhost:8000/ws/stream'`, `https://x.org` → `wss://x.org/ws/stream`, con barra final sin doble barra; (2) `abrir()` crea **un** WebSocket con esa URL, `conexion()` pasa de `'conectando'` a `'conectado'` en `onopen`; `abrir()` repetido no crea otro; (3) mensajes: cada uno de los 5 tipos llega a `mensajes$` decodificado; texto no JSON y `tipo` desconocido **no** emiten ni lanzan; (4) `estado` con `contrato: '2.0'` → `incompatible()` verdadero; con `'1.0'` falso; (5) **reconexión:** tras `cerrarDesdeServidor()` → `conexion() === 'desconectado'`; a los 1999 ms no hay nuevo intento; a los 2000 ms hay uno nuevo (`instancias.length === 2`) y `conexion() === 'conectando'`; repite tras un segundo cierre (indefinido); (6) `cerrar()` cancela el reintento pendiente y cierra el socket (sin nuevas instancias tras 10 s); (7) si el factory lanza una excepción al crear el socket, `conexion() === 'desconectado'` y se reintenta a los 2 s.
- **Hecho cuando:** `npx ng test --watch=false` colecta ≥ 7 tests nuevos (fallan hasta T18).

## T18 — Implementar `StreamService`  `[x]`
- **Cubre:** RF-32, RF-33, RF-34
- **Depende de:** T17
- **Archivos:** `frontend/src/app/core/services/stream.service.ts` (nuevo)
- **Qué hacer:** firmas de plan §3.3. `WEBSOCKET_FACTORY = new InjectionToken('WEBSOCKET_FACTORY', {providedIn: 'root', factory: () => (url: string) => new WebSocket(url)})`. `urlStream(apiUrl)`: `apiUrl.replace(/\/+$/, '').replace(/^http/, 'ws') + '/ws/stream'` (`https` → `wss`). `StreamService`: inyecta `ConfigService` y la factory; señales `conexion` (`'desconectado'` inicial) e `incompatible` (`false`); `mensajes$` desde un `Subject` (solo emite lo que `decodificarMensaje` devuelve no nulo; si es `estado` y `!contratoCompatible(contrato)` → `incompatible.set(true)` y **no se emite**; si es compatible `incompatible.set(false)`).
  `abrir()`: marca `abierto = true`; si ya hay socket vivo o intento pendiente no hace nada; obtiene `apiUrl$` (`take(1)`), crea el socket dentro de `try/catch`; `onopen` → `'conectado'`; `onclose`/`onerror` → `'desconectado'`, `socket = undefined` y, si `abierto`, `setTimeout(reconectar, 2000)` (una sola vez por cierre). `cerrar()`: `abierto = false`, `clearTimeout`, cierra el socket, `'desconectado'`. `ngOnDestroy` llama `cerrar()` y completa el subject. **No calcula nada** sobre los datos.
- **Hecho cuando:** `npx ng test --watch=false` pasa (T17 en verde) y `npm run build` sin errores.

## T19 — Tests del `ControlService`  `[x]` `[P]`
- **Cubre:** RF-18, RF-20, RF-21, RF-22, RF-36
- **Depende de:** T14, T16
- **Archivos:** `frontend/src/app/core/services/control.service.spec.ts` (nuevo)
- **Qué hacer:** `TestBed` con `provideHttpClient(), provideHttpClientTesting()`; cada test responde `/config.json` con `{apiUrl: 'http://x:9'}` (`httpMock.expectOne('/config.json').flush(...)`). Casos: `estado()` hace `GET http://x:9/estado` y devuelve el cuerpo tal cual; `tarar()` → `POST http://x:9/dispositivo/tarar` sin cuerpo (o `{}`), devuelve el resultado; `iniciar(2, 10)` → `POST http://x:9/pruebas` con cuerpo `{condicion: 2, duracion_s: 10}`; `detener('abc')` → `POST http://x:9/pruebas/abc/detener`; una respuesta `409` con `{error:{codigo,mensaje}}` hace que el Observable **emita error** con el `HttpErrorResponse` original (la traducción la hace quien llama con `traducirError`); `config.json` fallido → usa `environment.apiUrl`; `httpMock.verify()` al final.
- **Hecho cuando:** `npx ng test --watch=false` colecta ≥ 6 tests nuevos (fallan hasta T20).

## T20 — Implementar `ControlService`  `[x]`
- **Cubre:** RF-18, RF-20, RF-21, RF-22
- **Depende de:** T19
- **Archivos:** `frontend/src/app/core/services/control.service.ts` (nuevo)
- **Qué hacer:** `@Injectable({providedIn: 'root'})` con `HttpClient` y `ConfigService`; cada método hace `apiUrl$.pipe(take(1), switchMap(url => this.http.<verbo><T>(url + ruta, cuerpo)))` (firmas plan §3.3). No captura errores. No define lógica de dominio (no decide si se puede medir).
- **Hecho cuando:** `npx ng test --watch=false` pasa (T19 en verde) y `npm run build` sin errores.

## T21 — Tests de la lógica pura del plotter  `[x]` `[P]`
- **Cubre:** RF-25, RF-26, RF-27, RF-29, RF-30, RF-36
- **Depende de:** T16
- **Archivos:** `frontend/src/app/features/medicion/plotter/series.spec.ts` (nuevo)
- **Qué hacer:** helper `m(seq, x, y, t = seq/10)` que construye un `MsgMuestra` SIMULADO con `cop_estado: 'ok'` si `x !== null` y `'carga_insuficiente'` si no. Casos:
  (1) **RF-30:** `BufferMuestras` con 7 000 `push` → `longitud === 6000`, `datos()[0].seq === 1000` y el último `6999`; `CAPACIDAD_PLOTTER === 6000`; `limpiar()` vacía; (2) **RF-25:** los puntos que devuelve `datos()` son **los mismos objetos/valores** que se empujaron (sin transformación: comparar `x`, `y`, `t_s`, `peso_kg`); (3) **`segmentar` (RF-29):** 5 numéricas + 5 con COP nulo + 4 numéricas → 2 tramos (longitudes 5 y 4); hueco de `seq` (0,1,2,5,6) → 2 tramos; secuencia continua sin nulos → 1 tramo; solo nulos → `[]`; un solo punto → tramo de 1;
  (4) `vistaCompleta()` = `{xmin:-250,xmax:250,ymin:-250,ymax:250}`; (5) **`vistaAjustada`:** trayectoria de ancho 4 mm y alto 10 mm → lado mínimo 20 mm (el resultado tiene `xmax−xmin === ymax−ymin ≥ 20`), centrada en el centro de la trayectoria; trayectoria de 100×40 mm → lado ≥ 100 (mismo en ambos ejes, con margen ≤ 20 %); sin puntos → vista de 20 mm centrada en (0,0); (6) `rangoVertical([1.0, 2.5])` → ancho ≥ 10 y contiene el rango; `rangoVertical([-30, 40])` contiene ambos con margen pequeño; vacío → `[-5, 5]`; (7) **`aPixeles`:** con `vistaCompleta`, canvas 500×500: (0,0) → (250,250); (250, 250) → (500, 0) (esquina superior derecha, y hacia arriba); canvas 600×300 con `vistaCompleta` → misma escala en ambos ejes (la escala es `min(600/500, 300/500)` y el centro queda en el centro del canvas); (8) un COP junto a C1 (x=+200, y=−200) con `vistaCompleta` y canvas 500×500 cae en el cuadrante inferior derecho (px > 250, py > 250).
- **Hecho cuando:** `npx ng test --watch=false` colecta ≥ 16 casos nuevos (fallan hasta T22).

## T22 — Implementar `series.ts`  `[x]`
- **Cubre:** RF-25, RF-26, RF-27, RF-29, RF-30
- **Depende de:** T21
- **Archivos:** `frontend/src/app/features/medicion/plotter/series.ts` (nuevo)
- **Qué hacer:** firmas de plan §3.4, sin dependencias de Angular ni del DOM. `BufferMuestras`: arreglo interno, `push` agrega y si supera `CAPACIDAD_PLOTTER` hace `shift()`; `datos()` devuelve el arreglo (solo lectura). `segmentar`: recorre y arma tramos con `cop_x_mm !== null && cop_y_mm !== null`; corta si el punto anterior no era numérico o si `m.seq !== anterior.seq + 1`. `vistaAjustada`: min/max de x e y; lado = `max(ancho, alto, 20)` por 1.1 (margen 10 %), centrado en el punto medio de cada eje (mismo lado en ambos). `rangoVertical(valores, minimo = 10)`: min/max con relleno hasta `minimo` centrado; vacío → `[-minimo/2, minimo/2]`. `aPixeles`: `escala = min(ancho/(xmax−xmin), alto/(ymax−ymin))`; centra la vista en el canvas; `y` crece hacia arriba (pixel `y` invertido). **No calcula COP, peso, filtrados ni métricas** (RNF-05).
- **Hecho cuando:** `npx ng test --watch=false` pasa (T21 en verde) y `npm run build` sin errores.

## T23 — Dibujo en canvas y componentes del plotter  `[x]`
- **Cubre:** RF-25, RF-26, RF-27, RF-31, RNF-04, RNF-05
- **Depende de:** T22
- **Archivos:** `frontend/src/app/features/medicion/plotter/dibujo.ts`, `trayectoria.component.ts`, `tiempo.component.ts`, `plotter.component.scss` (nuevos)
- **Qué hacer:** `dibujo.ts` (funciones puras de dibujo, **solo Canvas 2D**, sin librerías): `dibujarTrayectoria(ctx, ancho, alto, vista, tramos, actual, etiquetas)`: fondo, contorno del cuadrado de la plataforma (±250 mm, aunque la vista esté ajustada), rejilla tenue, ejes con rótulos "ML (mm) →" y "AP (mm) ↑", **rótulos de apoyos** `C3` arriba-izquierda, `C2` arriba-derecha, `C4` abajo-izquierda, `C1` abajo-derecha en (∓250, ±250) (en la vista ajustada se dibujan en el borde del canvas como orientación), flecha/texto "Frente" junto al lado C2–C3, un `polyline` por tramo, y el punto actual resaltado (círculo relleno) si existe.
  `dibujarSerieTiempo(ctx, ancho, alto, tramos, tMax, rangoY, titulo, unidad)`: ejes (tiempo 0 a `tMax` en s, valores en mm), un `polyline` por tramo. `TrayectoriaComponent` y `TiempoComponent` (standalone, `ChangeDetectionStrategy.OnPush`): reciben por `input()` el buffer/versión de datos (`datos: readonly MsgMuestra[]`, `version: number`), la vista (`'completa' | 'ajustada'`) o `duracionS` y el eje (`'x' | 'y'`); un `<canvas #lienzo>`; programan `requestAnimationFrame` **una sola vez por cambio** (marca `sucio`; si ya hay un fotograma pendiente no piden otro) y redibujan con `segmentar`/`vistaAjustada`/`rangoVertical`; ajustan `canvas.width/height` al tamaño CSS con `devicePixelRatio`. Si `canvas.getContext('2d')` devuelve `null` (jsdom) no hacen nada. `ngOnDestroy` cancela el fotograma.
  Los componentes **no calculan** COP/peso: solo usan `x`/`y` y `t_s` tal como llegan.
- **Hecho cuando:** `npm run build` sin errores; `npx ng test --watch=false` sigue pasando; `grep -rn "chart\|d3\|plotly" frontend/package.json` vacío.

## T24 — Tests del `MedicionStore` y de la página  `[x]` `[P]`
- **Cubre:** RF-18..RF-24, RF-28, RF-29, RF-33, RF-34, RF-36
- **Depende de:** T16, T18, T20 (APIs); T23 para los componentes de canvas
- **Archivos:** `frontend/src/app/features/medicion/medicion.page.spec.ts` (nuevo)
- **Qué hacer:** `TestBed` con `provideHttpClient(), provideHttpClientTesting()`, `WEBSOCKET_FACTORY` falso (misma `WebSocketFalso` de T17: copiarla localmente en este spec o moverla a un helper `testing/websocket-falso.ts` compartido con el spec de T17), `vi.useFakeTimers()`; responder `/config.json`, `GET /estado` y mensajes del socket falso. Casos:
  (1) **RF-24:** el texto contiene "Herramienta de investigación y apoyo; sus resultados no constituyen un diagnóstico médico" nada más crearse la página; (2) **RF-18:** con `GET /estado` de un simulador conectado (dispositivo `simulado`, vigente con `version` y `validacion_rapida.resultado 'pasa'` y `valida_hasta`, cero con `antiguedad_s`), la página muestra "simulado", la versión, "pasa" y la antigüedad del cero; si `en_duda` muestra "en duda"; `GET /estado` se repite a los 2 s; con error de red muestra "Backend no alcanzable"; un mensaje `dispositivo` o `prueba_*` dispara una consulta extra; (3) **RF-19:** con origen `simulado` aparece "DATOS SIMULADOS" y sigue visible tras terminar la prueba;
  (4) **RF-20/21/22 habilitación:** sin dispositivo → Tarar e Iniciar deshabilitados; conectado sin prueba → habilitados y Detener deshabilitado; con `prueba_activa` → Detener habilitado y Tarar/Iniciar deshabilitados; (5) **Tarar:** al pulsarlo hace `POST /dispositivo/tarar`, muestra "Tara en curso", y al responder muestra que terminó y vuelve a pedir `/estado`; (6) **Iniciar:** el selector tiene 4 condiciones con los textos de RF-21; con condición 2 y duración 10 hace `POST /pruebas` `{condicion: 2, duracion_s: 10}`; con duración vacía, `0` o `-3` **no** hace la petición y muestra "Duración no válida"; valor inicial 30; al aceptarse, el buffer se limpia;
  (7) **RF-23:** `POST /pruebas` respondiendo `409 sin_calibracion_vigente` muestra el `mensaje` del backend y la indicación; `504` muestra el mensaje de dispositivo sin respuesta; `status 0` "Backend no alcanzable"; no aparece JSON crudo (`{`); (8) **RF-22:** con `prueba_activa` (o `prueba_iniciada` por el socket) Detener llama `POST /pruebas/<id>/detener` con ese id; si la respuesta trae `advertencias` se muestran; tras `prueba_terminada` aparece el estado final ("detenida"), los contadores (válidas, perdidas, descartadas, frecuencia) y **los datos dibujados se conservan** (`buffer.longitud` sin cambios) hasta iniciar otra prueba;
  (9) **RF-28:** tras una `muestra` con `peso_kg 70.012` el indicador muestra "70.012 kg"; con `sin_calibracion` muestra "—"; (10) **RF-29:** una `muestra` `carga_insuficiente` muestra "carga insuficiente (< 2 kg)"; una `sin_calibracion` muestra "prueba sin calibración: no se muestra COP" y las 4 lecturas crudas `C1..C4`; una muestra `saturada` con `celdas_saturadas: ['C2']` muestra "celda C2 saturada"; (11) **RF-33/34:** el estado de conexión del stream se ve ("conectando", "conectado", "desconectado"); `estado` con contrato `2.0` muestra "versión de contrato del stream incompatible" y no agrega muestras al buffer; (12) **RF-30:** al enviar 7 000 `muestra` por el socket falso el buffer del store tiene 6 000.
- **Hecho cuando:** `npx ng test --watch=false` colecta ≥ 15 tests nuevos (fallan hasta T25).

## T25 — Implementar `MedicionStore`, `MedicionPage` y la ruta  `[x]`
- **Cubre:** RF-18, RF-19, RF-20, RF-21, RF-22, RF-23, RF-24, RF-28, RF-29, RF-33, RF-34, RNF-04, RNF-05
- **Depende de:** T23, T24
- **Archivos:** `frontend/src/app/features/medicion/medicion.store.ts`, `medicion.page.ts`, `medicion.page.html`, `medicion.page.scss` (nuevos), `frontend/src/app/app.routes.ts` (modificar)
- **Qué hacer:** `MedicionStore` (`@Injectable()` provisto por la página, no `root`): señales `estadoRest` (último `EstadoRest` o `null`), `errorRed`, `prueba` (la anunciada: `MsgPruebaIniciada | null`), `terminada` (`MsgPruebaTerminada | null`), `ultimaMuestra`, `buffer = new BufferMuestras()` + `version` (señal que se incrementa por muestra; **no** una señal con 6 000 elementos), `incompatible` (desde `StreamService`), `tara` (`'idle'|'enCurso'|'ok'`), `aviso`/`advertencias`, `error: ErrorLegible | null`.
  Suscribe `StreamService.mensajes$`: `estado` → fija `prueba` (limpia el buffer si la prueba cambió) y dispositivo; `prueba_iniciada` → `buffer.limpiar()`, `prueba`, `terminada = null`; `muestra` → si `prueba?.prueba_id === m.prueba_id` (o llega por un `estado` con prueba) `buffer.push(m)`, `ultimaMuestra`, `version++`; `prueba_terminada` → `terminada`, `prueba = null` (el buffer se **conserva**); `dispositivo`/`prueba_*` → `refrescar()`. Si `incompatible()` no procesa muestras. `refrescar()` llama `ControlService.estado()`; `timer(0, 2000)` lo repite mientras la página viva (`takeUntilDestroyed`). Acciones `tarar()`, `iniciar(condicion, duracion)` (valida `Number.isFinite(d) && d > 0` antes de llamar; si no, `error = {mensaje: 'Duración no válida', …}`), `detener()` (usa `estadoRest().prueba_activa?.id ?? prueba()?.prueba_id`): cada una marca la operación en curso, llama al servicio, en error asigna `error = traducirError(e)`, y al final `refrescar()`. Habilitación **solo** a partir del último estado conocido (`conectado && !prueba_activa && !operacionEnCurso`), sin decidir calibración (eso lo responde el backend con 409).
  `MedicionPage` (standalone, `providers: [MedicionStore]`, `OnPush`): abre el stream en el constructor/`ngOnInit` (`StreamService.abrir()`) y lo cierra en `ngOnDestroy`. Plantilla en **un solo vistazo a 1280×720** (RF-24): cabecera con el aviso de no diagnóstico (visible sin desplazar), badge "DATOS SIMULADOS" junto al plotter cuando `origen === 'simulado'`, estado del stream (conectando/conectado/desconectado), bloque de estado (dispositivo, calibración vigente con versión y "en duda", validación rápida con resultado y hora de caducidad, cero con antigüedad en s), panel de control (botón Tarar, selector de condición con los 4 textos de RF-21, campo de duración, botones Iniciar y Detener), zona de mensajes (error legible `mensaje` + `indicacion`, advertencias, "Tara en curso…"), indicador de peso (`ultimaMuestra.peso_kg` con 3 decimales o "—"), motivo del hueco (RF-29), lecturas crudas si `sin_calibracion`, aviso de saturación, resumen final de la prueba terminada (estado y contadores), nota "Las series todavía no se guardan" (R11), selector de vista (plataforma completa / ajustada a la trayectoria) y los tres canvas (`app-trayectoria`, `app-tiempo` para x y para y; `duracionS` de la prueba). Estilos en `medicion.page.scss` (rejilla de 2 columnas, sin librerías CSS). `app.routes.ts`: `{ path: '', loadComponent: () => import('./features/medicion/medicion.page').then(m => m.MedicionPage) }`. `app.html` y `App` no cambian (siguen mostrando la salud del backend y el pie).
  **El frontend no calcula** COP, peso, tiempos ni estados: solo muestra lo recibido.
- **Hecho cuando:** `npx ng test --watch=false` pasa (T24 y todos los specs previos en verde) y `npm run build` sin errores ni avisos de presupuesto nuevos; `git diff --stat frontend/package.json frontend/package-lock.json` vacío; `grep -rn "Math\.\(atan\|sqrt\|hypot\)\|reduce(.*peso" frontend/src/app/features` sin cálculos de dominio (RNF-05, revisión manual).

## T26 — README: pantalla de medición, stream y filas S01..S09  `[x]`
- **Cubre:** RF-37, RF-08, RNF-08
- **Depende de:** T13, T25
- **Archivos:** `README.md` (modificar solo las secciones indicadas)
- **Qué hacer:** añadir la sección "Medición en el navegador (spec 005)": cómo abrir `http://localhost:4200`, el flujo tarar → condición y duración → Iniciar → plotter (trayectoria X-Y con plataforma completa o ajustada, COP X/Y frente al tiempo, peso), qué significa cada mensaje de error (409 con su indicación), que la pantalla marca "DATOS SIMULADOS" con el simulador, que **las series todavía no se guardan** (spec de persistencia posterior) y el aviso de no diagnóstico; cómo probar sin hardware (`docker compose up -d --build`, `python scripts/simulador_esp32.py --modo normal`, y la calibración simulada con `python scripts/calibrar_plataforma.py calibrar --simulado`); enlace al contrato `docs/contratos/ws-stream-v1.md`.
  Ampliar "Verificación automática": filas `S01..S09` (se ejecutan dentro del grupo de calibración, `--solo calibracion` también las corre, ≈ 2.5 min extra, F33 enmendada) y la cifra de filas (77 en la ejecución completa). Actualizar la sección del simulador con `registrar_envios` solo si ya existe una sección de parámetros. No tocar el resto.
- **Hecho cuando:** `grep -c "ws-stream\|S09\|DATOS SIMULADOS" README.md` ≥ 3 y contiene `localhost:4200`.

## T27 — Verificación E2E de la spec 005 (agente principal + persona)  `[x]`
- **Cubre:** RF-01..RF-37, RNF-01..RNF-08 (ver matriz)
- **Depende de:** T01–T26
- **Archivos:** ninguno (el resultado se anota en `docs/contexto/estado.md`)
- **Qué hacer / criterios** (la ejecuta el agente principal con el comando ya autorizado en la 002/003; la persona hace los puntos 6 y 7):
  1. Backend: `cd backend && .venv/Scripts/python.exe -m pytest -q` y `ruff check app tests`; `ruff check --config backend/pyproject.toml scripts`; `python -m py_compile` de `scripts/*.py` y `scripts/verificacion/*.py`.
  2. Frontend: `cd frontend && npx ng test --watch=false` y `npm run build` sin errores.
  3. `git status`/`git diff --stat`: sin cambios en `firmware/`, `backend/migrations/`, `backend/requirements.txt`, `frontend/package.json`, `frontend/package-lock.json`, `.env*`, `docs/contratos/rest-v1.md`, `docs/contratos/esp32-backend-v1.md` (RF-31, RNF-07).
  4. `docker compose up -d --build` (vigilar el disco C) y `docker compose ps`: `backend` y `frontend` arriba (el frontend recompila al cambiar los fuentes).
  5. `python scripts/verificar_entorno.py`: PASA si el código de salida es 0 y **todas** las filas son PASA: las 68 anteriores (con F33 enmendada) más S01..S09 (77). Si falla una fila, corregir en la tarea correspondiente y repetir. `python scripts/verificar_entorno.py --solo calibracion` pasa por separado.
  6. **Persona:** abrir `http://localhost:4200` con el simulador y una calibración SIMULADA vigente; tarar, iniciar una prueba de 60 s y comprobar a ojo la trayectoria, COP X/Y, el peso, "DATOS SIMULADOS", el aviso de no diagnóstico visible en 1280×720, la fluidez con una prueba larga (RNF-04) y el cambio entre vistas; abrir una segunda pestaña y ver la misma prueba; matar y relanzar el backend y ver la reconexión.
  7. **Persona (cuando exista la 004 y una calibración real aceptada):** repetir con la plataforma real y revisar que el COP coincide con lo esperado al apoyar una pesa en cada esquina; recordar que las series aún no se guardan.
  8. Anotar en `docs/contexto/estado.md` el resultado (n.º de filas PASA, fecha), proponer D-012 para `decisiones.md` y la línea para la bitácora de `GOBERNANZA_IA.md`.
- **Hecho cuando:** `pytest` y `ng test` completos pasan, `npm run build` pasa, `verificar_entorno.py` devuelve 0 con todas las filas en PASA y la persona confirma los puntos 6 y 7 (el 7 puede quedar pendiente por hardware, anotándolo).

---

## Matriz de requisitos → tareas
| Requisito | Tareas |
|---|---|
| RF-01 Conversión por muestra | T02, T03, T07, T08, T12 (S03) |
| RF-02 Parámetros cargados una vez | T06, T07, T08 |
| RF-03 Prueba sin calibración | T02, T03, T07, T08, T12 (S02) |
| RF-04 COP no definido (< 2 kg) | T02, T03, T07, T08, T12 (S04) |
| RF-05 Saturación | T02, T03, T07, T08, T12 (S05) |
| RF-06 Sin efecto sobre la adquisición | T07, T08 |
| RF-07 Tiempo de la muestra | T02, T03, T07, T08, T12 (S03) |
| RF-08 Contrato versionado | T01 |
| RF-09 Estado al conectar | T07 (`mensaje_estado`), T08, T09, T10, T12 (S01), T13 (F33) |
| RF-10 Inicio y fin de prueba | T07, T08, T12 (S02, S03, S04, S07) |
| RF-11 Estado del dispositivo | T07, T08, T09, T12 (S01, S07) |
| RF-12 Muestra publicada | T01, T02, T03, T12 (S02, S03), T13 (F33) |
| RF-13 Varios clientes | T04, T05, T09, T10, T12 (S03, S06) |
| RF-14 Cliente lento | T04, T05, T09, T10, T12 (S06) |
| RF-15 Canal solo de salida | T09, T10, T12 (S01) |
| RF-16 Solo pruebas | T07, T08, T12 (S08) |
| RF-17 Origen visible | T02, T03, T07, T12 (S01, S03) |
| RF-18 Pantalla de medición y estado | T16, T19, T20, T24, T25 |
| RF-19 Datos SIMULADOS señalados | T24, T25 |
| RF-20 Tarar | T19, T20, T24, T25 |
| RF-21 Iniciar | T19, T20, T24, T25 |
| RF-22 Detener | T19, T20, T24, T25 |
| RF-23 Errores legibles | T15, T16, T24, T25 |
| RF-24 Aviso de no diagnóstico | T24, T25, T27 (persona, 1280×720) |
| RF-25 Solo presenta | T21, T22, T23 |
| RF-26 Trayectoria X-Y | T21, T22, T23, T27 (persona) |
| RF-27 COP frente al tiempo | T21, T22, T23, T27 (persona) |
| RF-28 Peso total | T24, T25 |
| RF-29 Huecos y estados no numéricos | T21, T22, T24, T25 |
| RF-30 Capacidad 6 000 | T21, T22, T24 |
| RF-31 Canvas propio, sin dependencias | T14, T23, T25, T27 |
| RF-32 Dirección del stream | T14, T17, T18 |
| RF-33 Estado y reconexión | T17, T18, T24, T25 |
| RF-34 Mensajes robustos | T15, T16, T17, T18, T24 |
| RF-35 `pytest` del backend | T02, T04, T07, T09 (+ T06) |
| RF-36 Tests del frontend | T15, T17, T19, T21, T24 |
| RF-37 Verificación E2E ampliada | T11, T12, T13, T26, T27 |
| RNF-01 Latencia de publicación | T11, T12 (S06) |
| RNF-02 No frena la recepción | T02 (< 10 ms), T07 (600 muestras), T08, T12 (S06) |
| RNF-03 Memoria acotada por cliente | T04, T05, T09 |
| RNF-04 Dibujo fluido | T23, T25, T27 (persona) |
| RNF-05 Sin cálculos en el frontend | T22, T23, T25 (revisión de código) |
| RNF-06 Seguridad y privacidad | T01, T12 (S09) |
| RNF-07 Software libre, sin dependencias | T14, T23, T27 (paso 3) |
| RNF-08 Duración de la verificación | T12, T13, T27 |
