"""Grupo stream de la verificación (spec 005; S01..S09). Todos los datos son SIMULADOS.

Se ejecuta dentro del grupo de calibración mediante ganchos (`grupo_calibracion.ejecutar(tabla, ganchos=...)`):
`filas_sin_calibracion` tras C03 (sin calibración simulada vigente) y `filas_con_calibracion` tras C12 (con la
calibración SIMULADA vigente). Cada fila abre su propio simulador, usa un cliente de `/ws/stream` y detiene su
prueba al terminar. Los mensajes recibidos se guardan en `TEXTOS` para la comprobación de secretos (S09).
"""

import asyncio
import contextlib
import itertools
import json
import math
import time

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from verificacion.nucleo import (
    ErrorVerificacion,
    Tabla,
    base_url,
    comprobar,
    con_simulador,
    conectado_a,
    contiene_secreto,
    detener_prueba,
    es_uuid,
    esperar_a,
    http_a,
    psql_a,
)

# Masa y posición de la persona SIMULADA (SIMULADO) y tolerancias de la comprobación de contenido.
MASA_PERSONA_KG = 70.0
CENTRO_MM = (10.0, -5.0)
TOLERANCIA_COP_MM = 15.0 + 8.0
TOLERANCIA_PESO = 0.02
# Muestras que se omiten, si hace falta, por estabilización al colocar la persona (documentado en el detalle).
MUESTRAS_ESTABILIZACION = 3
# Celdas esperadas en los campos `crudo` y `neto`.
CELDAS = ("C1", "C2", "C3", "C4")

# Textos recibidos de /ws/stream en el grupo (S09). Se vacía al empezar el grupo sin calibración.
TEXTOS: list[str] = []


def url_stream() -> str:
    """URL de `/ws/stream` (contrato ws-stream v1)."""
    return base_url().replace("http://", "ws://") + "/ws/stream"


class ClienteStream:
    """Cliente de `/ws/stream`: guarda cada mensaje JSON con su instante de recepción (`time.monotonic()`)."""

    def __init__(self, ws):
        self.ws = ws
        self.mensajes: list[dict] = []
        self.instantes: list[float] = []

    def _guardar(self, trama) -> None:
        if isinstance(trama, str):
            TEXTOS.append(trama)
        try:
            mensaje = json.loads(trama)
        except (TypeError, ValueError):
            return
        if isinstance(mensaje, dict) and isinstance(mensaje.get("tipo"), str):
            self.mensajes.append(mensaje)
            self.instantes.append(time.monotonic())

    async def leer_hasta(self, predicado, timeout: float) -> bool:
        """Lee mensajes hasta que `predicado(lista de mensajes)` sea verdadero o pasen `timeout` segundos."""
        limite = time.monotonic() + timeout
        while not predicado(self.mensajes):
            restante = limite - time.monotonic()
            if restante <= 0:
                return False
            try:
                trama = await asyncio.wait_for(self.ws.recv(), restante)
            except (TimeoutError, ConnectionClosed):
                return predicado(self.mensajes)
            self._guardar(trama)
        return True

    def de_tipo(self, tipo: str) -> list[dict]:
        return [m for m in self.mensajes if m["tipo"] == tipo]

    def seqs(self) -> list[int]:
        return [m["seq"] for m in self.de_tipo("muestra")]


@contextlib.asynccontextmanager
async def abrir_stream(max_queue: int = 16, ping_interval: float | None = 20):
    """Conecta un `ClienteStream` a `/ws/stream`. `max_queue` y `ping_interval` se usan en el cliente que no lee."""
    async with connect(url_stream(), max_queue=max_queue, ping_interval=ping_interval) as ws:
        yield ClienteStream(ws)


def _con_tipo(tipo: str):
    """Predicado: la lista de mensajes contiene al menos uno de ese `tipo`."""
    return lambda mensajes: any(m["tipo"] == tipo for m in mensajes)


