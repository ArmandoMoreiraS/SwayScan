"""Grupo de flujo C de la verificación automática (spec 002, plan §4.1 filas F24..F32; T28).

Fallos y recuperación: rechazo y no respuesta del ESP32, concurrencia de `iniciar`, segunda conexión,
PostgreSQL caída antes y durante una prueba, desconexión abrupta, reinicio del backend y servicio
simulador opcional (`--profile simulador`).

**Todos los datos son SIMULADOS** (`scripts/simulador_esp32.py`, origen `simulado`). Cada escenario
restaura PostgreSQL, el backend y el simulador en `finally` y detiene la prueba que creó.
"""

import asyncio
import contextlib
import json
import time

from verificacion.nucleo import (
    ErrorVerificacion,
    Tabla,
    comprobar,
    con_simulador,
    conectado_a,
    detener_prueba,
    docker,
    es_uuid,
    esperar_a,
    esperar_salud_ok,
    estado_a,
    http_a,
    num_registros,
    psql_a,
)

# Estados de registro que cierran una prueba (F29).
ESTADOS_CERRADOS = ("detenida", "interrumpida")


@contextlib.asynccontextmanager
async def _simulador(modo: str = "normal", espera_presentacion: bool = True, **kw):
    """Simulador con conexión abierta durante el bloque. Se cancela al salir."""
    async with con_simulador(modo, espera_presentacion, **kw) as sim:
        yield sim


def servicios_en_ejecucion() -> set[str]:
    """Nombres de servicio de compose que están en ejecución (`docker compose ps --format json`)."""
    rc, salida = docker("ps", "--format", "json")
    if rc != 0:
        raise ErrorVerificacion("docker compose ps falló")
    texto = salida.strip()
    if not texto:
        return set()
    if texto.startswith("["):
        entradas = json.loads(texto)
    else:
        entradas = [json.loads(linea) for linea in texto.splitlines() if linea.strip().startswith("{")]
    return {
        str(e.get("Service", ""))
        for e in entradas
        if str(e.get("State", "running")).lower() == "running"
    }


async def _docker_a(*args: str, timeout: float = 120) -> tuple[int, str]:
    """Versión asíncrona de `docker` (no bloquea el simulador de la prueba en curso)."""
    return await asyncio.to_thread(docker, *args, timeout=timeout)


async def _restaurar_postgres() -> bool:
    """Arranca PostgreSQL y espera hasta 60 s a que `/health` vuelva a `ok`."""
    await _docker_a("start", "postgres")
    return await asyncio.to_thread(esperar_salud_ok, 60)


async def _conectado_tras(segundos: float = 3) -> bool:
    return await esperar_a(conectado_a, segundos)


async def _post_pruebas(condicion: int = 1, duracion_s: float = 30):
    return await http_a("POST", "/pruebas", {"condicion": condicion, "duracion_s": duracion_s})


def _codigo_error(cuerpo) -> str | None:
    if isinstance(cuerpo, dict) and isinstance(cuerpo.get("error"), dict):
        return cuerpo["error"].get("codigo")
    return None


def _pid_error(cuerpo) -> str | None:
    """UUID de la prueba indicado en `error.prueba_id`, o None."""
    if isinstance(cuerpo, dict) and isinstance(cuerpo.get("error"), dict):
        pid = cuerpo["error"].get("prueba_id")
        return pid if es_uuid(pid or "") else None
    return None


def _id_prueba(cuerpo) -> str | None:
    """UUID de la prueba de una respuesta 201, o None."""
    if isinstance(cuerpo, dict) and isinstance(cuerpo.get("prueba"), dict):
        pid = cuerpo["prueba"].get("id")
        return pid if es_uuid(pid or "") else None
    return None


async def _estado_pg(pid: str | None) -> str:
    """Estado de la fila de `pruebas` (UUID validado antes de interpolar)."""
    if not es_uuid(pid or ""):
        raise ErrorVerificacion("prueba sin UUID válido")
    return await psql_a(f"SELECT estado FROM pruebas WHERE id='{pid}'")


async def _estado_pg_es(pid: str | None, esperado: str) -> bool:
    return await _estado_pg(pid) == esperado


async def _num_registros_a() -> int:
    return await asyncio.to_thread(num_registros)


