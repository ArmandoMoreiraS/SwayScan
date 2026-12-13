"""Tests de cero y conversión cruda → kg y COP (spec 003, plan §3.1 y §3.4).

Datos SIMULADOS: sensibilidades, ceros y masas son inventados. Los crudos de los casos se
construyen con el propio modelo ideal (`c_i = cero_i + s_i·masa·φ_i(x,y)`), no son medidas.
"""

import gc
import time

import pytest

from app.analysis.cero import cero_desde_lecturas, cero_efectivo
from app.analysis.conversion import (
    CRUDO_MAX,
    CRUDO_MIN,
    Modelo,
    convertir_exacto,
    convertir_muestra,
    convertir_serie,
    saturadas,
)
from app.analysis.geometria import CELDAS, pesos_estaticos

# SIMULADO: valores inventados para los tests.
MASA = 9.072  # kg
SENSIBILIDAD = {"C1": 21000, "C2": -19500, "C3": 22500, "C4": -20500}
CERO = {"C1": 1000, "C2": -2000, "C3": 3000, "C4": -4000}

MODELO_IDEAL = Modelo(
    tipo="polinomio_posicion_v1",
    sensibilidad=SENSIBILIDAD,
    coef_peso=(1, 0, 0, 0, 0, 0),
    coef_x=(0, 250, 0),
    coef_y=(0, 0, 250),
)


def crudo_para(x: float, y: float, masa: float = MASA, exacto: bool = False) -> dict[str, float]:
    """Crudos que produce una masa `masa` en (x, y) con el modelo ideal (SIMULADO).

    Con `exacto=True` no se redondean (solo para casos en el límite exacto de 2.0 kg).
    """
    phi = pesos_estaticos(x, y)
    if exacto:
        return {c: CERO[c] + SENSIBILIDAD[c] * masa * phi[c] for c in CELDAS}
    return {c: round(CERO[c] + SENSIBILIDAD[c] * masa * phi[c]) for c in CELDAS}


PUNTOS_CASO = [
    (0, 0),  # centro
    (200, 200), (200, -200), (-200, 200), (-200, -200),  # esquinas
    (0, 200), (0, -200), (200, 0), (-200, 0),  # puntos medios
]


@pytest.mark.parametrize("x, y", PUNTOS_CASO)
def test_peso_y_cop_se_recuperan_en_centro_esquinas_y_medios(x, y):
    r = convertir_exacto(crudo_para(x, y), CERO, MODELO_IDEAL)
    assert r.peso_kg == pytest.approx(MASA, abs=0.001)
    assert r.cop_x_mm == pytest.approx(x, abs=0.1)
    assert r.cop_y_mm == pytest.approx(y, abs=0.1)


@pytest.mark.parametrize(
    "x, y, celda",
    [(200, -200, "C1"), (200, 200, "C2"), (-200, 200, "C3"), (-200, -200, "C4")],
)
def test_cuadrantes_junto_a_cada_celda(x, y, celda):
    r = convertir_muestra(crudo_para(x, y), CERO, MODELO_IDEAL)
    assert max(r.kg_celdas, key=r.kg_celdas.get) == celda
    assert (r.cop_x_mm > 0) == (x > 0)
    assert (r.cop_y_mm > 0) == (y > 0)


@pytest.mark.parametrize("x, y", PUNTOS_CASO)
def test_kg_por_celda_suman_el_peso(x, y):
    r = convertir_muestra(crudo_para(x, y), CERO, MODELO_IDEAL)
    assert sum(r.kg_celdas.values()) == pytest.approx(r.peso_kg, abs=0.002)


def test_carga_de_1_9_kg_no_tiene_cop_pero_no_falla():
    r = convertir_exacto(crudo_para(100, 100, masa=1.9), CERO, MODELO_IDEAL)
    assert r.cop_x_mm is None
    assert r.cop_y_mm is None
    assert r.peso_kg == pytest.approx(1.9, abs=1e-3)


def test_carga_de_2_0_kg_tiene_cop_numerico():
    # Margen de 1e-6 kg por el error de coma flotante de la suma de las q_i (no es un cambio real de masa).
    r = convertir_exacto(crudo_para(100, 100, masa=2.0 + 1e-6, exacto=True), CERO, MODELO_IDEAL)
    assert r.cop_x_mm == pytest.approx(100, abs=0.1)
    assert r.cop_y_mm == pytest.approx(100, abs=0.1)


