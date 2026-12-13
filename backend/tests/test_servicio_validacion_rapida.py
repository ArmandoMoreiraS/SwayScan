"""Tests de `ServicioCalibracion`: validación rápida, retirada, consulta y estado (spec 003, plan §3.2 y §3.4; T24).

Se escribieron antes que la implementación (T24 → T26). Usan `asyncio.run(...)`, `RepoMemoria`,
`RepoCalibracionesMemoria`, `ConexionFalsa` y un reloj inyectable compartido por el servicio de pruebas,
el de calibración y el repositorio (para envejecer validaciones y ceros).

**SIMULADO:** la mecánica es la de `mecanica_simulada` (sin ruido salvo que el test lo pida). La
calibración vigente de partida se obtiene ajustando el modelo sobre las 9 posiciones de la mecánica
sin perturbaciones, y se guarda directamente en `RepoCalibracionesMemoria`.

Umbral de COP: 8 mm (D-010), el de `Umbrales` por defecto. Las lecturas mínimas bajan a 10 y la
captura dura 0.15 s (monkeypatch de `calibracion_mod.CAPTURA_S`).
"""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from falsos import ConexionFalsa, RepoCalibracionesMemoria, RepoMemoria, presentacion
from mecanica_simulada import crudo

import app.acquisition.calibracion as calibracion_mod
from app.acquisition.calibracion import ServicioCalibracion
from app.acquisition.servicio import ServicioPruebas
from app.analysis.ajuste import PuntoAjuste, ajustar
from app.analysis.geometria import (
    CELDAS,
    POSICIONES_AJUSTE,
    Umbrales,
    posicion_por_id,
)
from app.domain.errores import ErrorDominio

AHORA = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
PESAS = {"20lb": 9.072, "10lb": 4.536}  # SIMULADO: masas nominales
SENS_APROX = {"C1": 21000, "C2": -19500, "C3": 22500, "C4": -20500}  # SIMULADO
UMBRALES_TEST = Umbrales(lecturas_minimas=10)


class Reloj:
    """Reloj inyectable: se llama para obtener la hora y se avanza a mano."""

    def __init__(self, instante: datetime):
        self.instante = instante

    def __call__(self) -> datetime:
        return self.instante

    def avanzar(self, **tiempo) -> None:
        self.instante += timedelta(**tiempo)


class ConexionReal(ConexionFalsa):
    """Conexión de un dispositivo de origen `real`: como `ConexionFalsa`, pero las muestras lo declaran."""

    async def _emitir(self, prueba_id: str) -> None:
        seq = 0
        while True:
            celdas = self.generador(seq)
            self.servicio.procesar_mensaje(
                json.dumps(
                    {
                        "tipo": "muestra",
                        "prueba_id": prueba_id,
                        "seq": seq,
                        "t_ms": seq * 100,
                        "origen": "real",
                        "celdas_crudo": celdas,
                    }
                )
            )
            seq += 1
            await asyncio.sleep(self.intervalo_s)


class Mecanica:
    """Carga de la plataforma simulada (SIMULADO). `situar` la fija según el paso de validación."""

    def __init__(self):
        self.masa = 0.0
        self.x = 0.0
        self.y = 0.0
        self.factor = None
        self.ruido = 0

    def crudos(self, seq: int) -> dict[str, int]:
        base = crudo(masa_kg=self.masa, x_mm=self.x, y_mm=self.y, factor_celda=self.factor)
        return {c: base[c] + self.ruido * (1 if (seq + k) % 2 == 0 else -1) for k, c in enumerate(CELDAS)}

    def situar(self, paso_id: str) -> None:
        posicion, tipo = paso_id.split(":")
        self.ruido = 0
        self.masa, self.x, self.y = 0.0, 0.0, 0.0
        if tipo == "carga":
            pos = posicion_por_id(posicion)
            self.masa, self.x, self.y = PESAS[pos.pesa], pos.x_mm, pos.y_mm