def _id_anidado(cuerpo, clave: str) -> str | None:
    """UUID del objeto `cuerpo[clave]` (p. ej. `prueba` o `procedimiento`), o None si no es válido."""
    objeto = cuerpo.get(clave) if isinstance(cuerpo, dict) else None
    pid = objeto.get("id") if isinstance(objeto, dict) else None
    return pid if es_uuid(pid or "") else None


async def _no_conectado() -> bool:
    return not await conectado_a()


async def _esperar_conectado() -> None:
    if not await esperar_a(conectado_a, 5):
        raise ErrorVerificacion("el simulador no se conectó al backend")


async def _iniciar(condicion: int, duracion_s: float) -> tuple[int, str | None]:
    codigo, cuerpo, _ = await http_a("POST", "/pruebas", {"condicion": condicion, "duracion_s": duracion_s})
    return codigo, _id_anidado(cuerpo, "prueba")


async def _detener(pid: str | None) -> None:
    await detener_prueba(pid)


async def _leer_durante(cliente: ClienteStream, segundos: float) -> None:
    await cliente.leer_hasta(lambda _mensajes: False, segundos)


async def _cero_y_persona(sim, kg: float = MASA_PERSONA_KG) -> None:
    """Plataforma vacía, tarar (cero reciente) y persona SIMULADA de `kg` kg."""
    sim.quitar_pesa()
    codigo, _, _ = await http_a("POST", "/dispositivo/tarar")
    if codigo != 200:
        raise ErrorVerificacion(f"tarar devolvió {codigo}")
    sim.colocar_persona(kg)


async def _terminada_pg(pid: str) -> bool:
    """Indica si la prueba `pid` ya no está activa en PostgreSQL."""
    if not es_uuid(pid):
        raise ErrorVerificacion("prueba sin UUID válido")
    estado = await psql_a(f"SELECT estado FROM pruebas WHERE id='{pid}'")
    return estado not in ("", "activa")


async def _contadores_pg(pid: str) -> dict:
    """Contadores de la prueba `pid` en PostgreSQL (columnas planas de la tabla `pruebas`)."""
    if not es_uuid(pid):
        raise ErrorVerificacion("prueba sin UUID válido")
    claves = ("validas", "perdidas", "frecuencia_hz")
    fila = (await psql_a(f"SELECT {','.join(claves)} FROM pruebas WHERE id='{pid}'")).split("|")
    return dict(zip(claves, fila)) if len(fila) == len(claves) else {}


def _decimal_ok(valor, decimales: int) -> bool:
    return isinstance(valor, float) and round(valor, decimales) == valor


def _numero(valor) -> bool:
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def _en_rango_persona(muestras: list[dict]) -> bool:
    """Peso dentro del 2 % de 70 kg y COP dentro de la tolerancia de (10, -5) mm, con cop_estado ok."""
    for m in muestras:
        if not _numero(m.get("peso_kg")) or abs(m["peso_kg"] - MASA_PERSONA_KG) > TOLERANCIA_PESO * MASA_PERSONA_KG:
            return False
        if not _numero(m.get("cop_x_mm")) or not _numero(m.get("cop_y_mm")):
            return False
        if abs(m["cop_x_mm"] - CENTRO_MM[0]) > TOLERANCIA_COP_MM or abs(m["cop_y_mm"] - CENTRO_MM[1]) > TOLERANCIA_COP_MM:
            return False
        if m.get("cop_estado") != "ok":
            return False
    return True


def _p95(valores: list[float]) -> float:
    ordenados = sorted(valores)
    return ordenados[max(0, math.ceil(0.95 * len(ordenados)) - 1)]


# ---------------------------------------------------------------------------
# Filas sin calibración (tras C03)
# ---------------------------------------------------------------------------


