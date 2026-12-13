"""Grupo de flujo A de la verificación automática (spec 002, plan §4.1 filas F01..F17 y F35; T26).

Conexión, control y ciclo de vida de las pruebas, usando el simulador del ESP32 (`scripts/simulador_esp32.py`).

**Todos los datos son SIMULADOS** (origen `simulado`, calibración `SIMULADO` asignada por el backend, o `cal-<n>` si
hay una calibración simulada vigente, spec 003). Cada escenario termina
deteniendo la prueba que creó (`finally`) y cancelando su simulador.
"""

import asyncio
import contextlib
import math
import re
import shutil
import tempfile
import time
from pathlib import Path

from verificacion.nucleo import (
    RAIZ,
    ErrorVerificacion,
    Tabla,
    comprobar,
    con_simulador,
    conectado_a,
    detener_prueba,
    docker,
    es_uuid,
    esperar_a,
    estado_a,
    http_a,
    num_registros,
    psql_a,
)

# Estado compartido entre escenarios de este grupo (se reinicia en `ejecutar`).
_ESTADO: dict[str, list] = {"sims": [], "origenes": []}

# Cuerpos de POST /pruebas que deben devolver 422 (F08).
CUERPOS_INVALIDOS = (
    {"duracion_s": 30},
    {"condicion": 0, "duracion_s": 30},
    {"condicion": 5, "duracion_s": 30},
    {"condicion": "a", "duracion_s": 30},
    {"condicion": 1},
    {"condicion": 1, "duracion_s": 0},
    {"condicion": 1, "duracion_s": -1},
    {"condicion": 1, "duracion_s": "x"},
)


# ---------------------------------------------------------------------------
# Auxiliares
# ---------------------------------------------------------------------------


@contextlib.asynccontextmanager
async def _simulador(modo: str = "normal", espera_presentacion: bool = True, **kw):
    """Igual que `con_simulador`, pero guarda el simulador para revisar sus comandos al final (F35)."""
    async with con_simulador(modo, espera_presentacion, **kw) as sim:
        _ESTADO["sims"].append(sim)
        yield sim


async def _num_registros_a() -> int:
    return await asyncio.to_thread(num_registros)


async def _conectado_tras(segundos: float = 3) -> bool:
    return await esperar_a(conectado_a, segundos)


async def _post_pruebas(condicion: int = 1, duracion_s: float = 30):
    return await http_a("POST", "/pruebas", {"condicion": condicion, "duracion_s": duracion_s})


def _codigo_error(cuerpo) -> str | None:
    if isinstance(cuerpo, dict) and isinstance(cuerpo.get("error"), dict):
        return cuerpo["error"].get("codigo")
    return None


def _id_prueba(cuerpo) -> str | None:
    """UUID de la prueba de una respuesta 201, o None."""
    if isinstance(cuerpo, dict) and isinstance(cuerpo.get("prueba"), dict):
        pid = cuerpo["prueba"].get("id")
        return pid if es_uuid(pid or "") else None
    return None


def _objeto_prueba(cuerpo) -> dict:
    if isinstance(cuerpo, dict) and isinstance(cuerpo.get("prueba"), dict):
        return cuerpo["prueba"]
    return {}


async def _pg_prueba(pid: str | None, columnas: str) -> list[str]:
    """Lee columnas de la fila de `pruebas` (UUID validado antes de interpolar)."""
    if not es_uuid(pid or ""):
        raise ErrorVerificacion("prueba sin UUID válido")
    fila = await psql_a(f"SELECT {columnas} FROM pruebas WHERE id='{pid}'")
    return fila.split("|") if fila else []


async def _estado_pg(pid: str | None) -> str:
    fila = await _pg_prueba(pid, "estado")
    return fila[0] if fila else ""


def _buscar_comando(sim, tipo: str, pid: str | None):
    """Primer comando del simulador con ese `tipo` y `prueba_id`, o None."""
    for comando in sim.comandos:
        if comando.get("tipo") == tipo and comando.get("prueba_id") == pid:
            return comando
    return None


