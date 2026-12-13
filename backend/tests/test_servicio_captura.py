"""Tests de las capturas y del bloqueo de `ServicioPruebas` (plan 003 §3.4, RF-10, RF-11, RF-35).

Se escribieron antes que `capturar` y `bloquear` (T18 → T19). Usan `asyncio.run(...)` (no hay
pytest-asyncio), `RepoMemoria` y `ConexionFalsa` de `falsos.py`. La duración se pasa a `capturar`
como argumento: el valor por defecto de la función se fija al definirla y no lo cambia un
`monkeypatch` de `CAPTURA_S`.
"""

import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from falsos import ConexionFalsa, RepoMemoria, presentacion

from app.acquisition.servicio import ServicioPruebas
from app.domain.errores import ErrorDominio

AHORA = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
# A 10 ms por muestra, medio segundo da unas 30 muestras (umbral de los tests: 20)
DURACION = 0.5
CELDAS_FIJAS = {"C1": 1000, "C2": -1000, "C3": 2000, "C4": -2000}


class ProcedimientoFalso:
    """Doble de un procedimiento de calibración: anota las interrupciones recibidas."""

    def __init__(self):
        self.interrupciones: list[str] = []

    async def interrumpir(self, motivo: str) -> None:
        self.interrupciones.append(motivo)


def _listo(generador=None):
    """Servicio con un dispositivo que contesta `aceptado` y emite muestras de `generador`."""
    repo = RepoMemoria()
    servicio = ServicioPruebas(repo, reloj=lambda: 0.0, ahora=lambda: AHORA)
    conn = ConexionFalsa(auto="aceptado")
    conn.servicio = servicio
    conn.generador = generador if generador is not None else (lambda seq: dict(CELDAS_FIJAS))
    conn.intervalo_s = 0.01
    assert servicio.registrar_dispositivo(conn, presentacion()) is None
    return servicio, repo, conn


def _sin_dispositivo():
    repo = RepoMemoria()
    return ServicioPruebas(repo, reloj=lambda: 0.0, ahora=lambda: AHORA), repo


def test_capturar_devuelve_muestras_validas_y_cierra_la_adquisicion():
    async def escenario():
        servicio, repo, conn = _listo()
        captura = await servicio.capturar(DURACION)

        assert len(captura.muestras) >= 20
        assert len(captura.t_ms) == len(captura.muestras)
        assert captura.contadores["validas"] == len(captura.muestras)
        for muestra in captura.muestras:
            assert set(muestra) == {"C1", "C2", "C3", "C4"}
            assert all(isinstance(v, int) for v in muestra.values())

        # `iniciar` con un UUID al empezar y `detener` con el mismo al acabar
        uuid.UUID(captura.id)
        assert conn.enviados[0]["tipo"] == "iniciar"
        assert conn.enviados[0]["prueba_id"] == captura.id
        assert conn.enviados[-1]["tipo"] == "detener"
        assert conn.enviados[-1]["prueba_id"] == captura.id
        assert servicio.estado()["prueba_activa"] is None
        # Una captura no es una prueba: no crea registro en el repositorio
        assert repo.registros == {}
        await conn.cerrar(1000, "fin")

    asyncio.run(escenario())


def test_capturar_sin_dispositivo_falla_con_409():
    async def escenario():
        servicio, _ = _sin_dispositivo()
        with pytest.raises(ErrorDominio) as info:
            await servicio.capturar(DURACION)
        assert info.value.codigo == "dispositivo_no_conectado"
        assert info.value.status == 409

    asyncio.run(escenario())


def test_capturar_con_prueba_activa_falla_con_prueba_activa():
    async def escenario():
        servicio, _, conn = _listo()
        await servicio.iniciar(1, 30)
        with pytest.raises(ErrorDominio) as info:
            await servicio.capturar(DURACION)
        assert info.value.codigo == "prueba_activa"
        assert info.value.status == 409
        await conn.cerrar(1000, "fin")

    asyncio.run(escenario())


def test_bloqueo_de_procedimiento_impide_iniciar_y_tarar_pero_no_capturar():
    async def escenario():
        servicio, _, conn = _listo()
        procedimiento = ProcedimientoFalso()
        servicio.bloquear(procedimiento)

        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "procedimiento_en_curso"
        assert info.value.status == 409
        with pytest.raises(ErrorDominio) as info:
            await servicio.tarar()
        assert info.value.codigo == "procedimiento_en_curso"

        # Con el procedimiento bloqueando, la captura sí funciona
        captura = await servicio.capturar(DURACION)
        assert len(captura.muestras) >= 20

        # Al liberarlo vuelven a funcionar tarar e iniciar
        servicio.liberar(procedimiento)
        await servicio.tarar()
        await servicio.iniciar(1, 30)
        await conn.cerrar(1000, "fin")

    asyncio.run(escenario())


def test_desconexion_durante_la_captura_interrumpe_el_procedimiento():
    async def escenario():
        servicio, _, conn = _listo()
        procedimiento = ProcedimientoFalso()
        servicio.bloquear(procedimiento)

        tarea = asyncio.create_task(servicio.capturar(DURACION))
        await asyncio.sleep(0.05)
        await servicio.dispositivo_desconectado(conn)

        with pytest.raises(ErrorDominio) as info:
            await tarea
        assert info.value.codigo == "dispositivo_no_conectado"
        assert procedimiento.interrupciones == ["dispositivo_desconectado"]
        await conn.cerrar(1000, "fin")

    asyncio.run(escenario())


def test_muestras_invalidas_durante_la_captura_no_entran():
    def generador(seq):
        # Las impares llevan un decimal: el contrato exige enteros, así que se descartan
        if seq % 2:
            return {"C1": 1000.5, "C2": -1000, "C3": 2000, "C4": -2000}
        return dict(CELDAS_FIJAS)

    async def escenario():
        servicio, _, conn = _listo(generador)
        captura = await servicio.capturar(DURACION)

        assert captura.contadores["invalidas"] > 0
        assert captura.contadores["validas"] == len(captura.muestras)
        assert all(muestra["C1"] == 1000 for muestra in captura.muestras)
        await conn.cerrar(1000, "fin")

    asyncio.run(escenario())


def test_dos_capturas_simultaneas_solo_una_avanza():
    async def escenario():
        servicio, _, conn = _listo()
        resultados = await asyncio.gather(
            servicio.capturar(0.1), servicio.capturar(0.1), return_exceptions=True
        )
        errores = [r for r in resultados if isinstance(r, ErrorDominio)]
        capturas = [r for r in resultados if not isinstance(r, BaseException)]
        assert len(capturas) == 1
        assert len(errores) == 1
        assert errores[0].codigo == "operacion_en_curso"
        await conn.cerrar(1000, "fin")

    asyncio.run(escenario())


def test_muestras_de_la_captura_no_suman_descartadas_sin_prueba():
    async def escenario():
        servicio, _, conn = _listo()
        await servicio.capturar(DURACION)
        assert servicio.estado()["descartadas_sin_prueba"] == 0
        await conn.cerrar(1000, "fin")

    asyncio.run(escenario())
