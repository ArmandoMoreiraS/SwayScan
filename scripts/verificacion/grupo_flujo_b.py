"""Grupo de flujo B de la verificación automática (spec 002, plan §4.1 filas F18..F23, F33 y F34; T27; F38 y F39 de la enmienda D-009, plan §7.9; T42).

Recepción de muestras: descartes sin prueba, contadores de muestras inválidas, perdidas, duplicadas y
desordenadas, aislamiento del stream y tolerancia a tipos desconocidos.

**Todos los datos son SIMULADOS** (`scripts/simulador_esp32.py`, origen `simulado`).
"""

import asyncio
import contextlib
import json

from websockets.asyncio.client import connect

from verificacion.nucleo import (
    MONGO_BD,
    ErrorVerificacion,
    Tabla,
    base_url,
    comprobar,
    con_simulador,
    conectado_a,
    contiene_secreto,
    detener_prueba,
    docker,
    es_uuid,
    esperar_a,
    estado_a,
    http_a,
    mongo_eval,
    num_registros,
    psql_a,
    ws_url,
)

# Estados de una prueba que ya no recibe muestras.
ESTADOS_TERMINADOS = ("completada", "detenida", "interrumpida", "fallida")


@contextlib.asynccontextmanager
async def _simulador(modo: str = "normal", espera_presentacion: bool = True, **kw):
    """Simulador con conexión abierta durante el bloque. Se cancela al salir."""
    async with con_simulador(modo, espera_presentacion, **kw) as sim:
        yield sim


async def http_post_pruebas(duracion_s: float):
    """POST /pruebas con condición 1 y la duración indicada."""
    return await http_a("POST", "/pruebas", {"condicion": 1, "duracion_s": duracion_s})


async def _conectado_tras(segundos: float = 3) -> bool:
    return await esperar_a(conectado_a, segundos)


async def _num_registros_a() -> int:
    return await asyncio.to_thread(num_registros)


async def _descartadas_sin_prueba() -> int | None:
    valor = (await estado_a()).get("descartadas_sin_prueba")
    return valor if isinstance(valor, int) else None


async def _descartadas_son_al_menos(valor: int) -> bool:
    actual = await _descartadas_sin_prueba()
    return actual is not None and actual >= valor


def _entero(fila: dict, clave: str) -> int | None:
    try:
        return int(fila.get(clave))
    except (TypeError, ValueError):
        return None


async def _contadores_pg(pid: str) -> dict:
    """Contadores finales y estado de la prueba `pid` en PostgreSQL."""
    if not es_uuid(pid):
        raise ErrorVerificacion("prueba sin UUID válido")
    claves = ("recibidas", "validas", "invalidas", "fuera_de_orden", "duplicadas", "perdidas", "estado")
    fila = (await psql_a(f"SELECT {','.join(claves)} FROM pruebas WHERE id='{pid}'")).split("|")
    return dict(zip(claves, fila)) if len(fila) == len(claves) else {}


async def _correr_modo(modo: str, duracion_s: float = 4) -> tuple[dict, dict, bool, int]:
    """Inicia una prueba de `duracion_s` con el simulador en `modo` y espera a que termine.

    Devuelve (contadores PG, enviadas del simulador, conexión abierta al terminar, código de iniciar).
    """
    async with _simulador(modo) as sim:
        await _conectado_tras()
        estado_http, cuerpo, _ = await http_post_pruebas(duracion_s)
        pid = (cuerpo.get("prueba") or {}).get("id") if isinstance(cuerpo, dict) else None
        try:
            if not es_uuid(pid or ""):
                raise ErrorVerificacion(f"iniciar devolvió HTTP {estado_http}")
            await esperar_a(lambda: _terminada(pid), duracion_s + 6)
            contadores = await _contadores_pg(pid)
        finally:
            await detener_prueba(pid)
        abierta = not sim.terminado.is_set()
        enviadas = dict(sim.enviadas)
    return contadores, enviadas, abierta, estado_http