async def _llego_comando(sim, tipo: str, pid: str | None) -> bool:
    return _buscar_comando(sim, tipo, pid) is not None


def _lecturas_validas(valor) -> bool:
    """Entero ≥ 1, no bool (`True` es subclase de `int`)."""
    return type(valor) is int and valor >= 1


def _vacio_valido(vacio) -> bool:
    """Objeto con exactamente C1..C4 y valores int/float finitos (no bool)."""
    if not isinstance(vacio, dict) or set(vacio) != {"C1", "C2", "C3", "C4"}:
        return False
    return all(type(v) in (int, float) and math.isfinite(v) for v in vacio.values())


def _recibidas(estado: dict) -> int | None:
    activa = estado.get("prueba_activa") or {}
    return (activa.get("contadores") or {}).get("recibidas")


# ---------------------------------------------------------------------------
# Escenarios
# ---------------------------------------------------------------------------


async def _f01() -> tuple[bool, str]:
    """F01: tablas existentes. F02: migración rota falla nombrándola y no se aplica nada."""
    tablas = await psql_a(
        "SELECT to_regclass('pruebas') IS NOT NULL AND to_regclass('schema_migraciones') IS NOT NULL"
    )
    with tempfile.TemporaryDirectory() as carpeta:
        for sql in (RAIZ / "backend" / "migrations").glob("*.sql"):
            shutil.copy(sql, carpeta)
        (Path(carpeta) / "0099_rota.sql").write_text("SELECT esto_no_es_sql;\n", encoding="utf-8")
        rc, salida = await asyncio.to_thread(
            docker, "run", "--rm", "--no-deps", "-v", f"{carpeta}:/app/migrations", "migraciones", timeout=300
        )
    nombra = "0099_rota" in salida
    aplicada = await psql_a("SELECT count(*) FROM schema_migraciones WHERE version LIKE '0099%'")
    ok = tablas == "t" and rc != 0 and nombra and aplicada == "0"
    return ok, (
        f"tablas: {'sí' if tablas == 't' else 'no'}; migración rota: código {rc}, "
        f"nombra 0099_rota: {'sí' if nombra else 'no'}, 0099 aplicada: {'no' if aplicada == '0' else 'SÍ'}"
    )


async def _f03() -> tuple[bool, str]:
    est = await estado_a()
    conectado = est.get("dispositivo", {}).get("conectado")
    activa = est.get("prueba_activa")
    ok = conectado is False and activa is None
    return ok, f"conectado={conectado}; prueba activa: {'sí' if activa else 'no'}"


async def _f04() -> tuple[bool, str]:
    antes = await _num_registros_a()
    estado_http, cuerpo, _ = await _post_pruebas()
    despues = await _num_registros_a()
    codigo = _codigo_error(cuerpo)
    ok = estado_http == 409 and codigo == "dispositivo_no_conectado" and antes == despues
    return ok, f"HTTP {estado_http}, código {codigo}; registros nuevos: {despues - antes}"


async def _f05() -> tuple[bool, str]:
    async with _simulador("sin_presentacion", espera_presentacion=False):
        await asyncio.sleep(1)
        conectado = await conectado_a()
    return not conectado, f"conectado tras 1 s: {'sí' if conectado else 'no'}"


async def _cierre_recibido(sim) -> bool:
    return sim.cierre is not None


async def _f06() -> tuple[bool, str]:
    async with _simulador("version_incompatible") as sim:
        cerrado = await esperar_a(lambda: _cierre_recibido(sim), 3)
        codigo, motivo = sim.cierre if sim.cierre else (None, "")
        conectado = await conectado_a()
    ok = cerrado and codigo == 4001 and bool(motivo) and not conectado
    return ok, f"cierre {codigo}; con motivo: {'sí' if motivo else 'no'}; conectado: {'sí' if conectado else 'no'}"


