"""Grupo calibración de la verificación (spec 003; C01..C15). Todos los datos son SIMULADOS.

Filas C01..C14 del plan §4.1. La fila C15 (sin secretos, conteos y restauración) la registra el orquestador
`scripts/verificar_entorno.py` tras la limpieza (T33); este grupo solo acumula en `RESPUESTAS` el texto de
las respuestas para que C15 lo compruebe.

Antes de empezar, `_preparar_previo` guarda los conteos de `calibraciones`, `validaciones_rapidas` y `ceros`
y retira la calibración simulada vigente previa (motivo `verificacion`); el orquestador la restaura al final.
Cada fila abre su propio simulador (`Simulador`, SIMULADO) y, al terminar, abandona cualquier procedimiento
que haya quedado en curso.

C13 (retirar la vigente) se ejecuta **después** de C14: sin vigente, `POST /validaciones-rapidas` responde
`sin_calibracion_vigente` antes de comprobar `procedimiento_en_curso`, y C14 necesita la vigente.
"""

import asyncio
import contextlib
import json
import time
from datetime import datetime, timedelta

from calibrar_plataforma import (
    PESAS_SIMULADAS_KG,
    PESO_PERSONA_SIMULADO_KG,
    Cliente,
    ErrorProcedimiento,
    ejecutar_procedimiento,
    preparar_simulado,
)
from simulador_esp32 import SENS_SIM

from verificacion.nucleo import (
    ErrorVerificacion,
    Tabla,
    base_url,
    comprobar,
    con_simulador,
    conectado_a,
    es_uuid,
    esperar_a,
    estado_a,
    http,
    http_a,
    psql,
    psql_a,
)
from verificacion.nucleo import estado as estado_sincrono

# Textos de las respuestas recibidas (C15 comprueba que no contienen secretos).
RESPUESTAS: list[str] = []

# Estado compartido entre filas: ids de la calibración aceptada, de la rechazada, etc.
_ESTADO: dict = {}

# Conteos y ids previos a este grupo (los llena `_preparar_previo`).
_previo: dict = {}

# Pesas y persona SIMULADAS de todas las calibraciones del grupo.
PESAS = dict(PESAS_SIMULADAS_KG)
MASA_20LB = PESAS["20lb"]
# Cuerpo de POST /calibraciones con la sensibilidad SIMULADA del simulador.
CUERPO_CALIBRACION = {"sensibilidad_aprox": dict(SENS_SIM), "pesas": dict(PESAS)}


class _ClienteMedido(Cliente):
    """Cliente que anota la duración de cada petición (para C04) y guarda cada respuesta en `RESPUESTAS`."""

    def __init__(self, url: str):
        super().__init__(url)
        self.duraciones: list[tuple[str, float]] = []

    def peticion(self, metodo: str, ruta: str, cuerpo=None, timeout: float = 15):
        inicio = time.monotonic()
        codigo, respuesta = super().peticion(metodo, ruta, cuerpo, timeout)
        self.duraciones.append((ruta, time.monotonic() - inicio))
        _guardar(respuesta)
        return codigo, respuesta


def _guardar(cuerpo) -> None:
    """Acumula el texto de una respuesta para la comprobación de secretos (C15)."""
    RESPUESTAS.append(cuerpo if isinstance(cuerpo, str) else json.dumps(cuerpo, ensure_ascii=False, default=str))


def _codigo_error(cuerpo) -> str | None:
    if isinstance(cuerpo, dict) and isinstance(cuerpo.get("error"), dict):
        return cuerpo["error"].get("codigo")
    return None


