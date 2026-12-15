"""Tests del reenvío de comandos sin confirmación (enmienda 002, D-014, RF-06a a RF-06c).

Se escriben antes que la implementación (T45). Usan `asyncio.run(...)` (no hay pytest-asyncio),
`RepoMemoria` de `falsos.py` y una conexión con guion por envío (`ConexionGuion`).
"""

import asyncio
import json
import logging
import time
from datetime import UTC, datetime

import pytest
from falsos import RepoMemoria, presentacion

from app.acquisition import servicio as modulo_servicio
from app.acquisition.servicio import ServicioPruebas
from app.domain.errores import ErrorDominio
from app.domain.mensajes_dispositivo import Respuesta

AHORA = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
ESPERA = 0.1


class ConexionGuion:
    """Conexión de prueba que sigue un guion por envío.

    Cada elemento del guion es la acción para ese envío (el primero es el índice 0):
    `"aceptado"` contesta `aceptado` al instante, `None` no contesta, `"rota"` falla al enviar,
    y un dict (p. ej. `{"resultado": "rechazado", "motivo": "prueba_no_activa"}`) contesta ese
    cuerpo con el id del comando. Los envíos más allá del guion no contestan. Guarda una copia
    de cada trama enviada.
    """

    def __init__(self, guion: list):
        self.guion = list(guion)
        self.enviados: list[dict] = []
        self.servicio: ServicioPruebas | None = None

    async def enviar_json(self, msg: dict) -> None:
        indice = len(self.enviados)
        self.enviados.append(dict(msg))
        accion = self.guion[indice] if indice < len(self.guion) else None
        if accion == "rota":
            raise ConnectionError("conexión rota (simulado)")
        if accion == "aceptado":
            accion = {"resultado": "aceptado"}
        if isinstance(accion, dict):
            self.servicio.procesar_mensaje(json.dumps({"tipo": "respuesta", "id": msg["id"], **accion}))

    async def cerrar(self, codigo: int, motivo: str) -> None:
        return None


class ConexionTardia(ConexionGuion):
    """El primer envío no recibe respuesta. Al enviarse el reenvío (mismo id), llega la respuesta del
    primer envío: así la respuesta tardía entra con el futuro aún registrado y la segunda espera
    en curso, sin depender de temporizadores."""

    async def enviar_json(self, msg: dict) -> None:
        primer_id = self.enviados[0]["id"] if self.enviados else None
        await super().enviar_json(msg)
        if primer_id is not None:
            self.servicio.procesar_mensaje(
                json.dumps({"tipo": "respuesta", "id": primer_id, "resultado": "aceptado"})
            )


def _servicio(guion: list) -> tuple[ServicioPruebas, ConexionGuion]:
    servicio = ServicioPruebas(RepoMemoria(), reloj=lambda: 0.0, ahora=lambda: AHORA)
    conn = ConexionGuion(guion)
    conn.servicio = servicio
    assert servicio.registrar_dispositivo(conn, presentacion()) is None
    return servicio, conn


def _servicio_con_repo(guion: list):
    servicio, conn = _servicio(guion)
    return servicio, servicio._repo, conn


def _enviar(servicio: ServicioPruebas, timeout: float = ESPERA):
    return servicio._enviar_comando("tarar", timeout, lecturas=30)


def test_respuesta_del_primer_envio_no_reenvia():
    async def escenario():
        servicio, conn = _servicio(["aceptado"])
        respuesta, reenviado = await _enviar(servicio)

        assert isinstance(respuesta, Respuesta)
        assert respuesta.resultado == "aceptado"
        assert reenviado is False
        assert len(conn.enviados) == 1
        assert servicio._reenvios == 0
        assert servicio._pendientes == {}

    asyncio.run(escenario())


def test_respuesta_del_reenvio_vale_y_marca_reenvio():
    async def escenario():
        servicio, conn = _servicio([None, "aceptado"])
        respuesta, reenviado = await _enviar(servicio)

        assert respuesta is not None and respuesta.resultado == "aceptado"
        assert reenviado is True
        assert len(conn.enviados) == 2
        assert servicio._reenvios == 1
        assert servicio._pendientes == {}

    asyncio.run(escenario())