async def _f07() -> tuple[bool, str]:
    async with _simulador("normal"):
        conectado = await _conectado_tras()
        disp = (await estado_a()).get("dispositivo", {})
    _ESTADO["origenes"].append(disp.get("origen"))
    firmware = str(disp.get("firmware") or "")
    ok = (
        conectado
        and disp.get("origen") == "simulado"
        and "calibracion" not in disp
        and "ultimo_vacio" in disp
        and firmware.startswith("simulador")
    )
    return ok, (
        f"conectado: {'sí' if conectado else 'no'}; origen={disp.get('origen')}; "
        f"calibracion en el estado: {'sí' if 'calibracion' in disp else 'no'}; firmware={firmware}"
    )


async def _f08() -> tuple[bool, str]:
    antes = await _num_registros_a()
    codigos = []
    for cuerpo in CUERPOS_INVALIDOS:
        codigo, _, _ = await http_a("POST", "/pruebas", cuerpo)
        codigos.append(codigo)
    despues = await _num_registros_a()
    ok = all(c == 422 for c in codigos) and antes == despues
    return ok, f"{len(CUERPOS_INVALIDOS)} cuerpos inválidos: códigos {sorted(set(codigos))}; registros nuevos: {despues - antes}"


async def _f09() -> tuple[bool, str]:
    async with _simulador("normal") as sim:
        conectado = await _conectado_tras()
        inicio = time.monotonic()
        codigo, cuerpo, seg = await _post_pruebas(2, 30)
        pid = _id_prueba(cuerpo)
        prueba = _objeto_prueba(cuerpo)
        _ESTADO["origenes"].append(prueba.get("origen"))
        try:
            llego = await esperar_a(lambda: _llego_comando(sim, "iniciar", pid), 1)
            comando = _buscar_comando(sim, "iniciar", pid)
            latencia = comando["recibido_en"] - inicio if comando else None
            fila = await _pg_prueba(pid, "condicion,duracion_s,estado,calibracion,origen,firmware_version")
        finally:
            await detener_prueba(pid)
    datos_ok = len(fila) == 6 and fila[0] == "2" and float(fila[1]) == 30.0 and fila[2] == "activa"
    # Spec 003: la prueba lleva `SIMULADO` o `cal-<versión>` según haya calibración simulada vigente.
    calibracion_ok = len(fila) == 6 and (fila[3] == "SIMULADO" or re.fullmatch(r"cal-\d+", fila[3]) is not None)
    datos_ok = datos_ok and calibracion_ok and fila[4] == "simulado" and fila[5].startswith("simulador")
    ok = (
        conectado
        and codigo == 201
        and pid is not None
        and seg < 1.0
        and llego
        and latencia is not None
        and latencia <= 0.5
        and datos_ok
    )
    return ok, (
        f"HTTP {codigo}; UUID: {'sí' if pid else 'no'}; {seg:.3f} s; "
        f"comando iniciar: {'sí' if llego else 'no'} ({latencia if latencia is None else round(latencia, 3)} s); "
        f"registro PG correcto: {'sí' if datos_ok else 'no'}"
    )


async def _f10() -> tuple[bool, str]:
    async with _simulador("normal"):
        await _conectado_tras()
        codigo1, cuerpo1, _ = await _post_pruebas(1, 30)
        pid = _id_prueba(cuerpo1)
        try:
            antes = await _num_registros_a()
            codigo2, cuerpo2, _ = await _post_pruebas(1, 30)
            despues = await _num_registros_a()
            id_error = (cuerpo2.get("error") or {}).get("prueba_id") if isinstance(cuerpo2, dict) else None
        finally:
            await detener_prueba(pid)
    ok = (
        codigo1 == 201
        and codigo2 == 409
        and _codigo_error(cuerpo2) == "prueba_activa"
        and id_error == pid
        and antes == despues
    )
    return ok, f"segundo POST HTTP {codigo2}; id coincide: {'sí' if id_error == pid else 'no'}; registros nuevos: {despues - antes}"