def _preparar_previo() -> None:
    """Guarda conteos e ids previos y retira la calibración simulada vigente (motivo `verificacion`)."""
    _previo.clear()
    _previo["calibraciones"] = int(psql("SELECT count(*) FROM calibraciones"))
    _previo["validaciones"] = int(psql("SELECT count(*) FROM validaciones_rapidas"))
    _previo["ceros"] = int(psql("SELECT count(*) FROM ceros"))
    _previo["version_max"] = int(psql("SELECT coalesce(max(version), 0) FROM calibraciones"))
    vigente = _vigente_simulada_sync()
    _previo["vigente_id"] = vigente["id"] if vigente else None
    if vigente:
        codigo, cuerpo, _ = http("POST", f"/calibraciones/{vigente['id']}/retirar", {"motivo": "verificacion"})
        _guardar(cuerpo)
        if codigo != 200:
            raise ErrorVerificacion("no se pudo retirar la calibración simulada vigente previa")


def _vigente_simulada_sync() -> dict | None:
    cal = estado_sincrono().get("calibracion") or {}
    return (cal.get("vigente") or {}).get("simulado")


async def _vigente_simulada() -> dict | None:
    """Vigente simulada según GET /estado (None si no hay)."""
    cal = (await estado_a()).get("calibracion") or {}
    return (cal.get("vigente") or {}).get("simulado")


async def _post(ruta: str, cuerpo=None) -> tuple[int, dict]:
    codigo, respuesta, _ = await http_a("POST", ruta, cuerpo)
    _guardar(respuesta)
    return codigo, respuesta


async def _get(ruta: str) -> tuple[int, dict]:
    codigo, respuesta, _ = await http_a("GET", ruta)
    _guardar(respuesta)
    return codigo, respuesta


async def _detalle(cal_id: str, crudos: bool = False) -> dict:
    """Ficha de una calibración (`GET /calibraciones/{id}`); vacía si no responde 200."""
    ruta = f"/calibraciones/{cal_id}" + ("?incluir_crudos=true" if crudos else "")
    codigo, cuerpo = await _get(ruta)
    return cuerpo.get("calibracion", {}) if codigo == 200 else {}


async def _consulta(tabla: str, columnas: str, id_: str | None) -> list[str]:
    """Lee columnas de `pruebas`, `calibraciones` o `ceros`. El UUID se valida antes de interpolarlo."""
    if tabla not in ("pruebas", "calibraciones", "ceros") or not es_uuid(id_ or ""):
        raise ErrorVerificacion("consulta SQL no válida")
    fila = await psql_a(f"SELECT {columnas} FROM {tabla} WHERE id='{id_}'")
    return fila.split("|") if fila else []


async def _estado_prueba(pid: str) -> str:
    fila = await _consulta("pruebas", "estado", pid)
    return fila[0] if fila else ""


async def _estado_calibracion(cal_id: str) -> str:
    fila = await _consulta("calibraciones", "estado", cal_id)
    return fila[0] if fila else ""


async def _prueba_terminada(pid: str) -> bool:
    return await _estado_prueba(pid) not in ("", "activa")


async def _no_conectado() -> bool:
    return not await conectado_a()


@contextlib.asynccontextmanager
async def _sim():
    """Simulador SIMULADO conectado. Espera a que el backend suelte la conexión anterior (máx. 5 s)."""
    await esperar_a(_no_conectado, 5)
    async with con_simulador("normal") as sim:
        yield sim


async def _abandonar_en_curso() -> None:
    """Abandona el procedimiento que siga en curso (se usa al terminar cada fila)."""
    with contextlib.suppress(Exception):
        en_curso = ((await estado_a()).get("calibracion") or {}).get("en_curso")
        if en_curso and es_uuid(en_curso["id"]):
            ruta = "/calibraciones" if en_curso["tipo"] == "calibracion" else "/validaciones-rapidas"
            await _post(f"{ruta}/{en_curso['id']}/abandonar")


def _con_limpieza(fila):
    """Envuelve una fila para abandonar, al final, cualquier procedimiento que quede en curso."""

    async def envuelta() -> tuple[bool, str]:
        try:
            return await fila()
        finally:
            await _abandonar_en_curso()

    return envuelta


async def _iniciar_calibracion(cliente: _ClienteMedido) -> tuple[int, dict]:
    codigo, cuerpo = await asyncio.to_thread(cliente.peticion, "POST", "/calibraciones", CUERPO_CALIBRACION)
    _guardar(cuerpo)
    return codigo, cuerpo