def test_reenvio_repite_el_mismo_json_con_el_mismo_id():
    async def escenario():
        servicio, conn = _servicio([None, None])
        await _enviar(servicio)

        assert len(conn.enviados) == 2
        assert conn.enviados[0] == conn.enviados[1]
        assert conn.enviados[0] == {"tipo": "tarar", "id": conn.enviados[0]["id"], "lecturas": 30}

    asyncio.run(escenario())


def test_sin_ninguna_respuesta_espera_dos_veces_y_devuelve_none():
    async def escenario():
        servicio, conn = _servicio([None, None])
        inicio = time.monotonic()
        respuesta, reenviado = await _enviar(servicio)
        transcurrido = time.monotonic() - inicio

        assert respuesta is None
        assert reenviado is True
        assert len(conn.enviados) == 2
        assert servicio._reenvios == 1
        assert ESPERA * 2 <= transcurrido < ESPERA * 2 + 0.5
        assert servicio._pendientes == {}

    asyncio.run(escenario())


def test_respuesta_tardia_del_primer_envio_vale_durante_la_segunda_espera():
    async def escenario():
        servicio = ServicioPruebas(RepoMemoria(), reloj=lambda: 0.0, ahora=lambda: AHORA)
        conn = ConexionTardia([None, None])
        conn.servicio = servicio
        assert servicio.registrar_dispositivo(conn, presentacion()) is None

        respuesta, reenviado = await _enviar(servicio)

        assert respuesta is not None and respuesta.resultado == "aceptado"
        assert respuesta.id == conn.enviados[0]["id"]
        assert reenviado is True
        assert len(conn.enviados) == 2
        assert servicio._reenvios == 1
        assert servicio.estado()["descartadas_sin_prueba"] == 0

    asyncio.run(escenario())


def test_conexion_rota_en_el_primer_envio_devuelve_none_sin_reenvio():
    async def escenario():
        servicio, conn = _servicio(["rota"])
        respuesta, reenviado = await _enviar(servicio)

        assert respuesta is None
        assert reenviado is False
        assert len(conn.enviados) == 1
        assert servicio._reenvios == 0
        assert servicio._pendientes == {}

    asyncio.run(escenario())


def test_conexion_rota_en_el_reenvio_devuelve_none():
    async def escenario():
        servicio, conn = _servicio([None, "rota"])
        respuesta, _ = await _enviar(servicio)

        assert respuesta is None
        assert len(conn.enviados) == 2
        assert servicio._reenvios == 1
        assert servicio._pendientes == {}

    asyncio.run(escenario())


def test_sin_dispositivo_devuelve_none_sin_reenvio():
    async def escenario():
        servicio = ServicioPruebas(RepoMemoria(), reloj=lambda: 0.0, ahora=lambda: AHORA)
        respuesta, reenviado = await _enviar(servicio)

        assert respuesta is None
        assert reenviado is False
        assert servicio._reenvios == 0

    asyncio.run(escenario())


# ----- RF-06b: `detener` repetido -----

PRUEBA_NO_ACTIVA = {"resultado": "rechazado", "motivo": "prueba_no_activa"}


def test_detener_reenviado_con_prueba_no_activa_cuenta_como_confirmado(monkeypatch):
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_DETENER_S", ESPERA)

    async def escenario():
        # iniciar acepta; el primer detener pierde su respuesta; el reenvío dice prueba_no_activa
        servicio, conn = _servicio(["aceptado", None, PRUEBA_NO_ACTIVA])
        prueba_id = (await servicio.iniciar(1, 30))["prueba"]["id"]

        resultado = await servicio.detener(prueba_id)

        assert resultado["prueba"]["estado"] == "detenida"
        assert resultado["advertencias"] == []
        assert [msg["tipo"] for msg in conn.enviados] == ["iniciar", "detener", "detener"]
        assert conn.enviados[1] == conn.enviados[2]
        assert servicio._reenvios == 1

    asyncio.run(escenario())


