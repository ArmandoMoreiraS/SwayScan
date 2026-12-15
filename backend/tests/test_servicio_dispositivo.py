"""Tests del servicio: conexión del dispositivo, muestras sin prueba y estado (plan 002 §3.2, §3.4).

Se escribieron antes que `app/acquisition/servicio.py` (T08 → T09). Usan `RepoMemoria` y
`ConexionFalsa` de `falsos.py` y relojes inyectados: no hacen falta Docker ni PostgreSQL.
"""

import asyncio
import uuid
from datetime import UTC, datetime

from falsos import ConexionFalsa, RepoMemoria, muestra_json, presentacion

AHORA = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


def _servicio():
    # Import diferido: sin `servicio.py` (antes de T09) los tests se colectan y fallan, no se rompe la colección
    from app.acquisition.servicio import ServicioPruebas

    repo = RepoMemoria()
    servicio = ServicioPruebas(repo, reloj=lambda: 0.0, ahora=lambda: AHORA)
    return servicio, repo


def test_registrar_dispositivo_acepta_y_lo_muestra_en_estado():
    servicio, _ = _servicio()

    assert servicio.registrar_dispositivo(ConexionFalsa(), presentacion()) is None

    dispositivo = servicio.estado()["dispositivo"]
    assert dispositivo["conectado"] is True
    assert dispositivo["firmware"] == "simulador-0.1"
    assert dispositivo["origen"] == "simulado"
    assert "calibracion" not in dispositivo
    assert dispositivo["ultimo_vacio"] is None
    assert dispositivo["ultima_tara"] is None
    assert dispositivo["contrato"] == "1.0"
    assert dispositivo["conectado_desde"] is not None


def test_rechaza_version_de_contrato_incompatible():
    servicio, _ = _servicio()

    resultado = servicio.registrar_dispositivo(ConexionFalsa(), presentacion(contrato="2.0"))

    assert resultado == "version_contrato_incompatible"
    assert servicio.estado()["dispositivo"]["conectado"] is False


def test_rechaza_segunda_conexion_y_conserva_la_primera():
    servicio, _ = _servicio()
    primera = ConexionFalsa()
    segunda = ConexionFalsa()
    servicio.registrar_dispositivo(primera, presentacion())

    resultado = servicio.registrar_dispositivo(segunda, presentacion())

    assert resultado == "dispositivo_ya_conectado"
    assert servicio._dispositivo is primera
    assert servicio.estado()["dispositivo"]["conectado"] is True


def test_estado_sin_dispositivo_tiene_las_claves_de_la_especificacion():
    servicio, _ = _servicio()

    estado = servicio.estado()

    assert set(estado) == {"dispositivo", "prueba_activa", "descartadas_sin_prueba"}
    assert estado["dispositivo"]["conectado"] is False
    assert set(estado["dispositivo"]) == {
        "conectado",
        "firmware",
        "origen",
        "contrato",
        "conectado_desde",
        "ultima_tara",
        "ultimo_vacio",
        "reenvios",
    }
    assert estado["dispositivo"]["ultimo_vacio"] is None
    assert estado["dispositivo"]["reenvios"] == 0
    assert estado["prueba_activa"] is None
    assert estado["descartadas_sin_prueba"] == 0


def test_desconexion_de_otra_conexion_no_desconecta_al_dispositivo():
    servicio, _ = _servicio()
    servicio.registrar_dispositivo(ConexionFalsa(), presentacion())

    asyncio.run(servicio.dispositivo_desconectado(ConexionFalsa()))

    assert servicio.estado()["dispositivo"]["conectado"] is True


def test_muestra_sin_prueba_activa_se_descarta_sin_registrarla():
    servicio, repo = _servicio()
    servicio.registrar_dispositivo(ConexionFalsa(), presentacion())

    servicio.procesar_mensaje(muestra_json(str(uuid.uuid4()), 0))

    assert servicio.estado()["descartadas_sin_prueba"] == 1
    assert repo.registros == {}


def test_json_invalido_y_tipo_desconocido_se_cuentan_sin_excepcion():
    servicio, _ = _servicio()

    servicio.procesar_mensaje("esto no es json")
    servicio.procesar_mensaje('{"tipo": "desconocido"}')

    assert servicio.estado()["descartadas_sin_prueba"] == 2


def test_resumen_de_descartes_sin_descartes_es_none():
    servicio, _ = _servicio()

    assert servicio.resumen_descartes() is None


def test_resumen_de_descartes_agrega_veinte_descartes_en_una_sola_cadena():
    servicio, _ = _servicio()
    for _ in range(20):
        servicio.procesar_mensaje("basura")

    resumen = servicio.resumen_descartes()

    assert isinstance(resumen, str)
    assert "20" in resumen
    # Sin descartes nuevos desde la última llamada, no se repite el aviso
    assert servicio.resumen_descartes() is None