async def _terminada(pid: str) -> bool:
    contadores = await _contadores_pg(pid)
    return contadores.get("estado") in ESTADOS_TERMINADOS


async def _f18() -> tuple[bool, str]:
    async with _simulador("normal") as sim:
        await _conectado_tras()
        antes = await _descartadas_sin_prueba()
        await asyncio.sleep(5)
        despues = await _descartadas_sin_prueba()
        enviadas = sum(sim.enviadas.values())
    ok = antes is not None and antes == despues and enviadas == 0
    return ok, f"descartadas_sin_prueba {antes} -> {despues}; muestras enviadas por el simulador: {enviadas}"


async def _f19() -> tuple[bool, str]:
    antes = await _descartadas_sin_prueba()
    registros_antes = await _num_registros_a()
    if antes is None:
        return False, "no se pudo leer descartadas_sin_prueba"
    async with _simulador("sin_prueba", cantidad=20) as sim:
        await esperar_a(lambda: _descartadas_son_al_menos(antes + 20), 8)
        despues = await _descartadas_sin_prueba()
        enviadas = sim.enviadas["sin_prueba"]
    registros_despues = await _num_registros_a()
    rc, logs = await asyncio.to_thread(docker, "logs", "--no-color", "backend")
    lineas_descarte = sum(1 for linea in logs.splitlines() if "Descartadas" in linea)
    ok = (
        despues is not None
        and despues - antes == 20
        and enviadas == 20
        and registros_antes == registros_despues
        and rc == 0
        and lineas_descarte < 20
    )
    return ok, (
        f"descartadas_sin_prueba +{(despues - antes) if despues is not None else '?'} (esperado 20); "
        f"registros nuevos: {registros_despues - registros_antes}; "
        f"líneas de descarte en logs: {lineas_descarte}"
    )


async def _f20() -> tuple[bool, str]:
    contadores, enviadas, abierta, codigo = await _correr_modo("invalidas")
    invalidas = _entero(contadores, "invalidas")
    validas = _entero(contadores, "validas")
    ok = (
        codigo == 201
        and contadores.get("estado") == "completada"
        and invalidas == enviadas["invalidas"]
        and validas == enviadas["validas"]
        and abierta
    )
    return ok, (
        f"invalidas {invalidas} (simulador {enviadas['invalidas']}); "
        f"validas {validas} (simulador {enviadas['validas']}); conexión abierta: {'sí' if abierta else 'no'}"
    )


async def _f21() -> tuple[bool, str]:
    contadores, enviadas, _, codigo = await _correr_modo("salta_seq")
    perdidas = _entero(contadores, "perdidas")
    ok = codigo == 201 and perdidas == 3 and perdidas == enviadas["saltadas"]
    return ok, f"perdidas {perdidas} (esperado 3; simulador {enviadas['saltadas']})"


async def _f22() -> tuple[bool, str]:
    contadores, enviadas, _, codigo = await _correr_modo("duplica")
    duplicadas = _entero(contadores, "duplicadas")
    validas = _entero(contadores, "validas")
    ok = (
        codigo == 201
        and duplicadas == enviadas["duplicadas"]
        and duplicadas > 0
        and validas == enviadas["validas"]
    )
    return ok, (
        f"duplicadas {duplicadas} (simulador {enviadas['duplicadas']}); "
        f"validas {validas} (simulador {enviadas['validas']})"
    )


async def _f23() -> tuple[bool, str]:
    contadores, enviadas, _, codigo = await _correr_modo("desordena")
    fuera = _entero(contadores, "fuera_de_orden")
    ok = codigo == 201 and fuera == enviadas["fuera_de_orden"] and fuera > 0
    return ok, f"fuera_de_orden {fuera} (simulador {enviadas['fuera_de_orden']})"


