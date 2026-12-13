"""Tests del control de la prueba: iniciar, detener, temporizador, tarar y arranque (plan 002 §3.2, §3.4).

Se escribieron antes que la parte 2 de `app/acquisition/servicio.py` (T10 → T11). Usan
`asyncio.run(...)` (no hay pytest-asyncio), `RepoMemoria` y `ConexionFalsa` de `falsos.py`.
"""

import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from falsos import ConexionFalsa, RepoMemoria, muestra_json, presentacion

from app.acquisition import servicio as modulo_servicio
from app.acquisition.servicio import ServicioPruebas
from app.domain.errores import ErrorDominio

AHORA = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


def _listo(auto: str | None = "aceptado"):
    """Servicio con un dispositivo conectado que contesta según `auto`."""
    repo = RepoMemoria()
    servicio = ServicioPruebas(repo, reloj=lambda: 0.0, ahora=lambda: AHORA)
    conn = ConexionFalsa(auto=auto)
    conn.servicio = servicio
    assert servicio.registrar_dispositivo(conn, presentacion()) is None
    return servicio, repo, conn


def _sin_dispositivo():
    repo = RepoMemoria()
    return ServicioPruebas(repo, reloj=lambda: 0.0, ahora=lambda: AHORA), repo


def test_iniciar_crea_la_prueba_y_envia_el_comando():
    async def escenario():
        servicio, repo, conn = _listo()
        resultado = await servicio.iniciar(1, 30)
        prueba = resultado["prueba"]

        assert prueba["estado"] == "activa"
        assert prueba["origen"] == "simulado"
        assert len(repo.registros) == 1
        assert repo.registros[prueba["id"]]["estado"] == "activa"
        assert conn.enviados[0]["tipo"] == "iniciar"
        assert conn.enviados[0]["prueba_id"] == prueba["id"]
        assert servicio.estado()["prueba_activa"]["id"] == prueba["id"]

    asyncio.run(escenario())


def test_iniciar_sin_dispositivo_falla_con_409():
    async def escenario():
        servicio, repo = _sin_dispositivo()
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "dispositivo_no_conectado"
        assert info.value.status == 409
        assert repo.registros == {}

    asyncio.run(escenario())


def test_iniciar_con_postgres_caido_falla_con_503_sin_comandos():
    async def escenario():
        servicio, repo, conn = _listo()
        repo.falla_crear = True
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "postgres_no_disponible"
        assert info.value.status == 503
        assert conn.enviados == []

    asyncio.run(escenario())


def test_segundo_iniciar_falla_con_prueba_activa():
    async def escenario():
        servicio, repo, _ = _listo()
        primera = (await servicio.iniciar(1, 30))["prueba"]["id"]
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(2, 30)
        assert info.value.codigo == "prueba_activa"
        assert info.value.status == 409
        assert info.value.prueba_id == primera
        assert len(repo.registros) == 1

    asyncio.run(escenario())


def test_dos_iniciar_simultaneos_solo_uno_gana():
    async def escenario():
        servicio, repo, _ = _listo()
        resultados = await asyncio.gather(
            servicio.iniciar(1, 30), servicio.iniciar(1, 30), return_exceptions=True
        )
        exitos = [r for r in resultados if isinstance(r, dict)]
        errores = [r for r in resultados if isinstance(r, ErrorDominio)]
        assert len(exitos) == 1
        assert len(errores) == 1
        assert len(repo.registros) == 1

    asyncio.run(escenario())


def test_rechazo_del_dispositivo_falla_con_502_y_registra_fallida():
    async def escenario():
        servicio, repo, _ = _listo(auto="rechazado")
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "dispositivo_rechazo"
        assert info.value.status == 502
        assert info.value.prueba_id is not None
        assert repo.registros[info.value.prueba_id]["estado"] == "fallida"
        assert servicio.estado()["prueba_activa"] is None

    asyncio.run(escenario())


def test_sin_respuesta_del_dispositivo_falla_con_504(monkeypatch):
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_INICIAR_S", 0.2)

    async def escenario():
        servicio, repo, _ = _listo(auto=None)
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "dispositivo_sin_respuesta"
        assert info.value.status == 504
        assert repo.registros[info.value.prueba_id]["estado"] == "fallida"

    asyncio.run(escenario())


def test_detener_con_muestras_previas_registra_contadores_y_descarta_lo_posterior():
    async def escenario():
        servicio, repo, conn = _listo()
        prueba_id = (await servicio.iniciar(1, 30))["prueba"]["id"]
        for seq in range(3):
            servicio.procesar_mensaje(muestra_json(prueba_id, seq, t_ms=seq * 100))

        resultado = await servicio.detener(prueba_id)

        assert resultado["prueba"]["estado"] == "detenida"
        assert resultado["prueba"]["fin"] is not None
        assert resultado["prueba"]["contadores"]["validas"] == 3
        assert resultado["advertencias"] == []
        assert repo.registros[prueba_id]["estado"] == "detenida"
        assert repo.registros[prueba_id]["contadores"]["validas"] == 3
        assert conn.enviados[-1]["tipo"] == "detener"

        servicio.procesar_mensaje(muestra_json(prueba_id, 3))
        assert servicio.estado()["descartadas_sin_prueba"] == 1

    asyncio.run(escenario())


