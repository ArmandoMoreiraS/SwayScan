"""Tests de evaluación de capturas (spec 003, plan §3.1 "Captura válida" y §3.4).

Datos SIMULADOS: lecturas, sensibilidades y ceros son inventados. Sin azar: el ruido es determinista.
"""

import statistics

import pytest

from app.analysis.capturas import (
    celdas_sin_respuesta,
    deriva_kg,
    dispersion_total_kg,
    kg_equivalentes,
    motivos_captura,
    resumir_captura,
)
from app.analysis.geometria import CELDAS, Umbrales

# SIMULADO: sensibilidades inventadas (cuentas/kg, con signo).
SENS = {"C1": 21000, "C2": -19500, "C3": 22500, "C4": -20500}
BASE = {"C1": 1000, "C2": -2000, "C3": 3000, "C4": -4000}


def lecturas_base(n: int = 40, base: dict | None = None) -> list[dict[str, int]]:
    """n lecturas constantes con un patrón determinista de ±1 cuenta (SIMULADO)."""
    base = base or BASE
    return [{c: base[c] + (i % 3) - 1 for c in CELDAS} for i in range(n)]


def test_resumir_captura_cuenta_y_no_satura():
    resumen = resumir_captura(lecturas_base(40))
    assert resumen.n == 40
    assert resumen.saturada is False
    assert resumen.celdas_saturadas == ()


def test_resumir_captura_media_y_desviacion_muestral_por_celda():
    lecturas = lecturas_base(40)
    resumen = resumir_captura(lecturas)
    for c in CELDAS:
        valores = [lec[c] for lec in lecturas]
        assert resumen.media[c] == pytest.approx(statistics.mean(valores), abs=1e-9)
        # ddof = 1: desviación muestral (statistics.stdev).
        assert resumen.desviacion[c] == pytest.approx(statistics.stdev(valores), abs=1e-9)


def test_resumir_captura_con_maximo_del_hx711_satura_y_lista_la_celda():
    lecturas = lecturas_base(40)
    lecturas[7] = dict(lecturas[7], C2=8388607)
    resumen = resumir_captura(lecturas)
    assert resumen.saturada is True
    assert resumen.celdas_saturadas == ("C2",)


def test_kg_equivalentes_respetan_el_signo_de_la_sensibilidad():
    valores = {"C1": 21000.0, "C2": 19500.0, "C3": 0.0, "C4": -20500.0}
    kg = kg_equivalentes(valores, SENS)
    assert kg["C1"] == pytest.approx(1.0)
    # Sensibilidad negativa: la misma cuenta positiva da kg negativos.
    assert kg["C2"] == pytest.approx(-1.0)
    assert kg["C3"] == pytest.approx(0.0)
    assert kg["C4"] == pytest.approx(1.0)


def test_dispersion_total_constante_es_cero():
    # Tolerancia de coma flotante (la media de valores idénticos no es exacta).
    assert dispersion_total_kg([dict(BASE)] * 40, SENS) == pytest.approx(0.0, abs=1e-12)


def test_dispersion_total_con_ruido_alternado_en_las_cuatro_celdas_supera_0_05():
    # SIMULADO: ±2000 cuentas alternadas, con el signo de cada sensibilidad para que las
    # cuatro celdas aporten kg equivalentes en la misma dirección.
    lecturas = []
    for i in range(40):
        paso = 1 if i % 2 == 0 else -1
        lecturas.append({c: BASE[c] + paso * 2000 * (1 if SENS[c] > 0 else -1) for c in CELDAS})
    assert dispersion_total_kg(lecturas, SENS) > 0.05


def test_motivos_captura_vacio_si_todo_va_bien():
    resumen = resumir_captura(lecturas_base(40))
    assert motivos_captura(resumen, 0.01, Umbrales()) == []


def test_motivos_captura_saturacion():
    lecturas = lecturas_base(40)
    lecturas[0] = dict(lecturas[0], C1=-8388608)
    resumen = resumir_captura(lecturas)
    assert "saturacion" in motivos_captura(resumen, 0.01, Umbrales())


def test_motivos_captura_dispersion_excesiva_solo_por_encima_de_0_05():
    resumen = resumir_captura(lecturas_base(40))
    assert "dispersion_excesiva" in motivos_captura(resumen, 0.06, Umbrales())
    assert "dispersion_excesiva" not in motivos_captura(resumen, 0.05, Umbrales())


def test_motivos_captura_limite_propio_para_la_persona():
    """D-010: con la persona se usa un límite en kg dado (0,5 % de su peso), no los 0,05 kg de la pesa."""
    resumen = resumir_captura(lecturas_base(40))
    assert "dispersion_excesiva" not in motivos_captura(resumen, 0.40, Umbrales(), 0.43)
    assert "dispersion_excesiva" in motivos_captura(resumen, 0.44, Umbrales(), 0.43)


def test_umbral_de_persona_por_defecto_es_0_5_por_ciento():
    assert Umbrales().persona_dispersion_pct == 0.5


def test_motivos_captura_lecturas_insuficientes_con_31_y_32_pasa():
    umbrales = Umbrales()
    with_31 = resumir_captura(lecturas_base(31))
    with_32 = resumir_captura(lecturas_base(32))
    assert "lecturas_insuficientes" in motivos_captura(with_31, 0.01, umbrales)
    assert "lecturas_insuficientes" not in motivos_captura(with_32, 0.01, umbrales)


def test_deriva_kg_con_signo_y_valor_de_un_gramo_de_cuentas():
    vacio_ant = dict(BASE)
    vacio_post = {c: BASE[c] + (3000 if c == "C1" else 0) for c in CELDAS}
    assert deriva_kg(vacio_ant, vacio_post, SENS) == pytest.approx(3000 / 21000, abs=1e-9)
    # El signo se conserva: una caída de la misma magnitud da el valor opuesto.
    vacio_neg = {c: BASE[c] + (-3000 if c == "C1" else 0) for c in CELDAS}
    assert deriva_kg(vacio_ant, vacio_neg, SENS) == pytest.approx(-3000 / 21000, abs=1e-9)


def _deltas_sin_respuesta_en_c3(valor_c3_kg: float = 0.0) -> list[dict[str, float]]:
    """9 deltas (una por posición) con C1, C2 y C4 respondiendo (5 kg) y C3 fijo (SIMULADO)."""
    deltas = []
    for _ in range(9):
        deltas.append(
            {
                "C1": 5.0 * SENS["C1"],
                "C2": 5.0 * SENS["C2"],
                "C3": valor_c3_kg * SENS["C3"],
                "C4": 5.0 * SENS["C4"],
            }
        )
    return deltas


def test_celda_que_no_responde_se_lista():
    assert celdas_sin_respuesta(_deltas_sin_respuesta_en_c3(0.0), SENS, 1.0) == ["C3"]


def test_celda_que_llega_a_1_5_kg_en_una_posicion_no_se_lista():
    deltas = _deltas_sin_respuesta_en_c3(0.0)
    deltas[4]["C3"] = 1.5 * SENS["C3"]
    assert celdas_sin_respuesta(deltas, SENS, 1.0) == []


def test_umbral_exacto_de_1_kg_no_cuenta_como_sin_respuesta():
    # |Δ|/|s| = 1.0 exacto no es < 1.0: la celda responde.
    assert celdas_sin_respuesta(_deltas_sin_respuesta_en_c3(1.0), SENS, 1.0) == []
