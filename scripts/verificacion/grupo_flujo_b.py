"""Grupo de flujo B de la verificación automática (spec 002, plan §4.1 filas F18..F23, F33 y F34; T27).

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


async def _sin_mensajes_stream(segundos: float) -> bool:
    """True si `/ws/stream` no envía ningún mensaje en `segundos`."""
    url = base_url().replace("http://", "ws://") + "/ws/stream"
    async with connect(url) as ws:
        try:
            await asyncio.wait_for(ws.recv(), segundos)
        except TimeoutError:
            return True
    return False


async def _f33() -> tuple[bool, str]:
    async with _simulador("normal") as sim:
        await _conectado_tras()
        estado_http, cuerpo, _ = await http_post_pruebas(30)
        pid = (cuerpo.get("prueba") or {}).get("id") if isinstance(cuerpo, dict) else None
        try:
            if not es_uuid(pid or ""):
                raise ErrorVerificacion(f"iniciar devolvió HTTP {estado_http}")
            await esperar_a(lambda: _llegan_muestras(sim), 3)
            sin_mensajes = await _sin_mensajes_stream(2)
            colecciones = await asyncio.to_thread(mongo_eval, MONGO_BD + ".getCollectionNames().length")
        finally:
            await detener_prueba(pid)
    ok = sin_mensajes and colecciones == "0"
    return ok, (
        f"stream sin mensajes durante la prueba: {'sí' if sin_mensajes else 'NO'}; "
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
        "calibracion": "SIMULADO",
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


def _ejecutar_async(fn):
    return lambda: asyncio.run(fn())


def ejecutar(tabla: Tabla) -> None:
    """Registra en `tabla` las filas F18, F19, F20, F21, F22, F23, F33 y F34."""
    comprobar(tabla, "F18", "Sin prueba durante 5 s con normal: sin descartes ni muestras enviadas", "RF-07", _ejecutar_async(_f18))
    comprobar(tabla, "F19", "Modo sin_prueba (20 muestras): descartadas_sin_prueba +20, sin registros, sin 20 líneas de descarte", "RF-17, RNF-08", _ejecutar_async(_f19))
    comprobar(tabla, "F20", "Modo invalidas: invalidas y validas coinciden con el simulador; conexión abierta", "RF-18", _ejecutar_async(_f20))
    comprobar(tabla, "F21", "Modo salta_seq: perdidas = 3", "RF-19", _ejecutar_async(_f21))
    comprobar(tabla, "F22", "Modo duplica: duplicadas coinciden y no cuentan como válidas", "RF-19", _ejecutar_async(_f22))
    comprobar(tabla, "F23", "Modo desordena: fuera_de_orden coincide con las inyectadas", "RF-19", _ejecutar_async(_f23))
    comprobar(tabla, "F33", "Sin series en MongoDB y /ws/stream sin mensajes durante una prueba", "RF-21", _ejecutar_async(_f33))
    comprobar(tabla, "F34", "Tipo desconocido ignorado sin cerrar la conexión; /estado sin secretos", "RNF-07", _ejecutar_async(_f34))