async def _s01() -> tuple[bool, str]:
    await esperar_a(_no_conectado, 5)
    async with abrir_stream() as cliente:
        await cliente.leer_hasta(lambda ms: len(ms) >= 1, 5)
        primero = cliente.mensajes[0] if cliente.mensajes else {}
        estado_inicial = (
            primero.get("tipo") == "estado"
            and primero.get("contrato") == "1.0"
            and (primero.get("dispositivo") or {}).get("conectado") is False
        )
        async with con_simulador("normal"):
            await _esperar_conectado()
            await cliente.leer_hasta(_con_tipo("dispositivo"), 5)
            dispositivos = cliente.de_tipo("dispositivo")
            conecta_simulado = bool(dispositivos) and dispositivos[-1].get("conectado") is True and dispositivos[-1].get("origen") == "simulado"
            await cliente.ws.send("basura")
            pid = None
            try:
                codigo, pid = await _iniciar(1, 3)
                sigue_recibiendo = await cliente.leer_hasta(_con_tipo("prueba_iniciada"), 5)
            finally:
                await _detener(pid)
    ok = estado_inicial and conecta_simulado and codigo == 201 and sigue_recibiendo
    return ok, (
        f"primer mensaje estado con contrato 1.0 y sin dispositivo: {'sí' if estado_inicial else 'NO'}; "
        f"dispositivo simulado al conectar: {'sí' if conecta_simulado else 'NO'}; "
        f"tras enviar texto basura sigue recibiendo (prueba {codigo}): {'sí' if sigue_recibiendo else 'NO'}"
    )


async def _s02() -> tuple[bool, str]:
    async with con_simulador("normal") as sim:
        await _esperar_conectado()
        sim.quitar_pesa()
        codigo_tara, _, _ = await http_a("POST", "/dispositivo/tarar")
        async with abrir_stream() as cliente:
            codigo, pid = await _iniciar(1, 3)
            try:
                terminada = await cliente.leer_hasta(_con_tipo("prueba_terminada"), 10)
            finally:
                await _detener(pid)
    iniciadas = cliente.de_tipo("prueba_iniciada")
    inicio = iniciadas[0] if iniciadas else {}
    muestras = cliente.de_tipo("muestra")
    sin_peso_cop = all(
        m.get("peso_kg") is None and m.get("cop_x_mm") is None and m.get("cop_y_mm") is None and m.get("cop_estado") == "sin_calibracion"
        for m in muestras
    )
    crudos = all(
        isinstance(m.get("crudo"), dict) and set(m["crudo"]) == set(CELDAS) and all(type(v) is int for v in m["crudo"].values())
        for m in muestras
    )
    netos = all(
        isinstance(m.get("neto"), dict) and set(m["neto"]) == set(CELDAS) and all(_numero(v) for v in m["neto"].values())
        for m in muestras
    )
    terminada_ok = bool(cliente.de_tipo("prueba_terminada")) and cliente.de_tipo("prueba_terminada")[-1].get("estado") == "completada"
    ok = (
        codigo_tara == 200
        and codigo == 201
        and inicio.get("conversion") == "sin_calibracion"
        and inicio.get("calibracion") == "SIMULADO"
        and len(muestras) >= 15
        and sin_peso_cop
        and crudos
        and netos
        and terminada_ok
        and terminada
    )
    return ok, (
        f"inicio: conversion {inicio.get('conversion')}, calibracion {inicio.get('calibracion')}; "
        f"muestras {len(muestras)} (sin peso ni COP: {'sí' if sin_peso_cop else 'NO'}; crudo: {'sí' if crudos else 'NO'}; neto: {'sí' if netos else 'NO'}); "
        f"terminada completada: {'sí' if terminada_ok else 'NO'}"
    )