async def _avanzar(cliente: _ClienteMedido, pid: str, sim, proc: dict, paso_id: str) -> tuple[dict, dict]:
    """Prepara el simulador y captura `paso_id`, que debe ser el siguiente del procedimiento.

    Devuelve (captura, procedimiento) de la respuesta. Un paso distinto del esperado es un error de la verificación.
    """
    paso = proc["siguiente_paso"]
    if paso is None or paso["id"] != paso_id:
        esperado = None if paso is None else paso["id"]
        raise ErrorVerificacion(f"se esperaba {paso_id} y el backend espera {esperado}")
    preparar_simulado(sim, paso, PESAS, PESO_PERSONA_SIMULADO_KG)
    codigo, cuerpo = await asyncio.to_thread(
        cliente.peticion, "POST", f"/calibraciones/{pid}/capturas", {"paso": paso_id}
    )
    if codigo != 200:
        raise ErrorVerificacion(f"captura de {paso_id} devolvió {codigo}")
    return cuerpo["captura"], cuerpo["procedimiento"]


async def _calibracion_completa(sim, cliente: _ClienteMedido, cambio: tuple[str, dict] | None = None) -> dict:
    """Ejecuta una calibración completa con el simulador. `cambio` = (paso, cambios de mecánica) aplicado antes de ese paso."""
    hecho = {"valor": False}

    def preparar(paso: dict) -> None:
        if cambio and paso["id"] == cambio[0] and not hecho["valor"]:
            sim.cambiar_mecanica(**cambio[1])
            hecho["valor"] = True
        if cambio and hecho["valor"] and paso["id"] == "P:vacio_ant":
            # La mecánica se restaura antes de la persona: lo que se evalúa es el cambio entre malla y
            # validación (criterios de RF-20), no la estabilidad de la persona con una celda alterada.
            sim.cambiar_mecanica(**{campo: dict.fromkeys(valores, 1.0) for campo, valores in cambio[1].items()})
        preparar_simulado(sim, paso, PESAS, PESO_PERSONA_SIMULADO_KG)

    try:
        return await ejecutar_procedimiento(
            cliente,
            "calibracion",
            preparar=preparar,
            confirmar=lambda paso: None,
            peso_persona_kg=PESO_PERSONA_SIMULADO_KG,
            intentos_maximos=3,
            **CUERPO_CALIBRACION,
        )
    except ErrorProcedimiento as ex:
        # El mensaje viene del procedimiento o del backend (código de error), nunca de .env ni de Docker
        raise ErrorVerificacion(f"procedimiento: {ex}") from ex


async def _validacion(sim, cliente: _ClienteMedido) -> dict:
    return await ejecutar_procedimiento(
        cliente,
        "validacion_rapida",
        preparar=lambda paso: preparar_simulado(sim, paso, PESAS, PESO_PERSONA_SIMULADO_KG),
        confirmar=lambda paso: None,
        intentos_maximos=3,
    )


# ---------------------------------------------------------------------------
# Filas
# ---------------------------------------------------------------------------


async def _c01() -> tuple[bool, str]:
    tablas = await psql_a(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' "
        "AND table_name IN ('ceros','calibraciones','validaciones_rapidas')"
    )
    columnas = await psql_a(
        "SELECT count(*) FROM information_schema.columns WHERE table_name='pruebas' "
        "AND column_name IN ('calibracion_id','cero_id','cero_usado','vacio_posterior_id')"
    )
    ok = tablas == "3" and columnas == "4"
    return ok, f"tablas nuevas: {tablas}/3; columnas nuevas en pruebas: {columnas}/4 (la 0001 la cubre F01)"


