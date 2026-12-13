"""Tests de la máquina de pasos del procedimiento de calibración y validación rápida (spec 003, plan §3.4).

Puro: sin I/O ni relojes. Las capturas de estos tests son diccionarios de prueba, no medidas.
"""

import pytest

from app.domain.procedimiento import Procedimiento, pasos_calibracion, pasos_validacion_rapida


def _captura(n: int) -> dict:
    # Captura ficticia (no es una medida): solo sirve para comprobar que se guarda la correcta.
    return {"n": n}


def _registrar_hasta(proc: Procedimiento, paso_id: str) -> None:
    """Registra pasos en orden hasta haber registrado `paso_id` (incluido)."""
    while True:
        siguiente = proc.siguiente()
        assert siguiente is not None
        proc.registrar(siguiente.id, _captura(proc.completados))
        if siguiente.id == paso_id:
            return


def test_pasos_calibracion_tiene_45_pasos_en_el_orden_del_plan():
    pasos = pasos_calibracion()
    ids = [p.id for p in pasos]
    esperados = []
    for i in range(1, 10):
        esperados += [f"A{i}:vacio_ant", f"A{i}:carga", f"A{i}:vacio_post"]
    for i in range(1, 6):
        esperados += [f"V{i}:vacio_ant", f"V{i}:carga", f"V{i}:vacio_post"]
    esperados += ["P:vacio_ant", "P:carga", "P:vacio_post"]
    assert ids == esperados
    assert len(pasos) == 45
    assert len(set(ids)) == 45


def test_tipo_y_grupo_de_los_pasos_de_calibracion():
    pasos = {p.id: p for p in pasos_calibracion()}
    assert pasos["A1:vacio_ant"].tipo == "vacio_ant"
    assert pasos["A1:carga"].tipo == "carga"
    assert pasos["V5:vacio_post"].tipo == "vacio_post"
    assert pasos["P:carga"].tipo == "carga"
    assert pasos["A1:carga"].grupo == "ajuste"
    assert pasos["V1:carga"].grupo == "validacion"
    assert pasos["P:carga"].grupo == "persona"


def test_pesas_de_los_pasos_de_calibracion():
    pasos = {p.id: p for p in pasos_calibracion()}
    for i in range(1, 10):
        assert pasos[f"A{i}:carga"].pesa == "20lb"
    for i in range(1, 5):
        assert pasos[f"V{i}:carga"].pesa == "20lb"
    assert pasos["V5:carga"].pesa == "10lb"
    assert pasos["P:carga"].pesa is None
    # Los vacíos no llevan pesa, en ningún grupo.
    for paso in pasos.values():
        if paso.tipo != "carga":
            assert paso.pesa is None


def test_pasos_validacion_rapida_son_9_en_centro_y_diagonal():
    pasos = pasos_validacion_rapida()
    ids = [p.id for p in pasos]
    assert ids == [
        "A5:vacio_ant", "A5:carga", "A5:vacio_post",
        "A3:vacio_ant", "A3:carga", "A3:vacio_post",
        "A7:vacio_ant", "A7:carga", "A7:vacio_post",
    ]
    assert all(p.pesa is None for p in pasos if p.tipo != "carga")
    assert all(p.pesa == "20lb" for p in pasos if p.tipo == "carga")


def test_siguiente_empieza_en_el_primer_paso():
    proc = Procedimiento("calibracion", pasos_calibracion())
    assert proc.siguiente().id == "A1:vacio_ant"
    assert proc.completados == 0
    assert proc.total == 45
    assert proc.completo is False


def test_registrar_el_paso_correcto_avanza():
    proc = Procedimiento("calibracion", pasos_calibracion())
    proc.registrar("A1:vacio_ant", _captura(1))
    assert proc.completados == 1
    assert proc.siguiente().id == "A1:carga"
    assert proc.capturas["A1:vacio_ant"] == _captura(1)


def test_registrar_un_paso_que_no_es_el_siguiente_lanza_value_error():
    proc = Procedimiento("calibracion", pasos_calibracion())
    with pytest.raises(ValueError):
        proc.registrar("A1:carga", _captura(1))
    with pytest.raises(ValueError):
        proc.registrar("A2:vacio_ant", _captura(1))
    assert proc.completados == 0
    assert proc.capturas == {}


def test_reiniciar_posicion_borra_sus_capturas_y_vuelve_a_su_primer_paso():
    proc = Procedimiento("calibracion", pasos_calibracion())
    _registrar_hasta(proc, "A2:vacio_post")
    assert proc.siguiente().id == "A3:vacio_ant"

    proc.reiniciar_posicion("A2")

    assert "A2:vacio_ant" not in proc.capturas
    assert "A2:carga" not in proc.capturas
    assert "A2:vacio_post" not in proc.capturas
    assert "A1:carga" in proc.capturas  # las posiciones anteriores se conservan
    assert proc.siguiente().id == "A2:vacio_ant"


def test_reiniciar_persona_borra_las_capturas_de_persona():
    proc = Procedimiento("calibracion", pasos_calibracion())
    _registrar_hasta(proc, "P:vacio_post")
    assert proc.completo is True

    proc.reiniciar_posicion(None)

    assert not any(k.startswith("P:") for k in proc.capturas)
    assert proc.siguiente().id == "P:vacio_ant"
    assert proc.completo is False


def test_completo_solo_tras_registrar_todos_y_siguiente_es_none_al_final():
    proc = Procedimiento("calibracion", pasos_calibracion())
    _registrar_hasta(proc, "V5:vacio_post")
    assert proc.completo is False
    assert proc.siguiente().id == "P:vacio_ant"

    _registrar_hasta(proc, "P:vacio_post")
    assert proc.completo is True
    assert proc.siguiente() is None
    assert proc.completados == proc.total == 45
    assert len(proc.capturas) == 45


def test_validacion_rapida_completa_tras_sus_9_pasos():
    proc = Procedimiento("validacion_rapida", pasos_validacion_rapida())
    assert proc.total == 9
    _registrar_hasta(proc, "A7:vacio_post")
    assert proc.completo is True
    assert proc.siguiente() is None