async def _s07() -> tuple[bool, str]:
    # Modo rechaza_iniciar: el backend responde 502 y el cliente no recibe prueba_iniciada.
    async with con_simulador("rechaza_iniciar"):
        await _esperar_conectado()
        async with abrir_stream() as cliente:
            codigo, _pid = await _iniciar(1, 3)
            await cliente.leer_hasta(lambda _ms: False, 2)
            iniciada = bool(cliente.de_tipo("prueba_iniciada"))
    rechazo_ok = codigo == 502 and not iniciada

    # Modo desconecta: corte abrupto a mitad de una prueba de 30 s.
    async with con_simulador("desconecta", desconecta_tras=10):
        await _esperar_conectado()
        async with abrir_stream() as cliente:
            codigo_d, pid = await _iniciar(1, 30)
            try:
                await cliente.leer_hasta(_con_tipo("prueba_terminada"), 15)
                await cliente.leer_hasta(
                    lambda ms: any(m["tipo"] == "dispositivo" and m.get("conectado") is False for m in ms), 5
                )
            finally:
                await _detener(pid)
    tipos = [m["tipo"] for m in cliente.mensajes]
    terminadas = cliente.de_tipo("prueba_terminada")
    orden_ok = (
        "prueba_terminada" in tipos
        and any(m["tipo"] == "dispositivo" and m.get("conectado") is False for m in cliente.mensajes)
        and tipos.index("prueba_terminada") < max(i for i, m in enumerate(cliente.mensajes) if m["tipo"] == "dispositivo" and m.get("conectado") is False)
        and bool(terminadas)
        and terminadas[-1].get("estado") == "interrumpida"
    )
    ok = rechazo_ok and codigo_d == 201 and orden_ok
    return ok, (
        f"rechaza_iniciar: HTTP {codigo} y prueba_iniciada recibida: {'sí' if iniciada else 'no'}; "
        f"desconecta: prueba_terminada interrumpida y luego dispositivo desconectado: {'sí' if orden_ok else 'NO'}"
    )


def filas_sin_calibracion(tabla: Tabla) -> None:
    """Filas S01, S02 y S07. Se llama tras C03 (sin calibración simulada vigente)."""
    TEXTOS.clear()
    comprobar(
        tabla,
        "S01",
        "Cliente sin dispositivo: estado inicial con contrato 1.0; dispositivo simulado al conectar; texto recibido ignorado",
        "RF-09, RF-11, RF-15, RF-17",
        lambda: asyncio.run(_s01()),
    )
    comprobar(
        tabla,
        "S02",
        "Sin calibración vigente: prueba con conversion sin_calibracion, crudo y neto, sin peso ni COP",
        "RF-03, RF-10, RF-12",
        lambda: asyncio.run(_s02()),
    )
    comprobar(
        tabla,
        "S07",
        "Fallos del simulador: rechaza_iniciar da 502 sin prueba_iniciada; desconecta da prueba interrumpida y luego dispositivo desconectado",
        "RF-10, RF-11",
        lambda: asyncio.run(_s07()),
    )


# ---------------------------------------------------------------------------
# Filas con calibración simulada vigente (tras C12)
# ---------------------------------------------------------------------------