async def _f11() -> tuple[bool, str]:
    async with _simulador("normal") as sim:
        await _conectado_tras()
        codigo, cuerpo, _ = await _post_pruebas(1, 30)
        pid = _id_prueba(cuerpo)
        try:
            codigo_tara, cuerpo_tara, _ = await http_a("POST", "/dispositivo/tarar")
            await asyncio.sleep(1)
            tara_enviada = any(c.get("tipo") == "tarar" for c in sim.comandos)
        finally:
            await detener_prueba(pid)
    ok = codigo == 201 and codigo_tara == 409 and _codigo_error(cuerpo_tara) == "prueba_activa" and not tara_enviada
    return ok, f"tarar HTTP {codigo_tara}; tarar enviada al simulador: {'SÍ' if tara_enviada else 'no'}"


async def _f12() -> tuple[bool, str]:
    async with _simulador("normal"):
        await _conectado_tras()
        codigo, cuerpo, _ = await _post_pruebas(1, 10)
        pid = _id_prueba(cuerpo)
        try:
            await asyncio.sleep(2)
            _, estado1, seg_estado1 = await http_a("GET", "/estado")
            _, _, seg_salud = await http_a("GET", "/health")
            recibidas1 = _recibidas(estado1 if isinstance(estado1, dict) else {})
            await asyncio.sleep(6)
            _, estado2, seg_estado2 = await http_a("GET", "/estado")
            estado2 = estado2 if isinstance(estado2, dict) else {}
            recibidas2 = _recibidas(estado2)
            activa = estado2.get("prueba_activa") or {}
            _ESTADO["origenes"].append((estado2.get("dispositivo") or {}).get("origen"))
            frecuencia = (activa.get("contadores") or {}).get("frecuencia_hz")
            await esperar_a(lambda: _estado_pg_es(pid, "completada"), 6)
            estado_final = await _estado_pg(pid)
        finally:
            await detener_prueba(pid)
    lat_ok = max(seg_estado1, seg_salud, seg_estado2) < 1.0
    frec_ok = isinstance(frecuencia, (int, float)) and 9.5 <= frecuencia <= 10.5
    crecen = recibidas1 is not None and recibidas2 is not None and recibidas2 > recibidas1 > 0
    ok = codigo == 201 and lat_ok and frec_ok and crecen and estado_final == "completada"
    return ok, (
        f"frecuencia a 8 s: {frecuencia} Hz; recibidas {recibidas1} -> {recibidas2}; "
        f"máx. latencia {max(seg_estado1, seg_salud, seg_estado2):.3f} s; estado final: {estado_final}"
    )


async def _estado_pg_es(pid: str | None, esperado: str) -> bool:
    return await _estado_pg(pid) == esperado


async def _f13() -> tuple[bool, str]:
    async with _simulador("normal") as sim:
        await _conectado_tras()
        codigo, cuerpo, _ = await _post_pruebas(1, 60)
        pid = _id_prueba(cuerpo)
        try:
            await asyncio.sleep(2)
            codigo_det, cuerpo_det, _ = await http_a("POST", f"/pruebas/{pid}/detener")
            prueba = _objeto_prueba(cuerpo_det)
            contadores = prueba.get("contadores") or {}
            _ESTADO["origenes"].append(prueba.get("origen"))
            recibidas_resp = contadores.get("recibidas")
            perdidas_resp = contadores.get("perdidas")
            await asyncio.sleep(1)
            fila = await _pg_prueba(pid, "estado,fin_en IS NOT NULL,recibidas,perdidas")
            detener_enviado = any(
                c.get("tipo") == "detener" and c.get("prueba_id") == pid for c in sim.comandos
            )
            sin_activa = (await estado_a()).get("prueba_activa") is None
        finally:
            await detener_prueba(pid)
    ok = (
        codigo == 201
        and codigo_det == 200
        and prueba.get("estado") == "detenida"
        and detener_enviado
        and len(fila) == 4
        and fila[0] == "detenida"
        and fila[1] == "t"
        and fila[2] == str(recibidas_resp)
        and fila[3] == str(perdidas_resp)
        and sin_activa
    )
    return ok, (
        f"detener HTTP {codigo_det}; PG: {fila[0] if fila else 'sin fila'}, "
        f"recibidas resp/PG {recibidas_resp}/{fila[2] if len(fila) == 4 else '?'}; "
        f"detener enviado: {'sí' if detener_enviado else 'no'}"
    )