async def _sin_prueba() -> bool:
    est = await estado_a()
    return bool(est) and est.get("prueba_activa") is None


async def _sin_dispositivo_ni_prueba() -> bool:
    est = await estado_a()
    return bool(est) and not (est.get("dispositivo") or {}).get("conectado") and est.get("prueba_activa") is None


async def _conectado_simulado() -> bool:
    disp = (await estado_a()).get("dispositivo") or {}
    return disp.get("conectado") is True and disp.get("origen") == "simulado"


async def _no_conectado() -> bool:
    est = await estado_a()
    return bool(est) and not (est.get("dispositivo") or {}).get("conectado")


def _recibidas(estado: dict) -> int | None:
    activa = estado.get("prueba_activa") or {}
    return (activa.get("contadores") or {}).get("recibidas")


async def _cierre_recibido_a(sim) -> bool:
    return sim.cierre is not None


# ---------------------------------------------------------------------------
# Escenarios
# ---------------------------------------------------------------------------


async def _f24() -> tuple[bool, str]:
    async with _simulador("rechaza_iniciar"):
        await _conectado_tras()
        codigo, cuerpo, _ = await _post_pruebas(1, 30)
        pid = _pid_error(cuerpo)
        estado_pg = await _estado_pg(pid) if pid else ""
        sin_prueba = await _sin_prueba()
    codigo_error = _codigo_error(cuerpo)
    ok = (
        codigo == 502
        and codigo_error == "dispositivo_rechazo"
        and pid is not None
        and estado_pg == "fallida"
        and sin_prueba
    )
    return ok, (
        f"HTTP {codigo}, código {codigo_error}; id en error: {'sí' if pid else 'no'}; "
        f"registro: {estado_pg or 'sin id'}; prueba activa en /estado: {'no' if sin_prueba else 'SÍ'}"
    )


async def _f25() -> tuple[bool, str]:
    async with _simulador("no_responde"):
        await _conectado_tras()
        codigo, cuerpo, seg = await _post_pruebas(1, 30)
        pid = _pid_error(cuerpo)
        estado_pg = await _estado_pg(pid) if pid else ""
        # Con el reintento de la enmienda 002 (D-014) el tarar tarda hasta ~10 s: el timeout HTTP va por encima
        codigo_tara, _, seg_tara = await http_a("POST", "/dispositivo/tarar", timeout=15)
    ok = (
        codigo == 504
        and seg <= 4.5
        and estado_pg == "fallida"
        and codigo_tara == 504
        and seg_tara <= 10.5
    )
    return ok, (
        f"iniciar HTTP {codigo} en {seg:.2f} s (máx. 4.5); registro: {estado_pg or 'sin id'}; "
        f"tarar HTTP {codigo_tara} en {seg_tara:.2f} s (máx. 10.5)"
    )


async def _f26() -> tuple[bool, str]:
    async with _simulador("normal"):
        await _conectado_tras()
        antes = await _num_registros_a()
        resultados = await asyncio.gather(_post_pruebas(1, 30), _post_pruebas(1, 30))
        despues = await _num_registros_a()
        codigos = sorted(r[0] for r in resultados)
        pids = [_id_prueba(r[1]) for r in resultados if r[0] == 201]
        for pid in pids:
            await detener_prueba(pid)
    ok = codigos == [201, 409] and despues - antes == 1
    return ok, f"códigos de las dos peticiones: {codigos}; registros nuevos: {despues - antes} (esperado 1)"


async def _f27() -> tuple[bool, str]:
    async with _simulador("normal"):
        await _conectado_tras()
        codigo, cuerpo, _ = await _post_pruebas(1, 60)
        pid = _id_prueba(cuerpo)
        try:
            if pid is None:
                raise ErrorVerificacion(f"iniciar devolvió HTTP {codigo}")
            async with _simulador("normal", espera_presentacion=False) as segundo:
                cerrado = await esperar_a(lambda: _cierre_recibido_a(segundo), 5)
                codigo_cierre = segundo.cierre[0] if segundo.cierre else None
            conectado = bool((await estado_a()).get("dispositivo", {}).get("conectado"))
            estado_pg = await _estado_pg(pid)
        finally:
            await detener_prueba(pid)
    ok = (
        codigo == 201
        and cerrado
        and codigo_cierre == 4002
        and conectado
        and estado_pg == "activa"
    )
    return ok, (
        f"cierre de la segunda conexión: {codigo_cierre}; primer simulador conectado: "
        f"{'sí' if conectado else 'no'}; registro de la prueba: {estado_pg}"
    )