def test_detener_sin_prueba_activa_falla_con_409():
    async def escenario():
        servicio, _, _ = _listo()
        with pytest.raises(ErrorDominio) as info:
            await servicio.detener(str(uuid.uuid4()))
        assert info.value.codigo == "prueba_no_activa"
        assert info.value.status == 409

    asyncio.run(escenario())


def test_detener_con_otro_id_no_cierra_la_prueba_activa():
    async def escenario():
        servicio, _, _ = _listo()
        prueba_id = (await servicio.iniciar(1, 30))["prueba"]["id"]
        with pytest.raises(ErrorDominio) as info:
            await servicio.detener(str(uuid.uuid4()))
        assert info.value.codigo == "prueba_no_activa"
        assert servicio.estado()["prueba_activa"]["id"] == prueba_id

    asyncio.run(escenario())


def test_temporizador_completa_la_prueba_y_envia_detener():
    async def escenario():
        servicio, repo, conn = _listo()
        prueba_id = (await servicio.iniciar(2, 0.2))["prueba"]["id"]
        await asyncio.sleep(0.5)

        assert repo.registros[prueba_id]["estado"] == "completada"
        assert any(msg["tipo"] == "detener" for msg in conn.enviados)
        assert servicio.estado()["prueba_activa"] is None

    asyncio.run(escenario())


def test_desconexion_con_prueba_activa_la_interrumpe():
    async def escenario():
        servicio, repo, conn = _listo()
        prueba_id = (await servicio.iniciar(1, 30))["prueba"]["id"]

        await servicio.dispositivo_desconectado(conn)

        assert repo.registros[prueba_id]["estado"] == "interrumpida"
        assert servicio.estado()["dispositivo"]["conectado"] is False
        assert servicio.estado()["prueba_activa"] is None
        assert [msg["tipo"] for msg in conn.enviados] == ["iniciar"]

    asyncio.run(escenario())


def test_detener_sin_confirmacion_del_dispositivo_advierte(monkeypatch):
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_DETENER_S", 0.2)

    async def escenario():
        servicio, _repo, conn = _listo()
        prueba_id = (await servicio.iniciar(1, 30))["prueba"]["id"]
        conn.auto = None  # el dispositivo deja de contestar antes de `detener`

        resultado = await servicio.detener(prueba_id)

        assert resultado["prueba"]["estado"] == "detenida"
        assert "dispositivo_sin_confirmar_detener" in resultado["advertencias"]

    asyncio.run(escenario())


def test_detener_con_registro_no_cerrado_advierte():
    async def escenario():
        servicio, repo, _ = _listo()
        prueba_id = (await servicio.iniciar(1, 30))["prueba"]["id"]
        repo.falla_cerrar = True

        resultado = await servicio.detener(prueba_id)

        assert "registro_no_cerrado" in resultado["advertencias"]

    asyncio.run(escenario())


def test_caida_de_postgres_durante_la_prueba_no_para_las_muestras():
    async def escenario():
        servicio, repo, _ = _listo()
        prueba_id = (await servicio.iniciar(1, 30))["prueba"]["id"]
        repo.falla_crear = True
        for seq in range(3):
            servicio.procesar_mensaje(muestra_json(prueba_id, seq))

        assert servicio.estado()["prueba_activa"]["contadores"]["validas"] == 3

    asyncio.run(escenario())


def test_tarar_con_dispositivo_responde_terminado():
    async def escenario():
        servicio, _, _ = _listo()
        resultado = await servicio.tarar()
        assert resultado["resultado"] == "terminado"
        assert resultado["ultima_tara"] is not None
        assert servicio.estado()["dispositivo"]["ultima_tara"] is not None

    asyncio.run(escenario())


def test_tarar_con_prueba_activa_falla_sin_enviar_comando():
    async def escenario():
        servicio, _, conn = _listo()
        await servicio.iniciar(1, 30)
        with pytest.raises(ErrorDominio) as info:
            await servicio.tarar()
        assert info.value.codigo == "prueba_activa"
        assert info.value.status == 409
        assert all(msg["tipo"] != "tarar" for msg in conn.enviados)

    asyncio.run(escenario())


def test_tarar_sin_dispositivo_falla_con_409():
    async def escenario():
        servicio, _ = _sin_dispositivo()
        with pytest.raises(ErrorDominio) as info:
            await servicio.tarar()
        assert info.value.codigo == "dispositivo_no_conectado"
        assert info.value.status == 409

    asyncio.run(escenario())


