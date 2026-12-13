"""Tests de métricas y criterios de aceptación (spec 003, plan §3.1 "Métricas" y "Criterios", §3.4).

Datos SIMULADOS: sensibilidades, ceros y masas son inventados. Los crudos se construyen con el modelo
ideal (`c_i = cero_i + s_i·masa·φ_i`), no son medidas.
"""

import pytest

from app.analysis.conversion import Modelo
from app.analysis.evaluacion import (
    PuntoMedida,
    evaluar_criterios,
    metricas_persona,
    metricas_posicion,
    resumen_grupo,
)
from app.analysis.geometria import CELDAS, Umbrales, pesos_estaticos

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


def crudo_para(x: float, y: float, masa: float = MASA) -> dict[str, float]:
    """Crudos enteros que produce una masa en (x, y) con el modelo ideal (SIMULADO)."""
    phi = pesos_estaticos(x, y)
    return {c: round(CERO[c] + SENSIBILIDAD[c] * masa * phi[c]) for c in CELDAS}


def punto(x: float, y: float, masa: float = MASA, posicion: str = "V1", crudo=None) -> PuntoMedida:
    """PuntoMedida con cero SIMULADO; `crudo` por defecto es el ideal para esa masa y posición."""
    return PuntoMedida(
        posicion=posicion,
        x_mm=x,
        y_mm=y,
        masa_kg=masa,
        crudo=crudo if crudo is not None else crudo_para(x, y, masa),
        cero=dict(CERO),
    )


def fila(posicion: str, error_pct: float, error_cop_mm: float | None) -> dict:
    """Fila de validación mínima para `evaluar_criterios` (SIMULADO)."""
    return {"posicion": posicion, "error_pct": error_pct, "error_cop_mm": error_cop_mm}


# --- metricas_posicion ---

def test_metricas_posicion_en_el_centro_con_modelo_ideal_dan_error_cero():
    m = metricas_posicion(punto(100, 100), MODELO_IDEAL, Umbrales())
    assert m["error_kg"] == pytest.approx(0, abs=0.001)
    assert m["error_pct"] == pytest.approx(0, abs=0.01)
    assert m["error_cop_mm"] == pytest.approx(0, abs=0.05)


def test_metricas_posicion_tiene_los_campos_esperados():
    m = metricas_posicion(punto(100, 100), MODELO_IDEAL, Umbrales())
    assert {
        "posicion", "x_mm", "y_mm", "masa_kg", "peso_kg", "error_kg",
        "error_pct", "cop_x_mm", "cop_y_mm", "error_cop_mm",
    } <= set(m)


def test_metricas_posicion_con_2_5_por_ciento_de_mas_da_error_de_2_5():
    crudo = crudo_para(100, 100, masa=MASA * 1.025)
    m = metricas_posicion(punto(100, 100, crudo=crudo), MODELO_IDEAL, Umbrales())
    assert m["error_pct"] == pytest.approx(2.5, abs=0.01)


def test_metricas_posicion_redondea_a_seis_decimales():
    crudo = crudo_para(37, -81, masa=MASA * 1.0123)
    m = metricas_posicion(punto(37, -81, crudo=crudo), MODELO_IDEAL, Umbrales())
    assert m["error_pct"] == round(m["error_pct"], 6)
    assert m["error_cop_mm"] == round(m["error_cop_mm"], 6)


# --- metricas_persona ---

def test_metricas_persona_con_referencia_exacta_da_error_cero():
    crudo = crudo_para(10, -5, masa=70.0)
    m = metricas_persona(
        crudo, dict(CERO), dict(CERO), dict(CERO), 70.0, 0.1, MODELO_IDEAL, Umbrales()
    )
    assert m["error_pct"] == pytest.approx(0, abs=0.01)
    assert m["peso_referencia_kg"] == 70.0
    assert m["incertidumbre_kg"] == 0.1


def test_metricas_persona_desplazamiento_de_cero_por_celda_y_total():
    # Vacío posterior = anterior + (+2100, 0, 0, 0) en C1; s1 = 21000 → 0.1 kg equivalentes (SIMULADO).
    vacio_ant = dict(CERO)
    vacio_post = dict(CERO)
    vacio_post["C1"] = CERO["C1"] + 2100
    m = metricas_persona(
        crudo_para(10, -5, masa=70.0), dict(CERO), vacio_ant, vacio_post, 70.0, 0.1,
        MODELO_IDEAL, Umbrales(),
    )
    desp = m["desplazamiento_cero"]
    assert desp["por_celda_cuentas"]["C1"] == 2100
    assert desp["por_celda_kg"]["C1"] == pytest.approx(0.1, abs=1e-9)
    assert desp["por_celda_kg"]["C2"] == pytest.approx(0, abs=1e-9)
    assert desp["total_kg"] == pytest.approx(0.1, abs=1e-9)