async def _s03() -> tuple[bool, str]:
    async with con_simulador("normal") as sim:
        await _esperar_conectado()
        await _cero_y_persona(sim)
        async with abrir_stream() as a, abrir_stream() as b:
            codigo, pid = await _iniciar(2, 10)
            try:
                if codigo != 201 or pid is None:
                    raise ErrorVerificacion(f"iniciar devolvió {codigo}")
                await asyncio.gather(a.leer_hasta(_con_tipo("prueba_terminada"), 20), b.leer_hasta(_con_tipo("prueba_terminada"), 20))
            finally:
                await _detener(pid)
    tipos = [m["tipo"] for m in a.mensajes if m["tipo"] in ("prueba_iniciada", "muestra", "prueba_terminada")]
    orden_ok = bool(tipos) and tipos[0] == "prueba_iniciada" and tipos[-1] == "prueba_terminada" and all(t == "muestra" for t in tipos[1:-1])
    iniciada = (a.de_tipo("prueba_iniciada") or [{}])[0]
    terminada = (a.de_tipo("prueba_terminada") or [{}])[-1]
    muestras = a.de_tipo("muestra")
    contadores = terminada.get("contadores") or {}
    pg = await _contadores_pg(pid) if pid else {}
    coinciden_pg = pg.get("validas") == str(contadores.get("validas")) and pg.get("perdidas") == str(contadores.get("perdidas"))
    mismos_seq = bool(a.seqs()) and a.seqs() == b.seqs()
    en_rango = _en_rango_persona(muestras)
    omitidas = 0
    if not en_rango and _en_rango_persona(muestras[MUESTRAS_ESTABILIZACION:]):
        en_rango, omitidas = True, MUESTRAS_ESTABILIZACION
    decimales = all(_decimal_ok(m.get("peso_kg"), 3) and _decimal_ok(m.get("cop_x_mm"), 1) and _decimal_ok(m.get("cop_y_mm"), 1) for m in muestras)
    primera_cero = bool(muestras) and muestras[0].get("t_s") == 0.0
    ok = (
        orden_ok
        and iniciada.get("conversion") == "calibrada"
        and terminada.get("estado") == "completada"
        and contadores.get("validas", 0) >= 90
        and contadores.get("perdidas") == 0
        and coinciden_pg
        and mismos_seq
        and en_rango
        and decimales
        and primera_cero
    )
    return ok, (
        f"orden: {'sí' if orden_ok else 'NO'}; validas {contadores.get('validas')}, perdidas {contadores.get('perdidas')} "
        f"(PostgreSQL coincide: {'sí' if coinciden_pg else 'NO'}); mismos seq en ambos clientes: {'sí' if mismos_seq else 'NO'}; "
        f"peso y COP en rango: {'sí' if en_rango else 'NO'}"
        + (f" (tras omitir {omitidas} primeras muestras por estabilización)" if omitidas else "")
        + f"; decimales: {'sí' if decimales else 'NO'}; t_s primera = 0: {'sí' if primera_cero else 'NO'}"
    )


async def _s04() -> tuple[bool, str]:
    async with con_simulador("normal") as sim:
        await _esperar_conectado()
        sim.quitar_pesa()
        await http_a("POST", "/dispositivo/tarar")
        async with abrir_stream() as cliente:
            codigo, pid = await _iniciar(1, 30)
            try:
                await _leer_durante(cliente, 3)
                codigo_d, _, _ = await http_a("POST", f"/pruebas/{pid}/detener")
                await cliente.leer_hasta(_con_tipo("prueba_terminada"), 10)
            finally:
                await _detener(pid)
    muestras = cliente.de_tipo("muestra")
    sin_carga = bool(muestras) and all(
        m.get("cop_estado") == "carga_insuficiente" and m.get("cop_x_mm") is None and m.get("cop_y_mm") is None and _numero(m.get("peso_kg"))
        for m in muestras
    )
    terminadas = cliente.de_tipo("prueba_terminada")
    detenida = bool(terminadas) and terminadas[-1].get("estado") == "detenida"
    ok = codigo == 201 and codigo_d == 200 and sin_carga and detenida
    return ok, (
        f"detener HTTP {codigo_d}; muestras {len(muestras)} con carga_insuficiente, COP nulo y peso numérico: "
        f"{'sí' if sin_carga else 'NO'}; prueba_terminada detenida: {'sí' if detenida else 'NO'}"
    )


async def _s05() -> tuple[bool, str]:
    async with con_simulador("normal") as sim:
        await _esperar_conectado()
        sim.colocar_pesa(3000.0, 0.0, 0.0)
        async with abrir_stream() as cliente:
            codigo, pid = await _iniciar(1, 10)
            try:
                await _leer_durante(cliente, 2)
            finally:
                await _detener(pid)
        sim.quitar_pesa()
    saturadas = [m for m in cliente.de_tipo("muestra") if m.get("saturada") is True and m.get("celdas_saturadas")]
    ok = codigo == 201 and bool(saturadas)
    return ok, f"muestras con saturada = true y celdas listadas: {len(saturadas)}"