def test_detener_sin_reenvio_con_prueba_no_activa_sigue_advirtiendo(monkeypatch):
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_DETENER_S", ESPERA)

    async def escenario():
        servicio, conn = _servicio(["aceptado", PRUEBA_NO_ACTIVA])
        prueba_id = (await servicio.iniciar(1, 30))["prueba"]["id"]

        resultado = await servicio.detener(prueba_id)

        assert resultado["advertencias"] == ["dispositivo_sin_confirmar_detener"]
        assert len(conn.enviados) == 2
        assert servicio._reenvios == 0

    asyncio.run(escenario())


def test_detener_reenviado_con_otro_rechazo_sigue_advirtiendo(monkeypatch):
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_DETENER_S", ESPERA)

    async def escenario():
        servicio, _ = _servicio(
            ["aceptado", None, {"resultado": "rechazado", "motivo": "prueba_distinta"}]
        )
        prueba_id = (await servicio.iniciar(1, 30))["prueba"]["id"]

        resultado = await servicio.detener(prueba_id)

        assert resultado["advertencias"] == ["dispositivo_sin_confirmar_detener"]

    asyncio.run(escenario())


def test_captura_con_detener_reenviado_sin_prueba_activa_no_avisa(monkeypatch, caplog):
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_DETENER_S", ESPERA)

    async def escenario():
        servicio, conn = _servicio(["aceptado", None, PRUEBA_NO_ACTIVA])
        with caplog.at_level(logging.WARNING, logger="app.acquisition.servicio"):
            await servicio.capturar(0.05)

        assert len(conn.enviados) == 3
        assert not any("no confirmó el fin" in r.getMessage() for r in caplog.records)

    asyncio.run(escenario())


# ----- RF-06c: `detener` tras un `iniciar` sin respuesta -----


def test_iniciar_sin_respuesta_envia_detener_con_su_id_sin_reenvio(monkeypatch):
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_INICIAR_S", ESPERA)

    async def escenario():
        servicio, repo, conn = _servicio_con_repo([None, None])
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)

        assert info.value.status == 504
        assert repo.registros[info.value.prueba_id]["estado"] == "fallida"
        assert [msg["tipo"] for msg in conn.enviados] == ["iniciar", "iniciar", "detener"]
        assert conn.enviados[2]["prueba_id"] == info.value.prueba_id

    asyncio.run(escenario())


def test_iniciar_sin_respuesta_no_espera_al_detener(monkeypatch):
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_INICIAR_S", ESPERA)
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_DETENER_S", 2.0)

    async def escenario():
        servicio, _, _ = _servicio_con_repo([None, None])
        inicio = time.monotonic()
        with pytest.raises(ErrorDominio):
            await servicio.iniciar(1, 30)
        assert time.monotonic() - inicio < ESPERA * 2 + 0.5

    asyncio.run(escenario())


def test_captura_sin_respuesta_envia_detener_con_su_id_sin_reenvio(monkeypatch):
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_INICIAR_S", ESPERA)

    async def escenario():
        servicio, conn = _servicio([None, None])
        with pytest.raises(ErrorDominio) as info:
            await servicio.capturar(0.05)

        assert info.value.status == 504
        assert [msg["tipo"] for msg in conn.enviados] == ["iniciar", "iniciar", "detener"]
        assert conn.enviados[2]["prueba_id"] == conn.enviados[0]["prueba_id"]

    asyncio.run(escenario())


def test_detener_de_rfc06c_que_falla_al_enviarse_no_lanza(monkeypatch):
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_INICIAR_S", ESPERA)

    async def escenario():
        servicio, _, conn = _servicio_con_repo([None, None, "rota"])
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.status == 504
        assert conn.enviados[2]["tipo"] == "detener"

    asyncio.run(escenario())


def test_respuesta_tardia_al_detener_de_rfc06c_no_cuenta_como_descarte(monkeypatch):
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_INICIAR_S", ESPERA)

    async def escenario():
        servicio, _, conn = _servicio_con_repo([None, None])
        with pytest.raises(ErrorDominio):
            await servicio.iniciar(1, 30)

        id_detener = conn.enviados[2]["id"]
        servicio.procesar_mensaje(
            json.dumps({"tipo": "respuesta", "id": id_detener, "resultado": "aceptado"})
        )

        assert servicio.estado()["descartadas_sin_prueba"] == 0

    asyncio.run(escenario())