# --- resumen_grupo ---

def test_resumen_grupo_da_maximos_y_medias_de_valor_absoluto():
    filas = [
        {"error_pct": 1.0, "error_cop_mm": 2.0},
        {"error_pct": -3.0, "error_cop_mm": 4.0},
        {"error_pct": 2.0, "error_cop_mm": 6.0},
    ]
    r = resumen_grupo(filas)
    assert r["max_abs_error_pct"] == pytest.approx(3.0)
    assert r["media_abs_error_pct"] == pytest.approx(2.0)
    assert r["max_error_cop_mm"] == pytest.approx(6.0)
    assert r["media_error_cop_mm"] == pytest.approx(4.0)


# --- evaluar_criterios ---

def test_sin_fallos_devuelve_lista_vacia_con_valores_en_el_umbral():
    # Umbral de COP explícito de 5 mm (valor de los ejemplos de T13); el por defecto es 8 mm (D-010).
    filas = [fila(f"V{i}", 2.0, 5.0) for i in range(1, 6)]
    assert evaluar_criterios(filas, {"error_pct": 2.0}, Umbrales(cop_mm=5.0)) == []


def test_cop_en_el_umbral_por_defecto_de_8_mm_se_acepta():
    # D-010: umbral de COP de 8 mm por defecto; 8.0 exacto cuenta como aceptado.
    assert Umbrales().cop_mm == 8.0
    assert evaluar_criterios([fila("V5", 0.1, 8.0)], None, Umbrales()) == []


def test_fallo_de_peso_en_v2_genera_una_entrada_con_exceso():
    filas = [fila("V1", 0.5, 1.0), fila("V2", 2.4, 1.0)]
    criterios = evaluar_criterios(filas, None, Umbrales())
    assert len(criterios) == 1
    c = criterios[0]
    assert c["criterio"] == "peso_validacion"
    assert c["posicion"] == "V2"
    assert c["valor"] == pytest.approx(2.4)
    assert c["umbral"] == pytest.approx(2.0)
    assert c["exceso"] == pytest.approx(0.4, abs=1e-9)


def test_fallo_de_cop_en_v5_genera_cop_validacion():
    filas = [fila("V5", 0.1, 6.1)]
    criterios = evaluar_criterios(filas, None, Umbrales(cop_mm=5.0))
    assert [c["criterio"] for c in criterios] == ["cop_validacion"]
    assert criterios[0]["posicion"] == "V5"


def test_persona_con_tres_por_ciento_genera_peso_persona_en_p():
    criterios = evaluar_criterios([], {"error_pct": 3.0}, Umbrales())
    assert len(criterios) == 1
    assert criterios[0]["criterio"] == "peso_persona"
    assert criterios[0]["posicion"] == "P"


def test_varios_fallos_generan_varias_entradas():
    filas = [fila("V1", 2.5, 9.0), fila("V2", 0.1, 1.0)]
    criterios = evaluar_criterios(filas, {"error_pct": -2.6}, Umbrales())
    assert len(criterios) == 3


def test_umbral_de_peso_configurable_no_guarda_estado():
    filas = [fila("V2", 2.4, 1.0)]
    assert evaluar_criterios(filas, None, Umbrales(peso_pct=4.0)) == []
    assert len(evaluar_criterios(filas, None, Umbrales())) == 1


def test_residuos_y_desplazamiento_de_cero_no_generan_criterios():
    filas = [{"posicion": "V1", "error_pct": 0.1, "error_cop_mm": 1.0, "residuo_kg": 50.0}]
    persona = {"error_pct": 0.5, "desplazamiento_cero": {"total_kg": 9.0}}
    assert evaluar_criterios(filas, persona, Umbrales()) == []


def test_cop_indefinido_cuenta_como_fallo_con_valor_none():
    criterios = evaluar_criterios([fila("V3", 0.2, None)], None, Umbrales())
    assert len(criterios) == 1
    assert criterios[0]["criterio"] == "cop_validacion"
    assert criterios[0]["valor"] is None