async def _f28() -> tuple[bool, str]:
    restaurada = False
    async with _simulador("normal") as sim:
        await _conectado_tras()
        try:
            rc_stop, _ = await _docker_a("stop", "postgres")
            codigo, cuerpo, _ = await _post_pruebas(1, 30)
            iniciar_enviado = any(c.get("tipo") == "iniciar" for c in sim.comandos)
        finally:
            restaurada = await _restaurar_postgres()
    codigo_error = _codigo_error(cuerpo)
    ok = (
        rc_stop == 0
        and codigo == 503
        and codigo_error == "postgres_no_disponible"
        and not iniciar_enviado
        and restaurada
    )
    return ok, (
        f"docker stop postgres código {rc_stop}; HTTP {codigo}, código {codigo_error}; "
        f"iniciar enviado al simulador: {'SÍ' if iniciar_enviado else 'no'}; "
        f"PostgreSQL recuperada: {'sí' if restaurada else 'NO'}"
    )


async def _f29() -> tuple[bool, str]:
    restaurada = False
    estado_final = ""
    codigo_det = None
    async with _simulador("normal"):
        await _conectado_tras()
        codigo, cuerpo, _ = await _post_pruebas(1, 60)
        pid = _id_prueba(cuerpo)
        try:
            if pid is None:
                raise ErrorVerificacion(f"iniciar devolvió HTTP {codigo}")
            await _docker_a("stop", "postgres")
            recibidas_1 = _recibidas(await estado_a())
            await asyncio.sleep(2)
            recibidas_2 = _recibidas(await estado_a())
            restaurada = await _restaurar_postgres()
            codigo_det, _, _ = await http_a("POST", f"/pruebas/{pid}/detener")
            estado_final = await _estado_pg(pid)
            if estado_final == "activa":
                await psql_a(f"UPDATE pruebas SET estado='interrumpida' WHERE id='{pid}'")
                estado_final = await _estado_pg(pid)
        finally:
            await _restaurar_postgres()
            await detener_prueba(pid)
    crecen = recibidas_1 is not None and recibidas_2 is not None and recibidas_2 > recibidas_1
    ok = (
        codigo == 201
        and crecen
        and restaurada
        and codigo_det == 200
        and estado_final in ESTADOS_CERRADOS
    )
    return ok, (
        f"recibidas con PostgreSQL caída: {recibidas_1} -> {recibidas_2}; PostgreSQL recuperada: "
        f"{'sí' if restaurada else 'NO'}; detener HTTP {codigo_det}; registro final: {estado_final}"
    )


async def _f30() -> tuple[bool, str]:
    codigo = None
    async with _simulador("desconecta", desconecta_tras=10):
        await _conectado_tras()
        codigo, cuerpo, _ = await _post_pruebas(1, 60)
        pid = _id_prueba(cuerpo)
        try:
            if pid is None:
                raise ErrorVerificacion(f"iniciar devolvió HTTP {codigo}")
            inicio = time.monotonic()
            sin_todo = await esperar_a(_sin_dispositivo_ni_prueba, 5)
            seg = time.monotonic() - inicio
            interrumpida = await esperar_a(lambda: _estado_pg_es(pid, "interrumpida"), 5)
        finally:
            await detener_prueba(pid)
    async with _simulador("normal") as reconectado:
        conectado = await _conectado_tras()
        await asyncio.sleep(3)
        enviadas = sum(reconectado.enviadas.values())
        sin_prueba = await _sin_prueba()
    ok = codigo == 201 and sin_todo and interrumpida and conectado and enviadas == 0 and sin_prueba
    return ok, (
        f"sin dispositivo ni prueba tras {seg:.2f} s (máx. 5); registro interrumpida: "
        f"{'sí' if interrumpida else 'no'}; muestras del simulador reconectado: {enviadas}; "
        f"prueba activa: {'no' if sin_prueba else 'SÍ'}"
    )