def modelo_ficha() -> dict:
    """Ficha `modelo` ajustada con las 9 posiciones de la mecánica sin perturbaciones (SIMULADO)."""
    puntos = []
    for pos in POSICIONES_AJUSTE:
        carga = crudo(masa_kg=PESAS[pos.pesa], x_mm=pos.x_mm, y_mm=pos.y_mm)
        vacio = crudo(masa_kg=0.0, x_mm=0.0, y_mm=0.0)
        delta = {c: carga[c] - vacio[c] for c in CELDAS}
        puntos.append(PuntoAjuste(pos.id, pos.x_mm, pos.y_mm, PESAS[pos.pesa], delta))
    modelo = ajustar(puntos)
    return {"tipo": "polinomio_posicion_v1", "parametros": modelo.a_dict(), "software_ajuste": "ajuste-1.0"}


def sembrar_vigente(repo_cal: RepoCalibracionesMemoria, origen: str = "simulado") -> str:
    """Calibración aceptada y vigente con modelo, lista para validar (SIMULADO)."""
    ficha = {
        "pesas": {"20lb": {"masa_verificada_kg": PESAS["20lb"]}, "10lb": {"masa_verificada_kg": PESAS["10lb"]}},
        "modelo": modelo_ficha(),
    }
    cal_id, _, _ = repo_cal.crear_calibracion(origen, "simulador-0.1", ficha)
    repo_cal.guardar_calibracion(cal_id, "aceptada", None, ficha, [])
    return cal_id


def _montar(origen: str = "simulado", mec: Mecanica | None = None, con_dispositivo: bool = True):
    """Servicios de prueba. Devuelve (servicio, repo_cal, cal, conexion, reloj, mec)."""
    reloj = Reloj(AHORA)
    mec = mec or Mecanica()
    repo = RepoMemoria()
    repo_cal = RepoCalibracionesMemoria(ahora=reloj)
    servicio = ServicioPruebas(repo, ahora=reloj, contexto=repo_cal)
    cal = ServicioCalibracion(servicio, repo_cal, ahora=reloj, umbrales=UMBRALES_TEST)
    clase = ConexionReal if origen == "real" else ConexionFalsa
    conn = clase(auto="aceptado")
    conn.servicio = servicio
    conn.generador = mec.crudos
    conn.intervalo_s = 0.005
    if con_dispositivo:
        assert servicio.registrar_dispositivo(conn, presentacion(origen=origen)) is None
    return servicio, repo_cal, cal, conn, reloj, mec


async def capturar_paso(cal, proc_id: str, paso: str, mec: Mecanica, **perturbaciones):
    mec.situar(paso)
    for clave, valor in perturbaciones.items():
        setattr(mec, clave, valor)
    return await cal.capturar(proc_id, paso, None)


async def recorrer(cal, proc_id: str, mec: Mecanica, siguiente: str, hasta: str | None = None, antes=None):
    """Captura los pasos desde `siguiente` hasta el final (o hasta `hasta`). Devuelve la última respuesta."""
    respuesta = None
    paso = siguiente
    while paso is not None and paso != hasta:
        mec.situar(paso)
        if antes is not None:
            antes(paso, mec)
        respuesta = await capturar_paso(cal, proc_id, paso, mec)
        sig = respuesta["procedimiento"]["siguiente_paso"]
        paso = None if sig is None else sig["id"]
    return respuesta


@pytest.fixture(autouse=True)
def captura_corta(monkeypatch):
    monkeypatch.setattr(calibracion_mod, "CAPTURA_S", 0.15)


# ----- Inicio y bloqueo -----


def test_iniciar_sin_calibracion_vigente_da_409():
    async def escenario():
        _, _, cal, _, _, _ = _montar()
        with pytest.raises(ErrorDominio) as error:
            await cal.iniciar_validacion_rapida()
        assert error.value.codigo == "sin_calibracion_vigente"
        assert error.value.status == 409

    asyncio.run(escenario())


