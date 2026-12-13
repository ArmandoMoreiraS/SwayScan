"""Tests del ajuste de la calibración y del recálculo (spec 003, plan §3.1 "Ajuste" y §3.4).

Datos SIMULADOS: la mecánica viene de `mecanica_simulada.py` (valores inventados, sin ruido).
Se prueba que el ajuste de 9 posiciones recupera peso y COP en las posiciones de validación,
y que el modelo por celda (línea base) no cumple RF-18.
"""

import copy
import hashlib
import json
import math
import time

import pytest
from mecanica_simulada import CERO, SENS, crudo, phi

from app.analysis.ajuste import ErrorAjuste, PuntoAjuste, ajustar, modelo_por_celda
from app.analysis.conversion import Modelo, convertir_exacto
from app.analysis.geometria import POSICIONES_AJUSTE, POSICIONES_VALIDACION

MASA_20LB = 9.072  # kg, nominal (SIMULADO)
MASA_10LB = 4.536  # kg, nominal (SIMULADO)


def puntos_ajuste(perdida_centro: float = 0.15, factor_celda=None) -> list[PuntoAjuste]:
    """Los 9 puntos A1..A9 con masa 9.072 y Δ = crudo − cero (sin ruido, SIMULADO)."""
    puntos = []
    for p in POSICIONES_AJUSTE:
        c = crudo(MASA_20LB, p.x_mm, p.y_mm, perdida_centro, factor_celda)
        delta = {k: c[k] - CERO[k] for k in c}
        puntos.append(PuntoAjuste(p.id, p.x_mm, p.y_mm, MASA_20LB, delta))
    return puntos


def evaluar_validacion(modelo: Modelo, perdida_centro: float = 0.15, factor_celda=None) -> dict:
    """Error de peso (%) y de COP (mm) en V1..V5 con `convertir_exacto`. Devuelve {id: (err_pct, err_cop)}."""
    resultados = {}
    for p in POSICIONES_VALIDACION:
        masa = MASA_10LB if p.pesa == "10lb" else MASA_20LB
        c = crudo(masa, p.x_mm, p.y_mm, perdida_centro, factor_celda)
        r = convertir_exacto(c, CERO, modelo)
        err_pct = 100 * (r.peso_kg - masa) / masa
        err_cop = math.hypot(r.cop_x_mm - p.x_mm, r.cop_y_mm - p.y_mm)
        resultados[p.id] = (err_pct, err_cop)
    return resultados


def huella(modelo: Modelo) -> str:
    """Huella estable del modelo (para comparar dos ajustes sin depender del orden de las claves)."""
    return hashlib.sha256(json.dumps(modelo.a_dict(), sort_keys=True).encode()).hexdigest()


# (1) RF-18: el ajuste cumple peso y COP; el modelo por celda no cumple el peso.
@pytest.mark.parametrize("perdida", [0.15, 0.21])
def test_ajuste_cumple_peso_y_cop_en_las_cinco_validaciones(perdida):
    modelo = ajustar(puntos_ajuste(perdida))
    for pos, (err_pct, err_cop) in evaluar_validacion(modelo, perdida).items():
        assert abs(err_pct) <= 2.0, pos
        assert err_cop <= 8.0, pos


@pytest.mark.parametrize("perdida", [0.15, 0.21])
def test_modelo_por_celda_incumple_el_peso_en_alguna_validacion(perdida):
    base = modelo_por_celda(puntos_ajuste(perdida))
    errores = evaluar_validacion(base, perdida)
    assert any(abs(err_pct) > 2.0 for err_pct, _ in errores.values())


# (2) RF-17: el modelo depende solo de los 9 puntos de ajuste.
def test_cambiar_validacion_o_persona_no_cambia_el_modelo_ajustado():
    puntos = puntos_ajuste()
    modelo_1 = ajustar(puntos)
    # Crudos de validación (V3) y de una persona alterados: `ajustar` solo recibe los 9 puntos de ajuste,
    # así que la entrada no cambia y el modelo tiene que ser idéntico.
    crudo_v3 = crudo(MASA_20LB, 100, -100)
    crudo_v3_alterado = {k: v + 50_000 for k, v in crudo_v3.items()}
    crudo_persona = crudo(70.0, 10, -5)
    assert crudo_v3_alterado != crudo_v3 and crudo_persona
    modelo_2 = ajustar(copy.deepcopy(puntos))
    assert modelo_1.a_dict() == modelo_2.a_dict()