async def _c02() -> tuple[bool, str]:
    async with _sim():
        codigo, cuerpo = await _post("/dispositivo/tarar")
    cero_id = cuerpo.get("cero_id")
    fila = await _consulta("ceros", "origen||'|'||fuente||'|'||lecturas||'|'||(SELECT count(*) FROM jsonb_object_keys(valores))", cero_id)
    _, estado = await _get("/estado")
    cero_estado = (estado.get("cero") or {}).get("simulado") or {}
    ok = codigo == 200 and es_uuid(cero_id or "") and fila == ["simulado", "tara", "30", "4"] and cero_estado.get("id") == cero_id
    return ok, f"tarar {codigo}; cero_id: {'sí' if es_uuid(cero_id or '') else 'no'}; fila: {'|'.join(fila)}; /estado coincide: {'sí' if cero_estado.get('id') == cero_id else 'no'}"


async def _c03() -> tuple[bool, str]:
    vigente = await _vigente_simulada()
    pid = None
    async with _sim():
        codigo, cuerpo = await _post("/pruebas", {"condicion": 1, "duracion_s": 3})
        prueba = cuerpo.get("prueba", {}) if isinstance(cuerpo, dict) else {}
        pid = prueba.get("id")
        if es_uuid(pid or ""):
            await esperar_a(lambda: _prueba_terminada(pid), 8)
    ok = vigente is None and codigo == 201 and prueba.get("calibracion") == "SIMULADO" and prueba.get("calibracion_id") is None
    return ok, f"sin vigente: {'sí' if vigente is None else 'no'}; POST /pruebas {codigo}; calibracion: {prueba.get('calibracion')}; calibracion_id nulo: {'sí' if prueba.get('calibracion_id') is None else 'no'}"


async def _c04() -> tuple[bool, str]:
    cliente = _ClienteMedido(base_url())
    async with _sim() as sim:
        resultado = await _calibracion_completa(sim, cliente)
    cal_id = resultado.get("id")
    _ESTADO["cal_id"] = cal_id
    cal = await _detalle(cal_id) if es_uuid(cal_id or "") else {}
    vigente = await _vigente_simulada()
    filas = await psql_a("SELECT count(*) FROM calibraciones WHERE origen='simulado' AND vigente")
    ultima_captura = [s for ruta, s in cliente.duraciones if ruta.endswith("/capturas")][-1:]
    medido_ajuste = round(ultima_captura[0] - 4.0, 2) if ultima_captura else None
    duracion = cal.get("duracion_ajuste_s")
    ok = (
        resultado.get("estado") == "aceptada"
        and vigente is not None
        and vigente.get("id") == cal_id
        and cal.get("vigente") is True
        and cal.get("version", 0) > _previo["version_max"]
        and cal.get("metricas") is not None
        and cal.get("criterios_fallidos") == []
        and duracion is not None
        and duracion < 10
        and filas == "1"
    )
    return ok, (
        f"estado {resultado.get('estado')}; vigente: {'sí' if vigente and vigente.get('id') == cal_id else 'no'}; "
        f"versión {cal.get('version')} (previa máx. {_previo['version_max']}); duración ajuste {duracion} s "
        f"(medida en la última captura: {medido_ajuste} s); vigentes simuladas: {filas}"
    )


async def _c05() -> tuple[bool, str]:
    cal = await _detalle(_ESTADO["cal_id"], crudos=True)
    capturas = cal.get("capturas", [])
    lecturas_ok = all(
        len(c.get("muestras", {})) == 4 and all(30 <= len(v) <= 50 for v in c["muestras"].values()) for c in capturas
    )
    masas_ok = all(c["masa_verificada_kg"] == PESAS[c["pesa"]] for c in capturas if c.get("pesa"))
    persona = cal.get("persona") or {}
    sin_identidad = not any(clave in persona for clave in ("id", "nombre", "paciente", "persona_id", "identidad"))
    persona_ok = persona.get("peso_referencia_kg") == PESO_PERSONA_SIMULADO_KG and persona.get("incertidumbre_kg") == 0.1
    ok = len(capturas) == 45 and lecturas_ok and masas_ok and sin_identidad and persona_ok
    return ok, (
        f"capturas {len(capturas)} (esperadas 45); lecturas por celda 30-50: {'sí' if lecturas_ok else 'no'}; "
        f"masa verificada = enviada: {'sí' if masas_ok else 'no'}; persona sin identidad: {'sí' if sin_identidad else 'no'}"
    )