async def _primer_mensaje_stream() -> tuple[bool, str]:
    """Un cliente nuevo de `/ws/stream` durante una prueba recibe `estado` primero y después una `muestra` (3 s).

    Enmienda de 005 (RF-09, RF-12): el canal de salida ya no está en silencio durante una prueba.
    """
    url = base_url().replace("http://", "ws://") + "/ws/stream"
    tipos: list[str] = []
    async with connect(url) as ws:
        try:
            primero = json.loads(await asyncio.wait_for(ws.recv(), 3))
        except (TimeoutError, ValueError):
            return False, "sin primer mensaje en 3 s"
        tipos.append(primero.get("tipo") if isinstance(primero, dict) else "no_objeto")
        limite = asyncio.get_running_loop().time() + 3
        while "muestra" not in tipos and asyncio.get_running_loop().time() < limite:
            try:
                mensaje = json.loads(await asyncio.wait_for(ws.recv(), max(0.1, limite - asyncio.get_running_loop().time())))
            except (TimeoutError, ValueError):
                break
            tipos.append(mensaje.get("tipo") if isinstance(mensaje, dict) else "no_objeto")
    return tipos[0] == "estado" and "muestra" in tipos, f"tipos recibidos: {', '.join(tipos[:4])}{'…' if len(tipos) > 4 else ''}"


async def _f33() -> tuple[bool, str]:
    async with _simulador("normal") as sim:
        await _conectado_tras()
        estado_http, cuerpo, _ = await http_post_pruebas(30)
        pid = (cuerpo.get("prueba") or {}).get("id") if isinstance(cuerpo, dict) else None
        try:
            if not es_uuid(pid or ""):
                raise ErrorVerificacion(f"iniciar devolvió HTTP {estado_http}")
            await esperar_a(lambda: _llegan_muestras(sim), 3)
            stream_ok, detalle_stream = await _primer_mensaje_stream()
            colecciones = await asyncio.to_thread(mongo_eval, MONGO_BD + ".getCollectionNames().length")
        finally:
            await detener_prueba(pid)
    ok = stream_ok and colecciones == "0"
    return ok, (
        f"/ws/stream durante la prueba ({detalle_stream}): {'estado y muestra' if stream_ok else 'NO'}; "
        f"colecciones en MongoDB: {colecciones}"
    )


async def _llegan_muestras(sim) -> bool:
    return sum(sim.enviadas.values()) > 0


async def _f34() -> tuple[bool, str]:
    # Sin simulador: el dispositivo no puede tener dos conexiones (4002). Se usa un cliente WebSocket directo.
    presentacion = {
        "tipo": "presentacion",
        "contrato": "1.0",
        "firmware": "simulador-0.1",
        "origen": "simulado",
    }
    async with connect(ws_url()) as ws:
        await ws.send(json.dumps(presentacion))
        await ws.send(json.dumps({"tipo": "tipo_desconocido_verificacion", "dato": 1}))
        await asyncio.sleep(1)
        conectado = await conectado_a()
        abierta = ws.state.name == "OPEN"
    secretos_en_estado = contiene_secreto(json.dumps(await estado_a(), ensure_ascii=False))
    ok = conectado and abierta and not secretos_en_estado
    return ok, (
        f"conectado tras tipo desconocido: {'sí' if conectado else 'no'}; "
        f"conexión abierta: {'sí' if abierta else 'no'}; secretos en /estado: {'SÍ' if secretos_en_estado else 'no'}"
    )


# Muestras inválidas de F38 (decimal, fuera de rango y bool); el resto de celdas son enteros válidos.
MUESTRAS_INVALIDAS_F38 = (
    {"C1": 1.5, "C2": 0, "C3": 0, "C4": 0},
    {"C1": 8388608, "C2": 0, "C3": 0, "C4": 0},
    {"C1": -8388609, "C2": 0, "C3": 0, "C4": 0},
    {"C1": True, "C2": 0, "C3": 0, "C4": 0},
    {"C1": 1.0, "C2": 0, "C3": 0, "C4": 0},
)


def _muestra(pid: str, seq: int, t_ms: int, celdas: dict) -> str:
    return json.dumps(
        {"tipo": "muestra", "prueba_id": pid, "seq": seq, "t_ms": t_ms, "celdas_crudo": celdas, "origen": "simulado"}
    )