def test_sensibilidades_negativas_y_todas_negativas_dan_el_mismo_peso():
    # Las sensibilidades de C2 y C4 ya son negativas en el caso base; aquí se invierten todas.
    sens_neg = {c: -s for c, s in SENSIBILIDAD.items()}
    modelo_neg = Modelo(
        "polinomio_posicion_v1", sens_neg, (1, 0, 0, 0, 0, 0), (0, 250, 0), (0, 0, 250)
    )
    phi = pesos_estaticos(100, -50)
    crudo = {c: round(CERO[c] + sens_neg[c] * MASA * phi[c]) for c in CELDAS}
    r = convertir_exacto(crudo, CERO, modelo_neg)
    assert r.peso_kg == pytest.approx(MASA, abs=1e-3)
    assert r.cop_x_mm == pytest.approx(100, abs=0.1)
    assert r.cop_y_mm == pytest.approx(-50, abs=0.1)


def test_saturacion_en_maximo_se_detecta_y_se_lista():
    crudo = crudo_para(0, 0)
    crudo["C1"] = CRUDO_MAX
    r = convertir_muestra(crudo, CERO, MODELO_IDEAL)
    assert r.saturada is True
    assert r.celdas_saturadas == ("C1",)


def test_saturacion_en_minimo_se_detecta_y_se_lista():
    crudo = crudo_para(0, 0)
    crudo["C3"] = CRUDO_MIN
    r = convertir_muestra(crudo, CERO, MODELO_IDEAL)
    assert r.saturada is True
    assert r.celdas_saturadas == ("C3",)


def test_justo_debajo_del_maximo_no_satura():
    crudo = crudo_para(0, 0)
    crudo["C2"] = CRUDO_MAX - 1
    r = convertir_muestra(crudo, CERO, MODELO_IDEAL)
    assert r.saturada is False
    assert r.celdas_saturadas == ()


def test_saturadas_funcion_directa():
    assert saturadas({"C1": CRUDO_MAX, "C2": 0, "C3": CRUDO_MIN, "C4": CRUDO_MAX - 1}) == ("C1", "C3")
    assert saturadas({c: 0 for c in CELDAS}) == ()


def test_determinismo_dos_llamadas_iguales():
    crudo = crudo_para(150, -80)
    a = convertir_muestra(crudo, CERO, MODELO_IDEAL)
    b = convertir_muestra(crudo, CERO, MODELO_IDEAL)
    assert a == b


def test_los_crudos_de_entrada_no_se_modifican():
    crudo = crudo_para(50, 50)
    cero = dict(CERO)
    antes_crudo, antes_cero = dict(crudo), dict(cero)
    convertir_muestra(crudo, cero, MODELO_IDEAL)
    convertir_exacto(crudo, cero, MODELO_IDEAL)
    assert crudo == antes_crudo
    assert cero == antes_cero


def test_redondeo_en_convertir_muestra():
    r = convertir_muestra(crudo_para(123, -45, masa=9.0724), CERO, MODELO_IDEAL)
    assert r.peso_kg == round(r.peso_kg, 3)
    assert r.cop_x_mm == round(r.cop_x_mm, 1)
    assert r.cop_y_mm == round(r.cop_y_mm, 1)
    for kg in r.kg_celdas.values():
        assert kg == round(kg, 3)


def test_convertir_exacto_no_redondea():
    # SIMULADO: masa de 9.0724 kg; el redondeo a 3 decimales daría 9.072.
    r = convertir_exacto(crudo_para(0, 0, masa=9.0724), CERO, MODELO_IDEAL)
    assert r.peso_kg != round(r.peso_kg, 3)
    assert r.peso_kg == pytest.approx(9.0724, abs=1e-4)