async def _c06() -> tuple[bool, str]:
    cal_id = _ESTADO["cal_id"]
    antes = await _detalle(cal_id)
    await _get("/calibraciones")
    await _get("/estado")
    despues = await _detalle(cal_id)
    crudos_1 = await _detalle(cal_id, crudos=True)
    crudos_2 = await _detalle(cal_id, crudos=True)
    ok = json.dumps(antes, sort_keys=True) == json.dumps(despues, sort_keys=True) and crudos_1 == crudos_2
    return ok, f"detalle antes y después idéntico: {'sí' if json.dumps(antes, sort_keys=True) == json.dumps(despues, sort_keys=True) else 'no'}; crudos idénticos: {'sí' if crudos_1 == crudos_2 else 'no'}"


async def _c07() -> tuple[bool, str]:
    vigente = await _vigente_simulada()
    async with _sim():
        _, tara = await _post("/dispositivo/tarar")
        cero_tara = tara.get("cero_id")
        codigo, cuerpo = await _post("/pruebas", {"condicion": 1, "duracion_s": 3})
        pid = (cuerpo.get("prueba") or {}).get("id")
        await esperar_a(lambda: _prueba_terminada(pid), 8)
        fila = await _consulta("pruebas", "calibracion_id, cero_id, cero_usado", pid)
        ok_inicio = codigo == 201 and vigente is not None and fila == [vigente["id"], cero_tara, "anterior"]
        cod_vacio, vacio = await _post(f"/pruebas/{pid}/vacio")
        prueba_vacio = vacio.get("prueba", {})
        fila_v = await _consulta("pruebas", "cero_usado, vacio_posterior_id", pid)
        ok_vacio = (
            cod_vacio == 200
            and prueba_vacio.get("cero_usado") == "promedio"
            and fila_v[0] == "promedio"
            and es_uuid(fila_v[1] if len(fila_v) > 1 else "")
            and fila_v[1] == vacio.get("cero_id")
        )
    ok = ok_inicio and ok_vacio
    return ok, (
        f"prueba: calibracion_id = vigente {'sí' if ok_inicio else 'no'}; cero_id = tara y cero_usado anterior; "
        f"POST vacio {cod_vacio} con cero_usado promedio y vacio_posterior_id: {'sí' if ok_vacio else 'no'}"
    )


async def _c08() -> tuple[bool, str]:
    cliente = _ClienteMedido(base_url())
    async with _sim() as sim:
        _codigo, cuerpo = await _iniciar_calibracion(cliente)
        pid = cuerpo["procedimiento"]["id"]
        proc = cuerpo["procedimiento"]
        _cap, proc = await _avanzar(cliente, pid, sim, proc, "A1:vacio_ant")
        # Deriva SIMULADA tras el vacío anterior: desplaza el cero ≥ 0,4 kg (límite 0,3 kg, D-015) con una pendiente
        # que mantiene la dispersión de cada captura por debajo de 0,05 kg.
        sim.configurar(deriva_cuentas_por_s={"C1": 700.0})
        _cap, proc = await _avanzar(cliente, pid, sim, proc, "A1:carga")
        cap_rechazo, proc = await _avanzar(cliente, pid, sim, proc, "A1:vacio_post")
        rechazo_ok = not cap_rechazo["valida"] and "deriva_excesiva" in cap_rechazo["motivos"]
        repite_ok = proc["siguiente_paso"] is not None and proc["siguiente_paso"]["id"] == "A1:vacio_ant"
        sim.configurar(deriva_cuentas_por_s={"C1": 0.0})
        for paso in ("A1:vacio_ant", "A1:carga", "A1:vacio_post"):
            _cap, proc = await _avanzar(cliente, pid, sim, proc, paso)
        sim.configurar(ruido_cuentas=2000.0)
        cap_ruido, proc = await _avanzar(cliente, pid, sim, proc, "A2:vacio_ant")
        ruido_ok = not cap_ruido["valida"] and "dispersion_excesiva" in cap_ruido["motivos"]
        codigo_ab, ab = await _post(f"/calibraciones/{pid}/abandonar", {"motivo": "verificacion C08"})
    estado_ab = (ab.get("calibracion") or {}).get("estado")
    ok = rechazo_ok and repite_ok and ruido_ok and codigo_ab == 200 and estado_ab == "incompleta"
    return ok, (
        f"deriva: rechazo {'sí' if rechazo_ok else 'no'} (motivos {cap_rechazo['motivos']}), repite desde vacio_ant: "
        f"{'sí' if repite_ok else 'no'}, repetido válido: sí; ruido: {'sí' if ruido_ok else 'no'}; "
        f"abandono {codigo_ab} estado {estado_ab}"
    )