async def _s06() -> tuple[bool, str]:
    async with con_simulador("normal", registrar_envios=True) as sim:
        await _esperar_conectado()
        # Referencia: prueba de 10 s sin clientes de stream; la frecuencia sale de PostgreSQL.
        codigo_ref, pid_ref = await _iniciar(1, 10)
        try:
            if codigo_ref != 201 or pid_ref is None:
                raise ErrorVerificacion(f"iniciar de referencia devolvió {codigo_ref}")
            await esperar_a(lambda: _terminada_pg(pid_ref), 25)
        finally:
            await _detener(pid_ref)
        ref = (await _contadores_pg(pid_ref)).get("frecuencia_hz")
        frecuencia_ref = float(ref) if ref else None

        # Prueba de 30 s con 3 clientes: dos leen; el tercero no llama a recv durante la prueba. Su librería
        # sigue respondiendo a los ping del servidor (como un navegador con la pestaña en segundo plano): con
        # max_queue=1 dejaría de leer el socket, no respondería al ping (2 s en uvicorn) y el servidor lo cerraría,
        # que es lo correcto (RF-14: un cliente cuya conexión falla se elimina). El descarte de la cola de 50 por
        # cliente se prueba en pytest (test_ws_stream, caso 6).
        async with abrir_stream() as a, abrir_stream() as b, abrir_stream(max_queue=None) as c:
            await _esperar_conectado()
            codigo, pid = await _iniciar(1, 30)
            tiempos_estado: list[tuple[int, float]] = []

            async def medir_estado() -> None:
                for _ in range(5):
                    codigo_e, _, segundos = await http_a("GET", "/estado")
                    tiempos_estado.append((codigo_e, segundos))
                    await asyncio.sleep(5)

            try:
                if codigo != 201 or pid is None:
                    raise ErrorVerificacion(f"iniciar devolvió {codigo}")
                await asyncio.gather(
                    a.leer_hasta(_con_tipo("prueba_terminada"), 45),
                    b.leer_hasta(_con_tipo("prueba_terminada"), 45),
                    medir_estado(),
                )
            finally:
                await _detener(pid)
            # El cliente que no leía empieza a leer: debe recibir prueba_terminada y seq crecientes.
            await c.leer_hasta(_con_tipo("prueba_terminada"), 10)

    terminada = (a.de_tipo("prueba_terminada") or [{}])[-1]
    contadores = terminada.get("contadores") or {}
    latencias = [
        instante - sim.marcas_envio[m["seq"]]
        for m, instante in zip(a.mensajes, a.instantes)
        if m["tipo"] == "muestra" and m["seq"] in sim.marcas_envio
    ]
    p95 = _p95(latencias) if latencias else None
    f = contadores.get("frecuencia_hz")
    frecuencia_ok = f is not None and frecuencia_ref is not None and abs(f - frecuencia_ref) <= 0.1
    estado_ok = len(tiempos_estado) == 5 and all(cod == 200 and segundos < 1.0 for cod, segundos in tiempos_estado)
    seqs_c = c.seqs()
    no_lector_ok = (
        bool(c.de_tipo("prueba_terminada"))
        and all(x < y for x, y in itertools.pairwise(seqs_c))
        and c.de_tipo("prueba_terminada")[-1].get("prueba_id") == terminada.get("prueba_id")
    )
    ok = (
        codigo == 201
        and terminada.get("estado") == "completada"
        and contadores.get("perdidas") == 0
        and contadores.get("descartadas") == 0
        and frecuencia_ok
        and estado_ok
        and p95 is not None
        and p95 <= 0.2
        and no_lector_ok
    )
    return ok, (
        f"perdidas {contadores.get('perdidas')}, descartadas {contadores.get('descartadas')}; "
        f"frecuencia {f} Hz frente a referencia {frecuencia_ref} Hz (+-0.1): {'sí' if frecuencia_ok else 'NO'}; "
        f"GET /estado {len(tiempos_estado)} veces menos de 1 s: {'sí' if estado_ok else 'NO'}; "
        f"p95 de latencia {p95 if p95 is None else round(p95 * 1000)} ms (límite 200 ms); "
        f"cliente que no lee recibe prueba_terminada y seq crecientes: {'sí' if no_lector_ok else 'NO'}"
    )


