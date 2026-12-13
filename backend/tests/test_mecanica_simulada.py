"""Tests de la mecánica SIMULADA del simulador del ESP32 (spec 003, plan §3.5, tarea T30).

**SIMULADO:** todos los valores (cero, sensibilidades, pérdida en el centro, factores, deriva y ruido) son
inventados. Se compara el simulador (`scripts/simulador_esp32.py`) con la copia independiente de las fórmulas
en `mecanica_simulada.py`, y se comprueba que el modo por defecto sigue siendo la senoidal de la 002.
"""

import importlib.util
import sys
from pathlib import Path

import pytest
from mecanica_simulada import CERO
from mecanica_simulada import crudo as crudo_referencia

RAIZ = Path(__file__).resolve().parents[2]


def _cargar_simulador():
    """Carga `scripts/simulador_esp32.py` desde la raíz del repositorio (no es un paquete importable)."""
    ruta = RAIZ / "scripts" / "simulador_esp32.py"
    spec = importlib.util.spec_from_file_location("simulador_esp32_pruebas", ruta)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo
    spec.loader.exec_module(modulo)
    return modulo


SIM = _cargar_simulador()

# SIMULADO: posiciones de ajuste (20lb = 9.072 kg) y de validación (plan 003 §3.1).
POSICIONES_AJUSTE = [
    (-200, 200), (0, 200), (200, 200), (200, 0), (0, 0), (-200, 0), (-200, -200), (0, -200), (200, -200),
]
POSICIONES_VALIDACION = [(-100, 100), (100, 100), (100, -100), (-100, -100)]
MASA_20LB = 9.072
MASA_10LB = 4.536
PUNTOS = [(MASA_20LB, x, y) for x, y in POSICIONES_AJUSTE + POSICIONES_VALIDACION] + [(MASA_10LB, 0, 0)]


def test_mecanica_sin_ruido_coincide_con_la_referencia_en_14_puntos():
    mecanica = SIM.Mecanica(ruido_cuentas=0.0)
    for masa, x, y in PUNTOS:
        assert mecanica.crudo(0, (masa, x, y)) == crudo_referencia(masa, x, y)


def test_sin_carga_sin_ruido_y_sin_deriva_da_el_cero():
    mecanica = SIM.Mecanica(ruido_cuentas=0.0)
    assert mecanica.crudo(0, None) == CERO
    assert mecanica.crudo(123.4, None) == CERO


def test_factor_de_celda_solo_cambia_esa_celda():
    sim = SIM.Simulador("ws://127.0.0.1:8000/ws/dispositivo")
    sim.configurar(ruido_cuentas=0.0)
    sim.cambiar_mecanica(factor_celda={"C1": 1.25})
    assert sim.mecanica.factor_celda == {"C1": 1.25, "C2": 1.0, "C3": 1.0, "C4": 1.0}
    for masa, x, y in PUNTOS:
        obtenido = sim.mecanica.crudo(0, (masa, x, y))
        esperado = crudo_referencia(masa, x, y, factor_celda={"C1": 1.25, "C2": 1.0, "C3": 1.0, "C4": 1.0})
        assert obtenido == esperado
        assert obtenido["C2"] == crudo_referencia(masa, x, y)["C2"]
        assert obtenido["C3"] == crudo_referencia(masa, x, y)["C3"]
        assert obtenido["C4"] == crudo_referencia(masa, x, y)["C4"]


def test_modo_por_defecto_sigue_siendo_la_senoidal_de_la_002():
    sim = SIM.Simulador("ws://127.0.0.1:8000/ws/dispositivo")
    assert sim.senal == "senoidal"
    primera = sim._muestra("00000000-0000-0000-0000-000000000001", 0, 0)["celdas_crudo"]
    assert primera == {"C1": 330000, "C2": -289750, "C3": 265000, "C4": -209750}
    assert SIM.Simulador._celdas_crudo(0.0) == primera


def test_colocar_pesa_pasa_a_mecanica_y_la_muestra_refleja_la_carga():
    sim = SIM.Simulador("ws://127.0.0.1:8000/ws/dispositivo")
    sim.configurar(ruido_cuentas=0.0)
    sim.colocar_pesa(MASA_20LB, 200, 200)
    assert sim.senal == "mecanica"
    assert sim._celdas_actuales(0) == crudo_referencia(MASA_20LB, 200, 200)


def test_quitar_pesa_deja_el_cero():
    sim = SIM.Simulador("ws://127.0.0.1:8000/ws/dispositivo")
    sim.configurar(ruido_cuentas=0.0)
    sim.colocar_pesa(MASA_20LB, 0, 0)
    sim.quitar_pesa()
    assert sim.senal == "mecanica"
    assert sim._celdas_actuales(0) == CERO


def test_persona_simulada_oscila_alrededor_de_10_menos_5():
    sim = SIM.Simulador("ws://127.0.0.1:8000/ws/dispositivo")
    sim.colocar_persona(70.0)
    masa, x, y = sim._carga_en(0.0)
    assert masa == 70.0
    assert (x, y) == pytest.approx((10.0, 10.0))
    # Con seno = 1 (t = 1/(4·0.3) s), x vale 10 + 15 = 25 mm.
    _, x_pico, _ = sim._carga_en(1 / (4 * 0.3))
    assert x_pico == pytest.approx(25.0)


def test_deriva_del_cero_y_vacio_de_tarar_en_mecanica():
    mecanica = SIM.Mecanica(ruido_cuentas=0.0, deriva_cuentas_por_s={"C1": 400.0, "C2": 0.0, "C3": 0.0, "C4": 0.0})
    assert mecanica.crudo(2.0, None)["C1"] == 120000 + 800
    assert mecanica.vacio(2.0) == {"C1": 120800.0, "C2": -85000.0, "C3": 40000.0, "C4": -15000.0}


def test_ruido_con_semilla_fija_es_reproducible():
    primera = SIM.Mecanica(ruido_cuentas=15.0)
    segunda = SIM.Mecanica(ruido_cuentas=15.0)
    serie_1 = [primera.crudo(0, None) for _ in range(5)]
    serie_2 = [segunda.crudo(0, None) for _ in range(5)]
    assert serie_1 == serie_2
    assert any(muestra != CERO for muestra in serie_1)


def test_cuentas_se_recortan_al_rango_de_24_bits():
    mecanica = SIM.Mecanica(cero={**CERO, "C1": 9000000}, ruido_cuentas=0.0)
    assert mecanica.crudo(0, None)["C1"] == SIM.CRUDO_MAX


def test_cambiar_mecanica_y_configurar_rechazan_campos_desconocidos():
    sim = SIM.Simulador("ws://127.0.0.1:8000/ws/dispositivo")
    with pytest.raises(ValueError):
        sim.cambiar_mecanica(inventado=1)
    with pytest.raises(ValueError):
        sim.configurar(factor_celda={"C1": 2.0})