def test_reajuste_con_puntos_modificados_cambia_el_modelo():
    # Control: si cambian los puntos de ajuste, el modelo sí cambia (el de (2) no es trivial).
    m1 = ajustar(puntos_ajuste(0.15))
    m2 = ajustar(puntos_ajuste(0.21))
    assert m1.a_dict() != m2.a_dict()


# Entrada inválida: exactamente 9 puntos.
@pytest.mark.parametrize("n", [8, 10])
def test_numero_de_puntos_distinto_de_nueve_da_error(n):
    puntos = puntos_ajuste()
    if n > 9:
        puntos = puntos + [puntos[0]]
    with pytest.raises(ErrorAjuste):
        ajustar(puntos[:n])


# (3) Sin pérdida de carga la mecánica es ideal y el modelo acierta.
def test_sin_perdida_de_carga_el_modelo_acierta():
    modelo = ajustar(puntos_ajuste(perdida_centro=0.0))
    for pos, (err_pct, err_cop) in evaluar_validacion(modelo, perdida_centro=0.0).items():
        assert abs(err_pct) <= 0.05, pos
        assert err_cop <= 0.1, pos


# (4) Signos: las sensibilidades ajustadas conservan el signo de las simuladas.
def test_sensibilidades_ajustadas_conservan_el_signo():
    modelo = ajustar(puntos_ajuste())
    for c, s in SENS.items():
        assert math.copysign(1, modelo.sensibilidad[c]) == math.copysign(1, s), c


# (5) Celda muerta: s_i = 0 → error de ajuste.
def test_celda_muerta_da_error_de_ajuste():
    with pytest.raises(ErrorAjuste):
        ajustar(puntos_ajuste(factor_celda={"C1": 1.0, "C2": 1.0, "C3": 0.0, "C4": 1.0}))


# (6) RNF-02: el ajuste tarda menos de 10 s (en la práctica, milisegundos).
def test_ajuste_rapido():
    puntos = puntos_ajuste()
    inicio = time.perf_counter()
    ajustar(puntos)
    assert time.perf_counter() - inicio < 10.0


# (7) RNF-04: determinismo y reproducibilidad desde el diccionario guardado.
def test_dos_llamadas_dan_el_mismo_modelo_y_se_recarga_igual():
    puntos = puntos_ajuste()
    m1 = ajustar(puntos)
    m2 = ajustar(puntos)
    assert m1.a_dict() == m2.a_dict()
    recargado = Modelo.desde_dict(m1.a_dict())
    assert huella(recargado) == huella(m1)
    cero = dict(CERO)
    muestra = crudo(MASA_20LB, 50, -70)
    assert convertir_exacto(muestra, cero, recargado) == convertir_exacto(muestra, cero, m1)


# (8) RF-27: el modelo guardado define el resultado; cambiar la calibración cambia la conversión.
def test_dos_modelos_distintos_dan_resultados_distintos_con_la_misma_serie():
    m_bajo = ajustar(puntos_ajuste(0.10))
    m_alto = ajustar(puntos_ajuste(0.20))
    muestras = [crudo(MASA_20LB, x, 0, 0.15) for x in (-200, -100, 0, 100, 200)]
    copia_previa = copy.deepcopy(muestras)
    cero = dict(CERO)
    res_bajo = [convertir_exacto(m, cero, m_bajo) for m in muestras]
    res_alto = [convertir_exacto(m, cero, m_alto) for m in muestras]
    assert [r.peso_kg for r in res_bajo] != [r.peso_kg for r in res_alto]
    assert muestras == copia_previa


def test_helper_phi_suma_uno_y_el_centro_reparte_por_igual():
    # Comprobación del propio helper: φ suma 1 y la carga en el centro reparte por igual.
    assert sum(phi(120, -30).values()) == pytest.approx(1.0)
    centro = phi(0, 0)
    assert all(v == pytest.approx(0.25) for v in centro.values())