def test_con_vigente_describe_9_pasos_y_bloquea_el_servicio_de_pruebas():
    async def escenario():
        servicio, repo_cal, cal, _, _, _ = _montar()
        vigente = sembrar_vigente(repo_cal)
        proc = (await cal.iniciar_validacion_rapida())["procedimiento"]

        assert proc["tipo"] == "validacion_rapida"
        assert proc["total"] == 9
        assert proc["siguiente_paso"]["id"] == "A5:vacio_ant"
        assert proc["siguiente_paso"]["posicion"] == {"id": "A5", "x_mm": 0, "y_mm": 0}

        validacion = repo_cal.validaciones[proc["id"]]
        assert validacion["estado"] == "en_curso"
        assert validacion["calibracion_id"] == vigente

        with pytest.raises(ErrorDominio) as error:
            await servicio.iniciar(1, 5.0)
        assert error.value.codigo == "procedimiento_en_curso"

    asyncio.run(escenario())


# ----- Resultado de la validación -----


def test_mecanica_correcta_pasa_y_queda_registrada_con_validez_de_12_h():
    async def escenario():
        _, repo_cal, cal, _, _, mec = _montar()
        vigente = sembrar_vigente(repo_cal)
        proc_id = (await cal.iniciar_validacion_rapida())["procedimiento"]["id"]
        ultima = await recorrer(cal, proc_id, mec, "A5:vacio_ant")

        validacion = ultima["resultado"]
        assert validacion["resultado"] == "pasa"
        assert validacion["estado"] == "terminada"
        assert validacion["umbrales"] == {"peso_pct": 2.0, "cop_mm": 8.0}
        assert [e["posicion"] for e in validacion["errores"]] == ["A5", "A3", "A7"]
        for error in validacion["errores"]:
            assert abs(error["error_pct"]) <= 2.0
            assert error["error_cop_mm"] <= 8.0
        terminada = repo_cal.validaciones[proc_id]["terminada_en"]
        assert validacion["valida_hasta"] == (terminada + timedelta(hours=12)).isoformat()

        assert repo_cal.calibraciones[vigente]["en_duda"] is False
        assert repo_cal.contexto("simulado")["validacion"]["resultado"] == "pasa"

    asyncio.run(escenario())


def test_validacion_pasada_permite_iniciar_una_prueba_real():
    async def escenario():
        servicio, repo_cal, cal, _, _, mec = _montar(origen="real")
        sembrar_vigente(repo_cal, origen="real")
        # Antes de validar, una prueba real se rechaza
        with pytest.raises(ErrorDominio) as error:
            await servicio.iniciar(1, 5.0)
        assert error.value.codigo == "validacion_rapida_requerida"

        proc_id = (await cal.iniciar_validacion_rapida())["procedimiento"]["id"]
        await recorrer(cal, proc_id, mec, "A5:vacio_ant")
        await servicio.tarar()

        prueba = await servicio.iniciar(1, 5.0)
        assert prueba["prueba"]["estado"] == "activa"
        await servicio.detener(prueba["prueba"]["id"])

    asyncio.run(escenario())


def test_alterar_la_mecanica_falla_marca_en_duda_y_bloquea_la_prueba_real_hasta_repetir():
    async def escenario():
        servicio, repo_cal, cal, _, _, mec = _montar(origen="real")
        vigente = sembrar_vigente(repo_cal, origen="real")
        await servicio.tarar()

        # Validación con la celda C1 un 25 % más sensible: falla y deja la calibración en duda
        def alterar(paso, m):
            m.factor = {"C1": 1.25, "C2": 1.0, "C3": 1.0, "C4": 1.0}

        proc_id = (await cal.iniciar_validacion_rapida())["procedimiento"]["id"]
        ultima = await recorrer(cal, proc_id, mec, "A5:vacio_ant", antes=alterar)
        assert ultima["resultado"]["resultado"] == "falla"
        assert ultima["resultado"]["valida_hasta"] is None
        assert repo_cal.calibraciones[vigente]["en_duda"] is True

        with pytest.raises(ErrorDominio) as error:
            await servicio.iniciar(1, 5.0)
        assert error.value.codigo == "calibracion_en_duda"

        # Repetir con la mecánica correcta: pasa y la calibración vuelve a estar sana
        mec.factor = None
        otra = (await cal.iniciar_validacion_rapida())["procedimiento"]["id"]
        ultima = await recorrer(cal, otra, mec, "A5:vacio_ant")
        assert ultima["resultado"]["resultado"] == "pasa"
        assert repo_cal.calibraciones[vigente]["en_duda"] is False

    asyncio.run(escenario())