async def _c09() -> tuple[bool, str]:
    cliente = _ClienteMedido(base_url())
    async with _sim() as sim:
        codigo, cuerpo = await _iniciar_calibracion(cliente)
        pid = cuerpo["procedimiento"]["id"]
        proc = cuerpo["procedimiento"]
        _, proc = await _avanzar(cliente, pid, sim, proc, "A1:vacio_ant")
        _, proc = await _avanzar(cliente, pid, sim, proc, "A1:carga")
    # Al salir del bloque el simulador se cierra a mitad de la calibración.
    incompleta = await esperar_a(lambda: _calibracion_incompleta(pid), 10)
    vigente = await _vigente_simulada()
    vigente_igual = vigente is not None and vigente.get("id") == _ESTADO["cal_id"]
    codigo_cap, cuerpo_cap = await _post(f"/calibraciones/{pid}/capturas", {"paso": "A1:vacio_post"})
    error = _codigo_error(cuerpo_cap)
    ok = codigo == 201 and incompleta and vigente_igual and codigo_cap == 409 and error == "procedimiento_no_activo"
    return ok, (
        f"estado incompleta: {'sí' if incompleta else 'no'}; vigente igual: {'sí' if vigente_igual else 'no'}; "
        f"capturar tras cerrar: {codigo_cap} {error}"
    )


async def _calibracion_incompleta(cal_id: str) -> bool:
    return await _estado_calibracion(cal_id) == "incompleta"


async def _c10() -> tuple[bool, str]:
    cliente = _ClienteMedido(base_url())
    async with _sim() as sim:
        resultado = await _calibracion_completa(sim, cliente, cambio=("V1:vacio_ant", {"factor_celda": {"C1": 1.25}}))
    cal_id = resultado.get("id")
    _ESTADO["rechazada_id"] = cal_id
    vigente = await _vigente_simulada()
    cal = await _detalle(cal_id) if es_uuid(cal_id or "") else {}
    ok = (
        resultado.get("estado") == "rechazada"
        and bool(resultado.get("criterios_fallidos"))
        and cal.get("vigente") is False
        and vigente is not None
        and vigente.get("id") == _ESTADO["cal_id"]
    )
    return ok, (
        f"estado {resultado.get('estado')}; criterios fallidos: {len(resultado.get('criterios_fallidos') or [])}; "
        f"vigente no es la rechazada: {'sí' if vigente and vigente.get('id') == _ESTADO['cal_id'] else 'no'}"
    )


async def _c11() -> tuple[bool, str]:
    cliente = _ClienteMedido(base_url())
    async with _sim() as sim:
        inicio = time.monotonic()
        val = await _validacion(sim, cliente)
        duracion = time.monotonic() - inicio
    vigente = await _vigente_simulada()
    hasta_ok = False
    if val.get("valida_hasta") and val.get("terminada_en"):
        diferencia = _iso(val["valida_hasta"]) - _iso(val["terminada_en"])
        hasta_ok = abs(diferencia - timedelta(hours=12)) < timedelta(seconds=1)
    rapida = (vigente or {}).get("validacion_rapida") or {}
    ok = (
        val.get("resultado") == "pasa"
        and hasta_ok
        and duracion <= 300
        and rapida.get("resultado") == "pasa"
        and rapida.get("id") == val.get("id")
    )
    return ok, (
        f"resultado {val.get('resultado')}; valida_hasta ≈ +12 h: {'sí' if hasta_ok else 'no'}; "
        f"duración {duracion:.0f} s (máx. 300); /estado la muestra: {'sí' if rapida.get('id') == val.get('id') else 'no'}"
    )