async def _f14() -> tuple[bool, str]:
    async with _simulador("normal"):
        await _conectado_tras()
        codigo, cuerpo, _ = await _post_pruebas(1, 60)
        pid = _id_prueba(cuerpo)
        try:
            codigo_1, _, _ = await http_a("POST", f"/pruebas/{pid}/detener")
            codigo_2, cuerpo_2, _ = await http_a("POST", f"/pruebas/{pid}/detener")
        finally:
            await detener_prueba(pid)
    ok = codigo == 201 and codigo_1 == 200 and codigo_2 == 409 and _codigo_error(cuerpo_2) == "prueba_no_activa"
    return ok, f"primer detener HTTP {codigo_1}; segundo HTTP {codigo_2}, código {_codigo_error(cuerpo_2)}"


async def _f15() -> tuple[bool, str]:
    async with _simulador("normal") as sim:
        await _conectado_tras()
        codigo, cuerpo, _ = await _post_pruebas(1, 3)
        pid = _id_prueba(cuerpo)
        try:
            await asyncio.sleep(4.5)
            activa = (await estado_a()).get("prueba_activa")
            estado_pg = await _estado_pg(pid)
            detener_enviado = any(c.get("tipo") == "detener" and c.get("prueba_id") == pid for c in sim.comandos)
        finally:
            await detener_prueba(pid)
    ok = codigo == 201 and activa is None and estado_pg == "completada" and detener_enviado
    return ok, f"sin prueba a 4.5 s: {'sí' if activa is None else 'no'}; PG: {estado_pg}; detener enviado: {'sí' if detener_enviado else 'no'}"


async def _f16() -> tuple[bool, str]:
    async with _simulador("normal") as sim:
        await _conectado_tras()
        codigo, cuerpo, _ = await http_a("POST", "/dispositivo/tarar")
        estado = await estado_a()
    cuerpo = cuerpo if isinstance(cuerpo, dict) else {}
    _ESTADO["origenes"].append((estado.get("dispositivo") or {}).get("origen"))
    dispositivo = estado.get("dispositivo") or {}
    tara = dispositivo.get("ultima_tara")
    vacio_ok = _vacio_valido(cuerpo.get("vacio_crudo")) and _lecturas_validas(cuerpo.get("lecturas"))
    ultimo = dispositivo.get("ultimo_vacio")
    ultimo_ok = ultimo == {"vacio_crudo": cuerpo.get("vacio_crudo"), "lecturas": cuerpo.get("lecturas")}
    comandos_tarar = [c for c in sim.comandos if c.get("tipo") == "tarar"]
    tara_enviada = bool(comandos_tarar)
    lecturas_cmd = all(_lecturas_validas(c.get("lecturas")) for c in comandos_tarar)
    ok = (
        codigo == 200
        and cuerpo.get("resultado") == "terminado"
        and vacio_ok
        and ultimo_ok
        and tara is not None
        and tara_enviada
        and lecturas_cmd
    )
    return ok, (
        f"tarar HTTP {codigo}; vacío C1..C4: {'sí' if vacio_ok else 'no'}; "
        f"lecturas: {cuerpo.get('lecturas')}; ultimo_vacio coincide: {'sí' if ultimo_ok else 'no'}; "
        f"ultima_tara en /estado: {'sí' if tara else 'no'}; tarar enviada con lecturas: {'sí' if tara_enviada and lecturas_cmd else 'no'}"
    )


async def _f17() -> tuple[bool, str]:
    origenes = _ESTADO["origenes"]
    ok = bool(origenes) and all(o == "simulado" for o in origenes)
    return ok, f"respuestas revisadas: {len(origenes)}; origen distinto de simulado: {sum(1 for o in origenes if o != 'simulado')}"


