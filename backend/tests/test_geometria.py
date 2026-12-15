"""Tests de geometría, posiciones y umbrales de la calibración (spec 003, plan §3.1 y §3.4).

Todos los valores son los del plan (no son medidas). Los ejemplos numéricos no existen aquí.
"""

import dataclasses

import pytest

from app.analysis import geometria as g


def test_pesos_estaticos_suman_uno_en_puntos_arbitrarios():
    # Puntos arbitrarios dentro y fuera de la placa (SIMULADO: solo se comprueba la suma).
    for x, y in [(0, 0), (123.4, -77.0), (-250, 250), (300, -180), (-10.5, 42.0), (199.9, 0.1)]:
        pesos = g.pesos_estaticos(x, y)
        assert sum(pesos.values()) == pytest.approx(1.0, abs=1e-12)


def test_pesos_estaticos_en_cada_apoyo_valen_uno_en_su_celda_y_cero_en_las_demas():
    assert set(g.APOYOS) == set(g.CELDAS)
    for celda in g.CELDAS:
        x, y = g.APOYOS[celda]
        pesos = g.pesos_estaticos(x, y)
        assert pesos[celda] == pytest.approx(1.0, abs=1e-12)
        for otra in g.CELDAS:
            if otra != celda:
                assert pesos[otra] == pytest.approx(0.0, abs=1e-12)


def test_apoyos_estan_a_semilado_con_las_coordenadas_del_plan():
    assert g.SEMILADO_MM == 250.0
    assert g.APOYOS["C1"] == (250.0, -250.0)
    assert g.APOYOS["C2"] == (250.0, 250.0)
    assert g.APOYOS["C3"] == (-250.0, 250.0)
    assert g.APOYOS["C4"] == (-250.0, -250.0)


@pytest.mark.parametrize(
    "celda, x, y, signo_x, signo_y",
    [
        ("C1", 200.0, -200.0, 1, -1),
        ("C2", 200.0, 200.0, 1, 1),
        ("C3", -200.0, 200.0, -1, 1),
        ("C4", -200.0, -200.0, -1, -1),
    ],
)
def test_cuadrantes_junto_a_cada_celda(celda, x, y, signo_x, signo_y):
    pesos = g.pesos_estaticos(x, y)
    # La celda más cercana es la que más pesa.
    assert max(pesos, key=pesos.get) == celda
    assert x * signo_x > 0 and y * signo_y > 0


def test_posiciones_de_ajuste_son_nueve_con_ids_y_pesa_20lb():
    assert len(g.POSICIONES_AJUSTE) == 9
    assert [p.id for p in g.POSICIONES_AJUSTE] == [f"A{i}" for i in range(1, 10)]
    assert all(p.pesa == "20lb" for p in g.POSICIONES_AJUSTE)
    assert all(p.grupo == "ajuste" for p in g.POSICIONES_AJUSTE)
    coordenadas = [(p.x_mm, p.y_mm) for p in g.POSICIONES_AJUSTE]
    assert coordenadas == [
        (-200, 200),
        (0, 200),
        (200, 200),
        (200, 0),
        (0, 0),
        (-200, 0),
        (-200, -200),
        (0, -200),
        (200, -200),
    ]


def test_posiciones_de_validacion_v1_a_v4_con_20lb_y_v5_con_10lb():
    assert len(g.POSICIONES_VALIDACION) == 5
    por_id = {p.id: p for p in g.POSICIONES_VALIDACION}
    assert set(por_id) == {"V1", "V2", "V3", "V4", "V5"}
    for id_ in ("V1", "V2", "V3", "V4"):
        assert por_id[id_].pesa == "20lb"
    assert (por_id["V1"].x_mm, por_id["V1"].y_mm) == (-100, 100)
    assert (por_id["V2"].x_mm, por_id["V2"].y_mm) == (100, 100)
    assert (por_id["V3"].x_mm, por_id["V3"].y_mm) == (100, -100)
    assert (por_id["V4"].x_mm, por_id["V4"].y_mm) == (-100, -100)
    assert (por_id["V5"].x_mm, por_id["V5"].y_mm) == (0, 0)
    assert por_id["V5"].pesa == "10lb"
    assert all(p.grupo == "validacion" for p in g.POSICIONES_VALIDACION)


def test_ninguna_posicion_de_validacion_coincide_con_una_de_ajuste():
    ajuste = {(p.x_mm, p.y_mm, p.pesa) for p in g.POSICIONES_AJUSTE}
    for p in g.POSICIONES_VALIDACION:
        assert (p.x_mm, p.y_mm, p.pesa) not in ajuste


def test_validacion_rapida_son_a5_a3_a7_y_existen_en_el_ajuste():
    assert g.POSICIONES_RAPIDA == ("A5", "A3", "A7")
    ids_ajuste = {p.id for p in g.POSICIONES_AJUSTE}
    assert set(g.POSICIONES_RAPIDA) <= ids_ajuste


def test_pesas_nominales_en_kg():
    assert g.PESAS_NOMINALES_KG == {"20lb": 9.072, "10lb": 4.536}


def test_umbrales_por_defecto_del_plan():
    u = g.Umbrales()
    assert u.peso_pct == 2.0
    assert u.cop_mm == 8.0  # D-010: umbral de COP de 8 mm
    assert u.persona_pct == 2.0
    assert u.dispersion_kg == 0.05
    assert u.deriva_kg == 0.3  # D-015
    assert u.peso_minimo_cop_kg == 2.0
    assert u.celda_sin_respuesta_kg == 1.0
    assert u.lecturas_minimas == 32
    assert u.captura_s == 4.0
    assert u.tolerancia_colocacion_mm == 5.0
    assert u.antiguedad_cero_max_s == 300
    assert u.validez_validacion_h == 12
    assert u.repetibilidad_referencia_pct == 0.5


def test_umbrales_a_dict_contiene_todos_los_campos():
    campos = {f.name for f in dataclasses.fields(g.Umbrales)}
    d = g.Umbrales().a_dict()
    assert set(d) == campos
    assert d["cop_mm"] == 8.0


def test_umbrales_son_inmutables():
    with pytest.raises(dataclasses.FrozenInstanceError):
        g.Umbrales().cop_mm = 5.0  # type: ignore[misc]


def test_posicion_por_id_encuentra_v5_y_falla_con_id_desconocido():
    p = g.posicion_por_id("V5")
    assert p.id == "V5"
    assert (p.x_mm, p.y_mm, p.pesa) == (0, 0, "10lb")
    with pytest.raises(KeyError):
        g.posicion_por_id("Z9")