def test_validacion_de_hace_13_h_queda_vencida_en_el_estado():
    async def escenario():
        _, repo_cal, cal, _, reloj, mec = _montar()
        sembrar_vigente(repo_cal)
        proc_id = (await cal.iniciar_validacion_rapida())["procedimiento"]["id"]
        await recorrer(cal, proc_id, mec, "A5:vacio_ant")

        estado = await cal.estado()
        assert estado["calibracion"]["vigente"]["simulado"]["validacion_rapida"]["vigente"] is True

        reloj.avanzar(hours=13)
        estado = await cal.estado()
        validacion = estado["calibracion"]["vigente"]["simulado"]["validacion_rapida"]
        assert validacion["vigente"] is False
        assert validacion["resultado"] == "pasa"

    asyncio.run(escenario())


# ----- Capturas rechazadas, abandono y desconexión -----


def test_captura_rechazada_no_avanza_y_abandono_o_desconexion_dejan_incompleta():
    async def escenario():
        servicio, repo_cal, cal, conn, _, mec = _montar()
        vigente = sembrar_vigente(repo_cal)
        proc_id = (await cal.iniciar_validacion_rapida())["procedimiento"]["id"]

        ruidosa = await capturar_paso(cal, proc_id, "A5:vacio_ant", mec, ruido=300000)
        assert ruidosa["captura"]["valida"] is False
        assert ruidosa["procedimiento"]["siguiente_paso"]["id"] == "A5:vacio_ant"
        assert ruidosa["resultado"] is None

        respuesta = await cal.abandonar(proc_id, "cambio de planes")
        assert respuesta["validacion"]["estado"] == "incompleta"
        assert repo_cal.validaciones[proc_id]["estado"] == "incompleta"
        assert repo_cal.calibraciones[vigente]["en_duda"] is False

        # Desconexión a mitad de otra validación
        otra = (await cal.iniciar_validacion_rapida())["procedimiento"]["id"]
        await capturar_paso(cal, otra, "A5:vacio_ant", mec)
        await servicio.dispositivo_desconectado(conn)
        assert repo_cal.validaciones[otra]["estado"] == "incompleta"
        assert repo_cal.calibraciones[vigente]["en_duda"] is False

    asyncio.run(escenario())


# ----- Retirada -----


def test_retirar_exige_motivo_vigente_y_existencia():
    async def escenario():
        _, repo_cal, cal, _, _, _ = _montar()
        anterior = sembrar_vigente(repo_cal)
        actual = sembrar_vigente(repo_cal)  # la anterior pasa a no vigente

        with pytest.raises(ErrorDominio) as error:
            await cal.retirar(actual, "   ")
        assert error.value.codigo == "motivo_requerido"
        assert error.value.status == 422

        with pytest.raises(ErrorDominio) as error:
            await cal.retirar(anterior, "estructura movida")
        assert error.value.codigo == "calibracion_no_vigente"
        assert error.value.status == 409

        with pytest.raises(ErrorDominio) as error:
            await cal.retirar("no-existe", "estructura movida")
        assert error.value.codigo == "calibracion_no_encontrada"
        assert error.value.status == 404

        respuesta = await cal.retirar(actual, "estructura movida")
        retirada = respuesta["calibracion"]
        assert retirada["vigente"] is False
        assert retirada["retirada_en"] is not None
        assert retirada["motivo_retirada"] == "estructura movida"
        assert (await cal.estado())["calibracion"]["vigente"]["simulado"] is None

    asyncio.run(escenario())


def test_tras_retirar_la_vigente_una_prueba_real_da_sin_calibracion_vigente():
    async def escenario():
        servicio, repo_cal, cal, _, _, _ = _montar(origen="real")
        vigente = sembrar_vigente(repo_cal, origen="real")
        await servicio.tarar()
        await cal.retirar(vigente, "estructura movida")

        with pytest.raises(ErrorDominio) as error:
            await servicio.iniciar(1, 5.0)
        assert error.value.codigo == "sin_calibracion_vigente"

    asyncio.run(escenario())