def _lecturas_validas(valor) -> bool:
    """Entero ≥ 1, no bool."""
    return type(valor) is int and valor >= 1


def _codigo_error(cuerpo) -> str | None:
    if isinstance(cuerpo, dict) and isinstance(cuerpo.get("error"), dict):
        return cuerpo["error"].get("codigo")
    return None


async def _presentar(ws) -> bool:
    """Se presenta como simulado por un cliente directo y espera (≤ 3 s) a que /estado lo muestre conectado."""
    await ws.send(
        json.dumps({"tipo": "presentacion", "contrato": "1.0", "firmware": "simulador-verif", "origen": "simulado"})
    )
    return await esperar_a(conectado_a, 3)


async def _responder(ws, cmd: dict, resultado: str, **extra) -> None:
    await ws.send(json.dumps({"tipo": "respuesta", "id": cmd["id"], "resultado": resultado, **extra}))


async def _recibir_comando(ws, tipo_esperado: str) -> dict:
    cmd = json.loads(await asyncio.wait_for(ws.recv(), 3))
    if cmd.get("tipo") != tipo_esperado:
        raise ErrorVerificacion(f"se esperaba el comando {tipo_esperado}, llegó {cmd.get('tipo')}")
    return cmd


async def _detener_con_ws(ws, pid: str) -> tuple[int, object]:
    """POST /pruebas/{id}/detener mientras el cliente directo responde `detener` con `aceptado`."""
    tarea = asyncio.create_task(http_a("POST", f"/pruebas/{pid}/detener"))
    cmd = await _recibir_comando(ws, "detener")
    await _responder(ws, cmd, "aceptado")
    codigo, cuerpo, _ = await tarea
    return codigo, cuerpo


async def _tarar_con_respuesta(ws, resultado: str, **extra) -> tuple[int, object]:
    """POST /dispositivo/tarar mientras el cliente directo responde `tarar` con `resultado` y `extra`."""
    tarea = asyncio.create_task(http_a("POST", "/dispositivo/tarar"))
    cmd = await _recibir_comando(ws, "tarar")
    if not _lecturas_validas(cmd.get("lecturas")):
        raise ErrorVerificacion(f"tarar sin lecturas válidas: {cmd.get('lecturas')!r}")
    await _responder(ws, cmd, resultado, **extra)
    codigo, cuerpo, _ = await tarea
    return codigo, cuerpo


async def _ultimo_vacio() -> object:
    return (await estado_a()).get("dispositivo", {}).get("ultimo_vacio")


async def _f38() -> tuple[bool, str]:
    # Sin simulador: el dispositivo no puede tener dos conexiones (4002). Se usa un cliente WebSocket directo.
    async with connect(ws_url()) as ws:
        presentado = await _presentar(ws)
        tarea = asyncio.create_task(http_post_pruebas(30))
        cmd = await _recibir_comando(ws, "iniciar")
        await _responder(ws, cmd, "aceptado")
        codigo, cuerpo, _ = await tarea
        pid = (cuerpo.get("prueba") or {}).get("id") if isinstance(cuerpo, dict) else None
        contadores: dict = {}
        codigo_det, estado_det = None, None
        try:
            if not es_uuid(pid or ""):
                raise ErrorVerificacion(f"iniciar devolvió HTTP {codigo}")
            await ws.send(_muestra(pid, 0, 0, {"C1": -8388608, "C2": 8388607, "C3": 0, "C4": -1}))
            for celdas in MUESTRAS_INVALIDAS_F38:
                await ws.send(_muestra(pid, 1, 100, celdas))
            await ws.send(_muestra(pid, 1, 100, {"C1": -1000, "C2": 2000, "C3": -3000, "C4": 4000}))
            await asyncio.sleep(0.5)
            contadores = (await estado_a()).get("prueba_activa", {}) or {}
            contadores = contadores.get("contadores") or {}
            codigo_det, cuerpo_det = await _detener_con_ws(ws, pid)
            estado_det = (cuerpo_det.get("prueba") or {}).get("estado") if isinstance(cuerpo_det, dict) else None
        finally:
            if es_uuid(pid or "") and estado_det != "detenida":
                with contextlib.suppress(Exception):
                    await _detener_con_ws(ws, pid)
        abierta = ws.state.name == "OPEN"
    esperados = {"validas": 2, "invalidas": 5, "perdidas": 0, "recibidas": 7}
    cuentas_ok = all(contadores.get(k) == v for k, v in esperados.items())
    ok = presentado and codigo == 201 and cuentas_ok and codigo_det == 200 and estado_det == "detenida" and abierta
    return ok, (
        f"contadores validas {contadores.get('validas')}/2, invalidas {contadores.get('invalidas')}/5, "
        f"perdidas {contadores.get('perdidas')}/0, recibidas {contadores.get('recibidas')}/7; "
        f"detener HTTP {codigo_det} ({estado_det}); conexión abierta: {'sí' if abierta else 'no'}"
    )