def test_vacio_con_ruido_negativo_da_cop_none_y_peso_igual_a_q():
    # Q ≤ 0: solo C1 queda por debajo del cero (ruido). SIMULADO.
    crudo = {c: CERO[c] for c in CELDAS}
    crudo["C1"] = CERO["C1"] - 1000
    q1 = -1000 / SENSIBILIDAD["C1"]
    r = convertir_exacto(crudo, CERO, MODELO_IDEAL)
    assert r.cop_x_mm is None
    assert r.cop_y_mm is None
    assert r.peso_kg == pytest.approx(q1, abs=1e-12)
    assert r.kg_celdas["C1"] == pytest.approx(q1, abs=1e-12)


def test_convertir_serie_de_cinco_muestras_da_cinco_resultados():
    muestras = [crudo_para(x, 0) for x in (-200, -100, 0, 100, 200)]
    resultados = convertir_serie(muestras, CERO, MODELO_IDEAL)
    assert len(resultados) == 5
    assert resultados[2].cop_x_mm == pytest.approx(0, abs=0.1)


def test_modelo_a_dict_y_desde_dict_ida_y_vuelta():
    d = MODELO_IDEAL.a_dict()
    assert isinstance(d["coef_peso"], list)
    assert isinstance(d["coef_x"], list)
    assert Modelo.desde_dict(d) == MODELO_IDEAL


def test_resultado_a_dict_incluye_todos_los_campos():
    r = convertir_muestra(crudo_para(0, 0), CERO, MODELO_IDEAL)
    d = r.a_dict()
    assert set(d) == {
        "peso_kg",
        "kg_celdas",
        "cop_x_mm",
        "cop_y_mm",
        "saturada",
        "celdas_saturadas",
    }


def test_cero_desde_lecturas_es_la_media_por_celda():
    # SIMULADO: tres lecturas de cero.
    lecturas = [
        {"C1": 1000, "C2": -2000, "C3": 3000, "C4": -4000},
        {"C1": 1003, "C2": -2003, "C3": 3003, "C4": -4003},
        {"C1": 1006, "C2": -2006, "C3": 3006, "C4": -4006},
    ]
    cero = cero_desde_lecturas(lecturas)
    assert cero == pytest.approx({"C1": 1003, "C2": -2003, "C3": 3003, "C4": -4003})


def test_cero_efectivo_solo_anterior():
    ant = {"C1": 1000.0, "C2": -2000.0, "C3": 3000.0, "C4": -4000.0}
    cero, fuente = cero_efectivo(ant)
    assert cero == ant
    assert fuente == "anterior"


def test_cero_efectivo_con_posterior_promedia():
    ant = {"C1": 1000.0, "C2": -2000.0, "C3": 3000.0, "C4": -4000.0}
    post = {"C1": 1010.0, "C2": -2030.0, "C3": 3000.0, "C4": -4010.0}
    cero, fuente = cero_efectivo(ant, post)
    assert cero == pytest.approx({"C1": 1005.0, "C2": -2015.0, "C3": 3000.0, "C4": -4005.0})
    assert fuente == "promedio"


def _maximo_por_llamada(muestras) -> tuple[float, float]:
    """Tiempo total y máximo por llamada de `convertir_muestra`, con calentamiento y sin GC.

    Desactivar el GC evita que una pausa del recolector se cuente como lentitud de la conversión.
    """
    for m in muestras[:50]:
        convertir_muestra(m, CERO, MODELO_IDEAL)
    gc.disable()
    try:
        inicio = time.perf_counter()
        maximo = 0.0
        for m in muestras:
            t0 = time.perf_counter()
            convertir_muestra(m, CERO, MODELO_IDEAL)
            maximo = max(maximo, time.perf_counter() - t0)
        total = time.perf_counter() - inicio
    finally:
        gc.enable()
    return total, maximo


def test_rendimiento_mil_llamadas_y_maximo_por_llamada_en_diez_ms():
    # RNF-01: 1000 conversiones en < 1 s y ninguna > 10 ms.
    total, maximo = _maximo_por_llamada([crudo_para(80, -60)] * 1000)
    assert total < 1.0
    assert maximo < 0.010


def test_simulacion_de_600_muestras_a_10_hz_sin_superar_el_plazo():
    # SIMULADO: 600 muestras (60 s a 10 Hz) convertidas en serie; no se espera en tiempo real.
    muestras = [crudo_para(200 * ((i % 21) - 10) / 10, 0) for i in range(600)]
    _, maximo = _maximo_por_llamada(muestras)
    assert maximo < 0.010