def test_tarar_sin_respuesta_falla_con_504(monkeypatch):
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_TARA_S", 0.2)

    async def escenario():
        servicio, _, _ = _listo(auto=None)
        with pytest.raises(ErrorDominio) as info:
            await servicio.tarar()
        assert info.value.codigo == "dispositivo_sin_respuesta"
        assert info.value.status == 504

    asyncio.run(escenario())


VACIO_ESPERADO = {"C1": 120000.4, "C2": -84999.6, "C3": 40000.2, "C4": -15000.1}


def _listo_con_origen(origen: str):
    """Servicio con un dispositivo de origen `origen` (la presentación no lleva calibración)."""
    repo = RepoMemoria()
    servicio = ServicioPruebas(repo, reloj=lambda: 0.0, ahora=lambda: AHORA)
    conn = ConexionFalsa(auto="aceptado")
    conn.servicio = servicio
    assert servicio.registrar_dispositivo(conn, presentacion(origen=origen)) is None
    return servicio, repo, conn


def test_iniciar_simulado_registra_calibracion_simulada():
    async def escenario():
        servicio, repo, _ = _listo_con_origen("simulado")
        prueba = (await servicio.iniciar(1, 30))["prueba"]

        prueba_id = prueba["id"]
        assert repo.registros[prueba_id]["calibracion"] == "SIMULADO"
        assert servicio.estado()["prueba_activa"]["calibracion"] == "SIMULADO"

    asyncio.run(escenario())


def test_iniciar_real_registra_sin_calibracion():
    async def escenario():
        servicio, repo, _ = _listo_con_origen("real")
        prueba_id = (await servicio.iniciar(1, 30))["prueba"]["id"]

        assert repo.registros[prueba_id]["calibracion"] == "sin_calibracion"
        assert servicio.estado()["prueba_activa"]["calibracion"] == "sin_calibracion"

    asyncio.run(escenario())


def test_tarar_ok_pide_lecturas_devuelve_y_guarda_el_vacio():
    async def escenario():
        servicio, _, conn = _listo()
        resultado = await servicio.tarar()

        comando_tarar = next(msg for msg in conn.enviados if msg["tipo"] == "tarar")
        assert comando_tarar["lecturas"] == 30
        assert modulo_servicio.LECTURAS_TARA == 30
        assert resultado["resultado"] == "terminado"
        assert resultado["vacio_crudo"] == VACIO_ESPERADO
        assert resultado["lecturas"] == 30
        estado = servicio.estado()["dispositivo"]
        assert estado["ultimo_vacio"] == {"vacio_crudo": VACIO_ESPERADO, "lecturas": 30}
        assert "calibracion" not in estado

    asyncio.run(escenario())


def test_tarar_terminado_sin_vacio_falla_502_y_no_guarda():
    async def escenario():
        servicio, _, conn = _listo()
        conn.tara_con_vacio = False
        with pytest.raises(ErrorDominio) as info:
            await servicio.tarar()
        assert info.value.codigo == "dispositivo_rechazo"
        assert info.value.status == 502
        estado = servicio.estado()["dispositivo"]
        assert estado["ultimo_vacio"] is None
        assert estado["ultima_tara"] is None

    asyncio.run(escenario())


def test_tarar_rechazado_falla_502():
    async def escenario():
        servicio, _, conn = _listo()
        conn.tara_resultado = "rechazado"
        with pytest.raises(ErrorDominio) as info:
            await servicio.tarar()
        assert info.value.codigo == "dispositivo_rechazo"
        assert info.value.status == 502

    asyncio.run(escenario())


def test_tara_fallida_tras_una_valida_conserva_el_vacio_anterior():
    async def escenario():
        servicio, _, conn = _listo()
        await servicio.tarar()
        antes = servicio.estado()["dispositivo"]

        conn.tara_con_vacio = False
        with pytest.raises(ErrorDominio) as info:
            await servicio.tarar()
        assert info.value.status == 502

        despues = servicio.estado()["dispositivo"]
        assert despues["ultimo_vacio"] == antes["ultimo_vacio"]
        assert despues["ultima_tara"] == antes["ultima_tara"]

    asyncio.run(escenario())


def test_arrancar_interrumpe_las_pruebas_huerfanas():
    async def escenario():
        servicio, repo, _ = _listo()
        id_huerfana, _ = repo.crear(1, 30, "simulado", "SIMULADO", "simulador-0.1", "1.0")

        await servicio.arrancar()

        assert repo.registros[id_huerfana]["estado"] == "interrumpida"

    asyncio.run(escenario())


def test_arrancar_no_propaga_el_error_del_repositorio():
    async def escenario():
        servicio, repo, _ = _listo()

        def fallo():
            raise RuntimeError("pg caida")

        repo.cerrar_huerfanas = fallo
        await servicio.arrancar()  # no debe lanzar

    asyncio.run(escenario())