async def _f31() -> tuple[bool, str]:
    async with _simulador("normal"):
        await _conectado_tras()
        codigo, cuerpo, _ = await _post_pruebas(1, 60)
        pid = _id_prueba(cuerpo)
        try:
            if pid is None:
                raise ErrorVerificacion(f"iniciar devolvió HTTP {codigo}")
            rc, _ = await _docker_a("restart", "backend", timeout=180)
            salud = await asyncio.to_thread(esperar_salud_ok, 90)
            interrumpida = await esperar_a(lambda: _estado_pg_es(pid, "interrumpida"), 10)
            sin_prueba = await _sin_prueba()
        finally:
            await detener_prueba(pid)
    ok = codigo == 201 and rc == 0 and salud and interrumpida and sin_prueba
    return ok, (
        f"restart backend código {rc}; salud ok: {'sí' if salud else 'no'}; "
        f"registro interrumpida: {'sí' if interrumpida else 'no'}; prueba activa: {'no' if sin_prueba else 'SÍ'}"
    )


async def _f32() -> tuple[bool, str]:
    servicios = await asyncio.to_thread(servicios_en_ejecucion)
    fuera_con_up_normal = "simulador" not in servicios
    rc_up = rc_pausa = None
    conectado = caido = False
    medido = None
    try:
        rc_up, _ = await _docker_a("--profile", "simulador", "up", "-d", "simulador", timeout=300)
        conectado = await esperar_a(_conectado_simulado, 15)
        inicio = time.monotonic()
        rc_pausa, _ = await _docker_a("pause", "simulador")
        caido = await esperar_a(_no_conectado, 5)
        medido = time.monotonic() - inicio
        await _docker_a("unpause", "simulador")
    finally:
        await _docker_a("--profile", "simulador", "rm", "-sf", "simulador")
    ok = fuera_con_up_normal and rc_up == 0 and conectado and rc_pausa == 0 and caido
    return ok, (
        f"simulador fuera del up normal: {'sí' if fuera_con_up_normal else 'NO'}; "
        f"conectado con origen simulado: {'sí' if conectado else 'no'}; "
        f"caída tras pause: {'sí' if caido else 'no'} en {medido if medido is None else round(medido, 2)} s (máx. 5)"
    )


def _ejecutar_async(fn):
    return lambda: asyncio.run(fn())


def ejecutar(tabla: Tabla) -> None:
    """Registra en `tabla` las filas F24..F32 (cada una con su escenario)."""
    comprobar(tabla, "F24", "Modo rechaza_iniciar: 502 dispositivo_rechazo con id, registro fallida, sin prueba activa", "RF-11", _ejecutar_async(_f24))
    comprobar(tabla, "F25", "Modo no_responde: iniciar 504 en 4,5 s o menos con registro fallida; tarar 504 en 10,5 s o menos (con reenvío, D-014)", "RF-06, RF-11, RNF-04", _ejecutar_async(_f25))
    comprobar(tabla, "F26", "Dos iniciar simultáneos: exactamente un 201 y un 409; un registro nuevo", "RF-09", _ejecutar_async(_f26))
    comprobar(tabla, "F27", "Segunda conexión: cierre 4002 y el primer simulador sigue con su prueba activa", "RF-25", _ejecutar_async(_f27))
    comprobar(tabla, "F28", "PostgreSQL caída: iniciar 503 postgres_no_disponible y sin comando iniciar", "RF-11", _ejecutar_async(_f28))
    comprobar(tabla, "F29", "PostgreSQL caída durante una prueba: los contadores siguen creciendo y se cierra la prueba", "RF-22", _ejecutar_async(_f29))
    comprobar(tabla, "F30", "Modo desconecta: sin dispositivo ni prueba en 5 s, registro interrumpida y reconexión sin muestras", "RF-23, RF-07, RNF-05", _ejecutar_async(_f30))
    comprobar(tabla, "F31", "Reinicio del backend con prueba activa: registro interrumpida y sin prueba activa", "RF-24", _ejecutar_async(_f31))
    comprobar(tabla, "F32", "Simulador opcional: fuera del up normal, se conecta con profile, pause lo deja caído en 5 s", "RF-32, RNF-05", _ejecutar_async(_f32))