def test_la_vigente_simulada_no_sirve_a_un_dispositivo_real():
    async def escenario():
        # RF-28: la vigente es del origen simulado; con un dispositivo real no hay vigente
        _, repo_cal, cal, _, _, _ = _montar(origen="real")
        sembrar_vigente(repo_cal, origen="simulado")
        with pytest.raises(ErrorDominio) as error:
            await cal.iniciar_validacion_rapida()
        assert error.value.codigo == "sin_calibracion_vigente"

    asyncio.run(escenario())


# ----- Consulta y estado -----


def test_listar_y_detalle_de_calibraciones_y_validaciones():
    async def escenario():
        _, repo_cal, cal, _, _, mec = _montar()
        vigente = sembrar_vigente(repo_cal)
        otra = sembrar_vigente(repo_cal)  # reemplaza a la primera
        listado = (await cal.listar())["calibraciones"]
        assert [c["id"] for c in listado] == [otra, vigente]
        campos = {"id", "version", "creada_en", "origen", "estado", "vigente", "en_duda", "reemplazada", "metricas_resumen"}
        assert campos <= set(listado[0])
        assert listado[1]["reemplazada"] is True

        proc_id = (await cal.iniciar_validacion_rapida())["procedimiento"]["id"]
        await recorrer(cal, proc_id, mec, "A5:vacio_ant")

        lista_val = (await cal.listar_validaciones())["validaciones"]
        assert [v["id"] for v in lista_val] == [proc_id]
        detalle = (await cal.detalle_validacion(proc_id))["validacion"]
        assert detalle["resultado"] == "pasa"
        assert detalle["calibracion_id"] == otra
        with pytest.raises(ErrorDominio) as error:
            await cal.detalle_validacion("no-existe")
        assert error.value.codigo == "validacion_no_encontrada"
        assert error.value.status == 404

        cal_detalle = (await cal.detalle(otra, incluir_crudos=False))["calibracion"]
        assert cal_detalle["id"] == otra
        with pytest.raises(ErrorDominio) as error:
            await cal.detalle("no-existe", incluir_crudos=False)
        assert error.value.codigo == "calibracion_no_encontrada"
        assert error.value.status == 404

    asyncio.run(escenario())


def test_estado_tiene_las_claves_de_la_especificacion_y_se_degrada_sin_postgres():
    async def escenario():
        servicio, repo_cal, cal, _, _, _ = _montar()
        sembrar_vigente(repo_cal)
        await servicio.tarar()
        estado = await cal.estado()

        assert set(estado) >= {"calibracion", "cero"}
        assert set(estado["calibracion"]) >= {"disponible", "vigente", "en_curso", "pendientes_de_guardar"}
        assert estado["calibracion"]["disponible"] is True
        assert estado["calibracion"]["en_curso"] is None
        assert estado["calibracion"]["pendientes_de_guardar"] == []
        assert estado["calibracion"]["vigente"]["real"] is None
        assert estado["calibracion"]["vigente"]["simulado"]["en_duda"] is False
        assert estado["calibracion"]["vigente"]["simulado"]["validacion_rapida"] is None
        assert estado["cero"]["simulado"]["fuente"] == "tara"
        assert estado["cero"]["simulado"]["antiguedad_s"] == 0.0

        repo_cal.falla = True
        assert await cal.estado() == {"calibracion": {"disponible": False}, "cero": None}

    asyncio.run(escenario())


def test_arrancar_pasa_las_validaciones_en_curso_a_incompleta():
    async def escenario():
        _, repo_cal, cal, _, _, _ = _montar()
        sembrar_vigente(repo_cal)
        proc_id = (await cal.iniciar_validacion_rapida())["procedimiento"]["id"]
        await cal.arrancar()
        assert repo_cal.validaciones[proc_id]["estado"] == "incompleta"

    asyncio.run(escenario())