async def _f39() -> tuple[bool, str]:
    # Sin simulador: cliente WebSocket directo (ver F34). Sin prueba activa en todo el escenario.
    async with connect(ws_url()) as ws:
        presentado = await _presentar(ws)
        ultimo_antes = await _ultimo_vacio()
        codigo_1, cuerpo_1 = await _tarar_con_respuesta(ws, "terminado")
        tras_1 = await _ultimo_vacio()
        codigo_2, _ = await _tarar_con_respuesta(
            ws, "terminado", vacio_crudo={"C1": 100.5, "C2": -200.5, "C3": 300.5}, lecturas=30
        )
        tras_2 = await _ultimo_vacio()
        vacio = {"C1": 100.5, "C2": -200.5, "C3": 300.5, "C4": -400.5}
        codigo_3, cuerpo_3 = await _tarar_con_respuesta(ws, "terminado", vacio_crudo=vacio, lecturas=7)
        tras_3 = await _ultimo_vacio()
    rechazo_1 = codigo_1 == 502 and _codigo_error(cuerpo_1) == "dispositivo_rechazo"
    rechazo_2 = codigo_2 == 502
    no_cambia = tras_1 == ultimo_antes and tras_2 == ultimo_antes
    aceptada = (
        codigo_3 == 200
        and isinstance(cuerpo_3, dict)
        and cuerpo_3.get("vacio_crudo") == vacio
        and cuerpo_3.get("lecturas") == 7
        and tras_3 == {"vacio_crudo": vacio, "lecturas": 7}
    )
    ok = presentado and rechazo_1 and rechazo_2 and no_cambia and aceptada
    return ok, (
        f"sin vacío: HTTP {codigo_1} ({_codigo_error(cuerpo_1)}); 3 celdas: HTTP {codigo_2}; "
        f"ultimo_vacio sin cambios: {'sí' if no_cambia else 'no'}; "
        f"vacío válido: HTTP {codigo_3}, lecturas {cuerpo_3.get('lecturas') if isinstance(cuerpo_3, dict) else None}, "
        f"en /estado: {'sí' if aceptada else 'no'}"
    )


async def _reenvios() -> int | None:
    valor = (await estado_a()).get("dispositivo", {}).get("reenvios")
    return valor if isinstance(valor, int) else None