async def _s08() -> tuple[bool, str]:
    async with con_simulador("normal") as sim:
        await _esperar_conectado()
        sim.quitar_pesa()
        async with abrir_stream() as cliente:
            codigo, cuerpo, _ = await http_a("POST", "/validaciones-rapidas")
            vid = _id_anidado(cuerpo, "procedimiento")
            validas_antes = sim.enviadas["validas"]
            try:
                if codigo != 201 or vid is None:
                    raise ErrorVerificacion(f"validación rápida devolvió {codigo}")
                captura, _ = await asyncio.gather(
                    http_a("POST", f"/validaciones-rapidas/{vid}/capturas", {"paso": "A5:vacio_ant"}),
                    cliente.leer_hasta(lambda _ms: False, 6),
                )
                codigo_cap = captura[0]
            finally:
                if vid is not None:
                    await http_a("POST", f"/validaciones-rapidas/{vid}/abandonar")
    muestras_stream = len(cliente.de_tipo("muestra"))
    emitio_durante = sim.enviadas["validas"] > validas_antes
    ok = codigo_cap == 200 and emitio_durante and muestras_stream == 0
    return ok, (
        f"captura A5:vacio_ant HTTP {codigo_cap}; el simulador emitió muestras durante la captura: "
        f"{'sí' if emitio_durante else 'NO'}; muestras recibidas por el cliente: {muestras_stream}"
    )


def _comprobar_textos() -> tuple[bool, str]:
    """S09: ningún texto recibido contiene secretos ni campos de identidad."""
    sospechosos = [
        t for t in TEXTOS if contiene_secreto(t) or any(p in t.lower() for p in ("password", "nombre", "paciente"))
    ]
    return not sospechosos, f"textos recibidos: {len(TEXTOS)}; con secretos o campos de identidad: {len(sospechosos)}"


def filas_con_calibracion(tabla: Tabla) -> None:
    """Filas S03, S04, S05, S06, S08 y S09. Se llama tras C12 (con la calibración SIMULADA vigente)."""
    comprobar(
        tabla,
        "S03",
        "Calibración SIMULADA vigente, cero y persona SIMULADA de 70 kg: prueba de 10 s con 2 clientes, COP y peso en rango, contadores iguales a PostgreSQL",
        "RF-01, RF-07, RF-10, RF-12, RF-13, RF-17",
        lambda: asyncio.run(_s03()),
    )
    comprobar(
        tabla,
        "S04",
        "Plataforma vacía: muestras con carga_insuficiente (COP nulo, peso numérico); detener da prueba detenida",
        "RF-04, RF-10",
        lambda: asyncio.run(_s04()),
    )
    comprobar(
        tabla,
        "S05",
        "Pesa SIMULADA desmesurada: muestras saturadas con celdas listadas",
        "RF-05",
        lambda: asyncio.run(_s05()),
    )
    comprobar(
        tabla,
        "S06",
        "Carga de 3 clientes (uno no lee): 0 perdidas y 0 descartadas, frecuencia de referencia, GET /estado rápido, latencia p95 <= 200 ms",
        "RF-13, RF-14, RNF-01, RNF-02",
        lambda: asyncio.run(_s06()),
    )
    comprobar(
        tabla,
        "S08",
        "Captura de la validación rápida: el simulador emite, pero el cliente de stream no recibe muestras",
        "RF-16",
        lambda: asyncio.run(_s08()),
    )
    comprobar(
        tabla,
        "S09",
        "Ningún texto recibido en el grupo stream contiene secretos ni campos de identidad",
        "RNF-06",
        _comprobar_textos,
    )