def _iso(texto: str) -> datetime:
    return datetime.fromisoformat(texto)


async def _c12() -> tuple[bool, str]:
    cliente = _ClienteMedido(base_url())
    async with _sim() as sim:
        sim.cambiar_mecanica(factor_celda={"C1": 1.25})
        falla = await _validacion(sim, cliente)
        en_duda_tras_falla = (await _detalle(_ESTADO["cal_id"])).get("en_duda") is True
        sim.cambiar_mecanica(factor_celda={"C1": 1.0})
        pasa = await _validacion(sim, cliente)
        en_duda_tras_pasa = (await _detalle(_ESTADO["cal_id"])).get("en_duda") is True
    ok = falla.get("resultado") == "falla" and en_duda_tras_falla and pasa.get("resultado") == "pasa" and not en_duda_tras_pasa
    return ok, (
        f"con factor 1,25: {falla.get('resultado')} y en_duda {'sí' if en_duda_tras_falla else 'no'}; "
        f"tras restaurar: {pasa.get('resultado')} y en_duda {'sí' if en_duda_tras_pasa else 'no'}"
    )


async def _c13() -> tuple[bool, str]:
    motivo = "verificacion: retirada de prueba (C13)"
    codigo, _cuerpo = await _post(f"/calibraciones/{_ESTADO['cal_id']}/retirar", {"motivo": motivo})
    vigente = await _vigente_simulada()
    cal = await _detalle(_ESTADO["cal_id"])
    ok = (
        codigo == 200
        and vigente is None
        and cal.get("vigente") is False
        and bool(cal.get("retirada_en"))
        and cal.get("motivo_retirada") == motivo
    )
    return ok, f"retirar {codigo}; sin vigente simulada: {'sí' if vigente is None else 'no'}; motivo en el detalle: {'sí' if cal.get('motivo_retirada') == motivo else 'no'}"


async def _c14() -> tuple[bool, str]:
    cliente = _ClienteMedido(base_url())
    async with _sim():
        codigo, cuerpo = await _iniciar_calibracion(cliente)
        pid = cuerpo["procedimiento"]["id"]
        try:
            cod_pr, cuerpo_pr = await _post("/pruebas", {"condicion": 1, "duracion_s": 3})
            cod_ta, cuerpo_ta = await _post("/dispositivo/tarar")
            cod_va, cuerpo_va = await _post("/validaciones-rapidas")
        finally:
            await _post(f"/calibraciones/{pid}/abandonar", {"motivo": "verificacion C14"})
    codigos = [
        (cod_pr, _codigo_error(cuerpo_pr)),
        (cod_ta, _codigo_error(cuerpo_ta)),
        (cod_va, _codigo_error(cuerpo_va)),
    ]
    ok = codigo == 201 and all(c == 409 and e == "procedimiento_en_curso" for c, e in codigos)
    return ok, "; ".join(f"{c} {e}" for c, e in codigos)


# ---------------------------------------------------------------------------
# Registro de filas
# ---------------------------------------------------------------------------


def _ganchear(ganchos: dict | None, id_: str, tabla: Tabla) -> None:
    """Llama al gancho de `id_` si existe. Los ganchos permiten que otros grupos corran con la calibración
    simulada en el estado que necesitan (por ejemplo, el grupo stream tras C03 y tras C12)."""
    gancho = (ganchos or {}).get(id_)
    if gancho is not None:
        gancho(tabla)