async def _f40() -> tuple[bool, str]:
    """Modo pierde_primera (enmienda 002, D-014): el simulador pierde la primera respuesta de cada comando.

    El backend reenvía `iniciar`, `detener` y `tarar` con el mismo id: las tres operaciones terminan bien,
    el `detener` no lleva advertencias y `reenvios` aumenta en 3.
    """
    async with _simulador("pierde_primera") as sim:
        await _conectado_tras()
        reenvios_antes = await _reenvios()
        codigo_ini, cuerpo_ini, _ = await http_post_pruebas(30)
        pid = (cuerpo_ini.get("prueba") or {}).get("id") if isinstance(cuerpo_ini, dict) else None
        try:
            if not es_uuid(pid or ""):
                raise ErrorVerificacion(f"iniciar devolvió HTTP {codigo_ini}")
            await asyncio.sleep(1)
            codigo_det, cuerpo_det, _ = await http_a("POST", f"/pruebas/{pid}/detener")
            codigo_tara, _, _ = await http_a("POST", "/dispositivo/tarar")
        finally:
            await detener_prueba(pid)
        reenvios_despues = await _reenvios()
        tipos_reenviados = sorted(
            tipo for tipo in ("iniciar", "detener", "tarar")
            if sum(1 for c in sim.comandos if c.get("tipo") == tipo) == 2
        )
        ids_repetidos = all(
            sum(1 for c in sim.comandos if c.get("id") == id_cmd) == 2
            for id_cmd in {c.get("id") for c in sim.comandos}
        )
    advertencias = cuerpo_det.get("advertencias") if isinstance(cuerpo_det, dict) else None
    aumento = None if reenvios_antes is None or reenvios_despues is None else reenvios_despues - reenvios_antes
    ok = (
        codigo_ini == 201
        and codigo_det == 200
        and advertencias == []
        and codigo_tara == 200
        and aumento == 3
        and tipos_reenviados == ["detener", "iniciar", "tarar"]
        and ids_repetidos
    )
    return ok, (
        f"iniciar HTTP {codigo_ini}, detener HTTP {codigo_det} con advertencias {advertencias}, "
        f"tarar HTTP {codigo_tara}; reenvios +{aumento} (esperado 3); comandos repetidos con mismo id: "
        f"{'sí' if ids_repetidos else 'no'}"
    )


def _ejecutar_async(fn):
    return lambda: asyncio.run(fn())


def ejecutar(tabla: Tabla) -> None:
    """Registra en `tabla` las filas F18, F19, F20, F21, F22, F23, F33, F34, F38, F39 y F40."""
    comprobar(tabla, "F18", "Sin prueba durante 5 s con normal: sin descartes ni muestras enviadas", "RF-07", _ejecutar_async(_f18))
    comprobar(tabla, "F19", "Modo sin_prueba (20 muestras): descartadas_sin_prueba +20, sin registros, sin 20 líneas de descarte", "RF-17, RNF-08", _ejecutar_async(_f19))
    comprobar(tabla, "F20", "Modo invalidas: invalidas y validas coinciden con el simulador; conexión abierta", "RF-18", _ejecutar_async(_f20))
    comprobar(tabla, "F21", "Modo salta_seq: perdidas = 3", "RF-19", _ejecutar_async(_f21))
    comprobar(tabla, "F22", "Modo duplica: duplicadas coinciden y no cuentan como válidas", "RF-19", _ejecutar_async(_f22))
    comprobar(tabla, "F23", "Modo desordena: fuera_de_orden coincide con las inyectadas", "RF-19", _ejecutar_async(_f23))
    comprobar(tabla, "F33", "Sin series en MongoDB; /ws/stream envía estado y luego muestras durante una prueba", "RF-21 (002, enmendado por 005 RF-09/RF-12)", _ejecutar_async(_f33))
    comprobar(tabla, "F34", "Tipo desconocido ignorado sin cerrar la conexión; /estado sin secretos", "RNF-07", _ejecutar_async(_f34))
    comprobar(tabla, "F38", "Muestras con decimal, fuera de rango o bool inválidas; negativas y extremos válidos", "RF-18, RF-35", _ejecutar_async(_f38))
    comprobar(tabla, "F39", "tarar: terminado sin vacío válido se rechaza; con vacío válido se acepta", "RF-06, RF-15, RF-35", _ejecutar_async(_f39))
    comprobar(tabla, "F40", "Modo pierde_primera: iniciar 201, detener 200 sin advertencias, tarar 200 y reenvios +3 (mismo id)", "RF-06a, RF-06b (enmienda 002)", _ejecutar_async(_f40))