async def _f35() -> tuple[bool, str]:
    comandos = [c for sim in _ESTADO["sims"] for c in sim.comandos]
    sin_tipo_id = [c for c in comandos if not c.get("tipo") or c.get("id") is None]
    sin_pid = [
        c
        for c in comandos
        if c.get("tipo") in ("iniciar", "detener") and not es_uuid(str(c.get("prueba_id") or ""))
    ]
    tarar_sin_lecturas = [c for c in comandos if c.get("tipo") == "tarar" and not _lecturas_validas(c.get("lecturas"))]
    ok = bool(comandos) and not sin_tipo_id and not sin_pid and not tarar_sin_lecturas
    return ok, (
        f"{len(comandos)} comandos; sin tipo o id: {len(sin_tipo_id)}; "
        f"iniciar/detener sin prueba_id: {len(sin_pid)}; tarar sin lecturas: {len(tarar_sin_lecturas)}"
    )


def ejecutar(tabla: Tabla) -> None:
    """Registra en `tabla` las filas F01, F03..F17 y F35 (cada una con su escenario)."""
    _ESTADO["sims"].clear()
    _ESTADO["origenes"].clear()
    comprobar(tabla, "F01", "Tablas pruebas y schema_migraciones; migración rota falla nombrándola sin aplicar nada", "RF-28", lambda: asyncio.run(_f01()))
    comprobar(tabla, "F03", "Sin dispositivo: /estado sin dispositivo y sin prueba", "RF-14", lambda: asyncio.run(_f03()))
    comprobar(tabla, "F04", "POST /pruebas sin dispositivo: 409 dispositivo_no_conectado, sin registros nuevos", "RF-10", lambda: asyncio.run(_f04()))
    comprobar(tabla, "F05", "Conexión sin presentación: el dispositivo no aparece conectado", "RF-02", lambda: asyncio.run(_f05()))
    comprobar(tabla, "F06", "Versión de contrato 2.0: cierre 4001 con motivo y sin dispositivo", "RF-03", lambda: asyncio.run(_f06()))
    comprobar(tabla, "F07", "Presentación: /estado muestra firmware (simulador*), origen simulado, sin calibracion en el dispositivo y con ultimo_vacio", "RF-02, RF-29, RF-30", lambda: asyncio.run(_f07()))
    comprobar(tabla, "F08", "Validación de iniciar: cuerpos inválidos dan 422 y no crean registros", "RF-08", lambda: asyncio.run(_f08()))
    comprobar(tabla, "F09", "Iniciar válido: 201, UUID, menos de 1 s, comando iniciar y registro en PG con calibracion SIMULADO asignada por el backend", "RF-05, RF-08, RF-26, RF-27, RNF-02, RNF-03", lambda: asyncio.run(_f09()))
    comprobar(tabla, "F10", "Segundo iniciar: 409 prueba_activa con el id y sin registros nuevos", "RF-09", lambda: asyncio.run(_f10()))
    comprobar(tabla, "F11", "Tarar con prueba activa: 409 y el simulador no recibe tarar", "RF-15", lambda: asyncio.run(_f11()))
    comprobar(tabla, "F12", "Prueba de 10 s: frecuencia 9,5-10,5 Hz, contadores crecientes, /health y /estado menos de 1 s", "RF-14, RF-19, RF-20, RNF-01, RNF-06", lambda: asyncio.run(_f12()))
    comprobar(tabla, "F13", "Detener antes de tiempo: 200 detenida, comando detener, contadores fijos", "RF-12, RF-26, RNF-03", lambda: asyncio.run(_f13()))
    comprobar(tabla, "F14", "Detener sin prueba activa: 409 prueba_no_activa", "RF-12", lambda: asyncio.run(_f14()))
    comprobar(tabla, "F15", "Duración de 3 s sin detener: completada y detener enviado", "RF-13", lambda: asyncio.run(_f15()))
    comprobar(tabla, "F16", "Tarar sin prueba: 200 terminado con vacío crudo y lecturas, ultimo_vacio en /estado, comando con lecturas", "RF-15", lambda: asyncio.run(_f16()))
    comprobar(tabla, "F17", "Respuestas REST de iniciar, detener y estado con origen simulado", "RF-27", lambda: asyncio.run(_f17()))
    comprobar(tabla, "F35", "Comandos con tipo e id; iniciar y detener con prueba_id; tarar con lecturas", "RF-05", lambda: asyncio.run(_f35()))