def ejecutar(tabla: Tabla, ganchos: dict | None = None) -> None:
    """Registra en `tabla` las filas C01..C14 (C13 al final, ver el docstring del módulo).

    `ganchos` (opcional) mapea un id de fila (`"C03"`, `"C12"`) a una función `fn(tabla)` que registra filas
    adicionales justo después de esa fila: sin calibración vigente tras C03 y con la vigente simulada tras C12.
    """
    RESPUESTAS.clear()
    _ESTADO.clear()
    try:
        _preparar_previo()
    except Exception as ex:  # noqa: BLE001 - sin el estado previo no se puede verificar; se registra la falla
        tabla.registrar("C01", "Preparación del grupo calibración", "RF-23", False, f"preparación previa falló: {type(ex).__name__}")
        return

    comprobar(tabla, "C01", "Tablas ceros, calibraciones y validaciones_rapidas y columnas nuevas de pruebas", "RF-23", lambda: asyncio.run(_c01()))
    comprobar(tabla, "C02", "tarar registra un cero (4 valores, lecturas, origen simulado, fuente tara) y /estado lo muestra", "RF-02", lambda: asyncio.run(_con_limpieza(_c02)()))
    comprobar(tabla, "C03", "Sin calibración simulada vigente, la prueba se inicia con calibracion SIMULADO y calibracion_id nulo", "RF-03", lambda: asyncio.run(_con_limpieza(_c03)()))
    _ganchear(ganchos, "C03", tabla)
    comprobar(tabla, "C04", "Calibración completa con el simulador: aceptada, vigente, versión mayor, métricas, ajuste < 10 s y una sola vigente", "RF-05, RF-09..RF-14, RF-16..RF-20, RF-24, RNF-02, RNF-05", lambda: asyncio.run(_con_limpieza(_c04)()))
    comprobar(tabla, "C05", "Ficha con 45 capturas, crudos de 30-50 lecturas por celda, masa verificada y persona sin identidad", "RF-11, RF-13, RF-14, RF-21, RF-23, RNF-07", lambda: asyncio.run(_con_limpieza(_c05)()))
    comprobar(tabla, "C06", "Inmutabilidad: el detalle no cambia tras consultar y los crudos son idénticos", "RF-01, RF-23", lambda: asyncio.run(_con_limpieza(_c06)()))
    comprobar(tabla, "C07", "Prueba tras tarar: calibracion_id vigente, cero_id de la tara y cero_usado anterior; vacío posterior con promedio", "RF-03, RF-04, RF-28", lambda: asyncio.run(_con_limpieza(_c07)()))
    comprobar(tabla, "C08", "Captura rechazada por deriva (se repite el paso) y por ruido (dispersion_excesiva); abandono", "RF-12, RF-34", lambda: asyncio.run(_con_limpieza(_c08)()))
    comprobar(tabla, "C09", "Cierre del simulador a mitad: incompleta, vigente sin cambios y captura posterior 409 procedimiento_no_activo", "RF-15, RF-22, RNF-05", lambda: asyncio.run(_con_limpieza(_c09)()))
    comprobar(tabla, "C10", "Cambio de mecánica entre malla y validación: rechazada con criterios y la vigente anterior sigue", "RF-20, RF-22, RF-34", lambda: asyncio.run(_con_limpieza(_c10)()))
    comprobar(tabla, "C11", "Validación rápida con mecánica correcta: pasa, valida_hasta ≈ 12 h, menos de 5 min y visible en /estado", "RF-29..RF-31, RNF-05", lambda: asyncio.run(_con_limpieza(_c11)()))
    comprobar(tabla, "C12", "Validación con factor 1,25: falla y en duda; restaurada, pasa y limpia la duda", "RF-30, RF-31", lambda: asyncio.run(_con_limpieza(_c12)()))
    _ganchear(ganchos, "C12", tabla)
    comprobar(tabla, "C14", "Con calibración en curso: POST /pruebas, tarar y POST /validaciones-rapidas dan 409 procedimiento_en_curso", "spec §7", lambda: asyncio.run(_con_limpieza(_c14)()))
    comprobar(tabla, "C13", "Retirar la vigente con motivo: sin vigente simulada y motivo y fecha en el detalle", "RF-25, RF-26", lambda: asyncio.run(_con_limpieza(_c13)()))
