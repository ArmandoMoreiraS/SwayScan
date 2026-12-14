"""Tests de los mensajes del stream `/ws/stream` (spec 005, plan §3.1 y §3.2).

Datos SIMULADOS: las masas, posiciones, ceros y sensibilidades son inventados. Los crudos se
construyen con la mecánica simulada (`tests/mecanica_simulada.py`), no son medidas.
"""

import json
import time
from datetime import UTC, datetime

from app.domain.mensajes_stream import (
    CONTRATO_STREAM,
    ConversionPrueba,
    mensaje_dispositivo,
    mensaje_estado,
    mensaje_prueba_iniciada,
    mensaje_prueba_terminada,
)
from mecanica_simulada import CERO, SENS, crudo

from app.analysis.conversion import CRUDO_MAX, CRUDO_MIN, Modelo, convertir_muestra

# SIMULADO: modelo ideal (peso = Q, COP = posición estimada) para verificar la conversión sin ruido.
MODELO = Modelo(
    "polinomio_posicion_v1",
    dict(SENS),
    (1.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    (0.0, 250.0, 0.0),
    (0.0, 0.0, 250.0),
)
CELDAS_NOMBRE = ("C1", "C2", "C3", "C4")
INICIO = datetime(2026, 12, 13, 15, 0, 0, tzinfo=UTC)
FIN = datetime(2026, 12, 13, 15, 0, 10, tzinfo=UTC)
CONTADORES = {
    "recibidas": 100,
    "validas": 100,
    "descartadas": 0,
    "invalidas": 0,
    "fuera_de_orden": 0,
    "duplicadas": 0,
    "perdidas": 0,
    "frecuencia_hz": 10.0,
}


def prueba_a_dict(estado: str = "activa", fin: str | None = None) -> dict:
    """Objeto `prueba` como lo devuelve `SeguimientoPrueba.a_dict` (SIMULADO)."""
    return {
        "id": "3f2b0000-0000-4000-8000-000000000001",
        "condicion": 2,
        "duracion_s": 10.0,
        "estado": estado,
        "inicio": INICIO.isoformat(),
        "fin": fin,
        "origen": "simulado",
        "calibracion": "cal-3",
        "firmware": "simulador-0.2",
        "contrato_dispositivo": "1.0",
        "contadores": dict(CONTADORES),
        "calibracion_id": "cal-3",
        "cero_id": None,
        "cero_usado": None,
    }


def test_contrato_stream_es_1_0():
    assert CONTRATO_STREAM == "1.0"


def test_mensaje_dispositivo_tiene_las_claves_del_contrato():
    conectado = mensaje_dispositivo(True, "simulado", "fw")
    assert set(conectado) == {"tipo", "conectado", "origen", "firmware"}
    assert conectado["tipo"] == "dispositivo"
    desconectado = mensaje_dispositivo(False, None, None)
    assert set(desconectado) == {"tipo", "conectado", "origen", "firmware"}
    assert desconectado["conectado"] is False
    assert desconectado["origen"] is None
    assert desconectado["firmware"] is None


def test_mensaje_prueba_iniciada_tiene_las_claves_del_contrato():
    msg = mensaje_prueba_iniciada(prueba_a_dict(), "calibrada")
    assert set(msg) == {
        "tipo",
        "prueba_id",
        "condicion",
        "duracion_s",
        "inicio",
        "origen",
        "calibracion",
        "conversion",
    }
    assert msg["tipo"] == "prueba_iniciada"
    assert msg["prueba_id"] == prueba_a_dict()["id"]
    assert msg["conversion"] == "calibrada"


def test_mensaje_prueba_terminada_reutiliza_los_contadores():
    prueba = prueba_a_dict(estado="completada", fin=FIN.isoformat())
    msg = mensaje_prueba_terminada(prueba)
    assert set(msg) == {"tipo", "prueba_id", "estado", "fin", "contadores"}
    assert msg["tipo"] == "prueba_terminada"
    assert msg["estado"] == "completada"
    assert msg["contadores"] is prueba["contadores"]


def test_mensaje_estado_quita_el_tipo_de_la_prueba():
    disp = mensaje_dispositivo(True, "simulado", "fw")
    ini = mensaje_prueba_iniciada(prueba_a_dict(), "calibrada")
    msg = mensaje_estado(disp, ini)
    assert set(msg) == {"tipo", "contrato", "dispositivo", "prueba"}
    assert msg["tipo"] == "estado"
    assert msg["contrato"] == CONTRATO_STREAM
    assert "tipo" not in msg["prueba"]
    assert msg["prueba"]["prueba_id"] == ini["prueba_id"]
    # El mensaje de entrada no se modifica
    assert ini["tipo"] == "prueba_iniciada"


def test_mensaje_estado_sin_prueba_es_none():
    msg = mensaje_estado(mensaje_dispositivo(False, None, None), None)
    assert msg["prueba"] is None


def test_conversion_calibrada_coincide_con_convertir_muestra():
    conv = ConversionPrueba("p1", "simulado", MODELO, dict(CERO), None)
    casos = [(0, 0), (200, 200), (-200, -200), (200, -200)]
    for seq, (x, y) in enumerate(casos):
        celdas = crudo(9.072, x, y, perdida_centro=0.0)
        msg = conv.muestra(seq, 1000 + 100 * seq, celdas)
        esperado = convertir_muestra(celdas, CERO, MODELO)
        assert msg["peso_kg"] == esperado.peso_kg
        assert msg["cop_x_mm"] == esperado.cop_x_mm
        assert msg["cop_y_mm"] == esperado.cop_y_mm
        assert msg["saturada"] == esperado.saturada
        assert msg["celdas_saturadas"] == list(esperado.celdas_saturadas)
        assert msg["conversion"] == "calibrada"
        assert msg["cop_estado"] == "ok"
        assert msg["crudo"] is None
        assert msg["neto"] is None


def test_carga_insuficiente_sin_cop_con_peso_numerico():
    conv = ConversionPrueba("p1", "simulado", MODELO, dict(CERO), None)
    celdas = crudo(1.9, 0, 0, perdida_centro=0.0)
    msg = conv.muestra(0, 0, celdas)
    assert msg["cop_estado"] == "carga_insuficiente"
    assert msg["cop_x_mm"] is None
    assert msg["cop_y_mm"] is None
    assert isinstance(msg["peso_kg"], float)


def test_vacio_con_ruido_es_carga_insuficiente():
    conv = ConversionPrueba("p1", "simulado", MODELO, dict(CERO), None)
    # Crudo ligeramente por debajo del cero: Q ≤ 0
    celdas = {c: int(CERO[c]) - 50 for c in CELDAS_NOMBRE}
    msg = conv.muestra(0, 0, celdas)
    assert msg["cop_estado"] == "carga_insuficiente"
    assert msg["cop_x_mm"] is None
    assert isinstance(msg["peso_kg"], float)


def test_sin_calibracion_no_inventa_peso_ni_cop():
    conv = ConversionPrueba("p1", "simulado", None, None, None)
    celdas = {"C1": 120500, "C2": -84800, "C3": 40300, "C4": -14900}
    msg = conv.muestra(0, 0, celdas)
    assert conv.tipo == "sin_calibracion"
    assert msg["conversion"] == "sin_calibracion"
    assert msg["peso_kg"] is None
    assert msg["cop_x_mm"] is None
    assert msg["cop_y_mm"] is None
    assert msg["cop_estado"] == "sin_calibracion"
    assert msg["crudo"] == celdas
    assert msg["neto"] is None


def test_sin_calibracion_con_vacio_calcula_neto():
    vacio = {"C1": 120000.0, "C2": -85000.0, "C3": 40000.0, "C4": -15000.0}
    conv = ConversionPrueba("p1", "simulado", None, None, vacio)
    celdas = {"C1": 120500, "C2": -84800, "C3": 40300, "C4": -14900}
    msg = conv.muestra(0, 0, celdas)
    for c in CELDAS_NOMBRE:
        assert msg["neto"][c] == round(celdas[c] - vacio[c], 1)


def test_modelo_sin_cero_es_sin_calibracion():
    conv = ConversionPrueba("p1", "simulado", MODELO, None, None)
    assert conv.tipo == "sin_calibracion"
    msg = conv.muestra(0, 0, {c: 0 for c in CELDAS_NOMBRE})
    assert msg["cop_estado"] == "sin_calibracion"
    assert msg["peso_kg"] is None


def test_saturacion_en_ambos_extremos_y_sin_calibracion():
    cero_conv = ConversionPrueba("p1", "simulado", MODELO, dict(CERO), None)
    msg = cero_conv.muestra(0, 0, {"C1": 0, "C2": CRUDO_MAX, "C3": 0, "C4": 0})
    assert msg["saturada"] is True
    assert msg["celdas_saturadas"] == ["C2"]

    sin_cal = ConversionPrueba("p1", "simulado", None, None, None)
    msg = sin_cal.muestra(0, 0, {"C1": 0, "C2": 0, "C3": CRUDO_MIN, "C4": 0})
    assert msg["saturada"] is True
    assert msg["celdas_saturadas"] == ["C3"]

    msg = sin_cal.muestra(1, 100, {"C1": 0, "C2": CRUDO_MAX - 1, "C3": 0, "C4": 0})
    assert msg["saturada"] is False
    assert msg["celdas_saturadas"] == []


def test_tiempo_relativo_a_la_primera_muestra():
    conv = ConversionPrueba("p1", "simulado", None, None, None)
    celdas = {c: 0 for c in CELDAS_NOMBRE}
    tiempos = [conv.muestra(n, 5000 + 100 * n, celdas)["t_s"] for n in range(5)]
    assert tiempos == [0.0, 0.1, 0.2, 0.3, 0.4]


def test_precision_y_cop_solo_con_estado_ok():
    conv = ConversionPrueba("p1", "simulado", MODELO, dict(CERO), None)
    pesos = [0.5, 1.0, 1.9, 2.0, 4.536, 9.072]
    posiciones = [(0, 0), (200, 200), (-200, -200), (200, -200), (-200, 200)]
    for i, (masa, (x, y)) in enumerate(
        (m, p) for m in pesos for p in posiciones
    ):
        msg = conv.muestra(i, 100 * i, crudo(masa, x, y, perdida_centro=0.0))
        assert round(msg["peso_kg"], 3) == msg["peso_kg"]
        if msg["cop_estado"] != "ok":
            assert msg["cop_x_mm"] is None
            assert msg["cop_y_mm"] is None
        else:
            assert round(msg["cop_x_mm"], 1) == msg["cop_x_mm"]
            assert round(msg["cop_y_mm"], 1) == msg["cop_y_mm"]


def test_no_modifica_los_diccionarios_de_entrada():
    prueba = prueba_a_dict()
    copia = json.loads(json.dumps(prueba))
    mensaje_prueba_iniciada(prueba, "calibrada")
    mensaje_prueba_terminada(prueba)
    assert prueba == copia

    celdas = {"C1": 120500, "C2": -84800, "C3": 40300, "C4": -14900}
    vacio = {"C1": 120000.0, "C2": -85000.0, "C3": 40000.0, "C4": -15000.0}
    copia_celdas = dict(celdas)
    copia_vacio = dict(vacio)
    conv = ConversionPrueba("p1", "simulado", None, None, vacio)
    conv.muestra(0, 0, celdas)
    assert celdas == copia_celdas
    assert vacio == copia_vacio


def test_muestra_tiene_las_claves_del_contrato_y_es_json():
    conv = ConversionPrueba("p1", "simulado", MODELO, dict(CERO), None)
    msg = conv.muestra(7, 700, crudo(9.072, 0, 0, perdida_centro=0.0))
    assert set(msg) == {
        "tipo",
        "prueba_id",
        "seq",
        "t_ms",
        "t_s",
        "origen",
        "conversion",
        "peso_kg",
        "cop_x_mm",
        "cop_y_mm",
        "cop_estado",
        "saturada",
        "celdas_saturadas",
        "crudo",
        "neto",
    }
    assert msg["tipo"] == "muestra"
    assert msg["prueba_id"] == "p1"
    assert msg["seq"] == 7
    assert msg["t_ms"] == 700
    assert msg["origen"] == "simulado"
    texto = json.dumps(msg)
    assert json.loads(texto) == msg


def test_rendimiento_de_muestra():
    conv = ConversionPrueba("p1", "simulado", MODELO, dict(CERO), None)
    celdas = crudo(9.072, 50, -50, perdida_centro=0.0)
    maximo = 0.0
    inicio = time.perf_counter()
    for n in range(1000):
        t0 = time.perf_counter()
        conv.muestra(n, 100 * n, celdas)
        maximo = max(maximo, time.perf_counter() - t0)
    total = time.perf_counter() - inicio
    assert total < 1.0
    assert maximo < 0.010
