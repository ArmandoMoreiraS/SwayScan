"""Tests del contrato ESP32 <-> backend v1.0 (funciones puras, plan 002 §3.1, §3.4 y §7).

Estos tests se escribieron antes que `app/domain/mensajes_dispositivo.py` (T04 → T05) y se
adaptaron a las lecturas crudas de 24 bits (enmienda D-009, T34 → T35).
"""

import uuid

import pytest

from app.domain import mensajes_dispositivo as m

UUID_VALIDO = str(uuid.uuid4())

VACIO_VALIDO = {"C1": 120000.4, "C2": -84999.6, "C3": 40000.2, "C4": -15000.1}


def _muestra_valida(**cambios):
    """Devuelve una muestra válida; `cambios` sobrescribe campos (None elimina el campo)."""
    msg = {
        "tipo": "muestra",
        "prueba_id": UUID_VALIDO,
        "seq": 0,
        "t_ms": 1234,
        "celdas_crudo": {"C1": 330000, "C2": -289750, "C3": 265000, "C4": -209750},
        "origen": "simulado",
    }
    for clave, valor in cambios.items():
        if valor is None:
            msg.pop(clave, None)
        else:
            msg[clave] = valor
    return msg


def _presentacion_valida(**cambios):
    msg = {
        "tipo": "presentacion",
        "contrato": "1.0",
        "firmware": "simulador-0.1",
        "origen": "simulado",
    }
    for clave, valor in cambios.items():
        if valor is None:
            msg.pop(clave, None)
        else:
            msg[clave] = valor
    return msg


def _respuesta_tarar(**cambios):
    msg = {"tipo": "respuesta", "id": "c3", "resultado": "terminado"}
    msg.update({"vacio_crudo": dict(VACIO_VALIDO), "lecturas": 30})
    for clave, valor in cambios.items():
        if valor is None:
            msg.pop(clave, None)
        else:
            msg[clave] = valor
    return msg


# --- decodificar ---------------------------------------------------------

def test_decodificar_objeto_con_tipo():
    assert m.decodificar('{"tipo":"respuesta","id":"c1","resultado":"aceptado"}') == {
        "tipo": "respuesta",
        "id": "c1",
        "resultado": "aceptado",
    }


def test_decodificar_texto_no_json_devuelve_none():
    assert m.decodificar("esto no es json") is None


def test_decodificar_lista_devuelve_none():
    assert m.decodificar('[{"tipo":"muestra"}]') is None


def test_decodificar_sin_tipo_devuelve_none():
    assert m.decodificar('{"id":"c1"}') is None


def test_decodificar_tipo_no_str_devuelve_none():
    assert m.decodificar('{"tipo":5}') is None


# --- contrato_compatible -------------------------------------------------

def test_contrato_compatible_misma_mayor():
    assert m.contrato_compatible("1.0") is True
    assert m.contrato_compatible("1.7") is True


def test_contrato_incompatible_mayor_distinta():
    assert m.contrato_compatible("2.0") is False


def test_contrato_formato_invalido():
    assert m.contrato_compatible("x") is False
    assert m.contrato_compatible("") is False


# --- parsear_presentacion ------------------------------------------------

def test_presentacion_valida_devuelve_objeto():
    resultado = m.parsear_presentacion(_presentacion_valida())
    assert isinstance(resultado, m.Presentacion)
    assert resultado.contrato == "1.0"
    assert resultado.firmware == "simulador-0.1"
    assert resultado.origen == "simulado"
    assert not hasattr(resultado, "calibracion")


def test_presentacion_con_calibracion_extra_se_ignora():
    resultado = m.parsear_presentacion(_presentacion_valida(calibracion="X"))
    assert isinstance(resultado, m.Presentacion)
    assert not hasattr(resultado, "calibracion")


def test_presentacion_sin_firmware_devuelve_motivo():
    assert isinstance(m.parsear_presentacion(_presentacion_valida(firmware=None)), str)


def test_presentacion_origen_desconocido_devuelve_motivo():
    assert isinstance(m.parsear_presentacion(_presentacion_valida(origen="otro")), str)


# --- es_crudo_24 ---------------------------------------------------------

@pytest.mark.parametrize("valor", [0, 8388607, -8388608])
def test_es_crudo_24_valido(valor):
    assert m.es_crudo_24(valor) is True


@pytest.mark.parametrize("valor", [True, 1.0, 8388608, "1"])
def test_es_crudo_24_invalido(valor):
    assert m.es_crudo_24(valor) is False


# --- validar_muestra -----------------------------------------------------

def test_muestra_valida_devuelve_objeto():
    resultado = m.validar_muestra(_muestra_valida(), "simulado")
    assert isinstance(resultado, m.MuestraDisp)
    assert resultado.prueba_id == UUID_VALIDO
    assert resultado.seq == 0
    assert resultado.t_ms == 1234
    assert resultado.celdas_crudo == {"C1": 330000, "C2": -289750, "C3": 265000, "C4": -209750}


def test_muestra_sin_seq_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(seq=None), "simulado"), str)


def test_muestra_seq_negativo_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(seq=-1), "simulado"), str)


def test_muestra_seq_bool_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(seq=True), "simulado"), str)


def test_muestra_t_ms_str_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(t_ms="1234"), "simulado"), str)


def test_muestra_sin_celdas_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_crudo=None), "simulado"), str)


def test_muestra_con_clave_antigua_celdas_kg_devuelve_motivo():
    msg = _muestra_valida(celdas_crudo=None)
    msg["celdas_kg"] = {"C1": 1.0, "C2": 1.0, "C3": 1.0, "C4": 1.0}
    motivo = m.validar_muestra(msg, "simulado")
    assert isinstance(motivo, str)
    assert "celdas_crudo" in motivo


def test_muestra_tres_celdas_devuelve_motivo():
    celdas = {"C1": 1, "C2": 1, "C3": 1}
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_crudo=celdas), "simulado"), str)


def test_muestra_cinco_celdas_devuelve_motivo():
    celdas = {"C1": 1, "C2": 1, "C3": 1, "C4": 1, "C5": 1}
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_crudo=celdas), "simulado"), str)


def test_muestra_claves_distintas_de_c1_c4_devuelve_motivo():
    celdas = {"A": 1, "B": 1, "C": 1, "D": 1}
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_crudo=celdas), "simulado"), str)


def test_muestra_valor_no_numerico_devuelve_motivo():
    celdas = {"C1": "abc", "C2": 1, "C3": 1, "C4": 1}
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_crudo=celdas), "simulado"), str)


def test_muestra_nan_devuelve_motivo():
    celdas = {"C1": float("nan"), "C2": 1, "C3": 1, "C4": 1}
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_crudo=celdas), "simulado"), str)


def test_muestra_inf_devuelve_motivo():
    celdas = {"C1": float("inf"), "C2": 1, "C3": 1, "C4": 1}
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_crudo=celdas), "simulado"), str)


@pytest.mark.parametrize("valor", [0, -1, 8388607, -8388608, 123456])
def test_muestra_crudo_valido_se_acepta(valor):
    celdas = {"C1": valor, "C2": 1, "C3": 1, "C4": 1}
    resultado = m.validar_muestra(_muestra_valida(celdas_crudo=celdas), "simulado")
    assert isinstance(resultado, m.MuestraDisp)
    assert resultado.celdas_crudo["C1"] == valor


@pytest.mark.parametrize(
    "valor", [8388608, -8388609, 1.5, 1.0, True, False, "5", None, float("nan"), float("inf"), [1]]
)
def test_muestra_crudo_invalido_devuelve_motivo(valor):
    celdas = {"C1": valor, "C2": 1, "C3": 1, "C4": 1}
    motivo = m.validar_muestra(_muestra_valida(celdas_crudo=celdas), "simulado")
    assert isinstance(motivo, str)
    assert motivo == "campo_invalido:celdas_crudo"


def test_muestra_origen_distinto_al_declarado_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(origen="real"), "simulado"), str)


def test_muestra_prueba_id_no_uuid_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(prueba_id="no-uuid"), "simulado"), str)


def test_muestra_valores_negativos_enteros_son_validos():
    # Cada celda puede tener el signo de su cableado: los negativos enteros se aceptan.
    celdas = {"C1": -500, "C2": -1, "C3": 0, "C4": 12345}
    resultado = m.validar_muestra(_muestra_valida(celdas_crudo=celdas), "simulado")
    assert isinstance(resultado, m.MuestraDisp)
    assert resultado.celdas_crudo["C1"] == -500


# --- parsear_respuesta ---------------------------------------------------

def test_respuesta_aceptada():
    resultado = m.parsear_respuesta({"tipo": "respuesta", "id": "c1", "resultado": "aceptado"})
    assert isinstance(resultado, m.Respuesta)
    assert resultado.id == "c1"
    assert resultado.resultado == "aceptado"
    assert resultado.motivo is None
    assert resultado.vacio_crudo is None
    assert resultado.lecturas is None


def test_respuesta_rechazada_con_motivo():
    msg = {"tipo": "respuesta", "id": "c2", "resultado": "rechazado", "motivo": "ocupado"}
    resultado = m.parsear_respuesta(msg)
    assert isinstance(resultado, m.Respuesta)
    assert resultado.resultado == "rechazado"
    assert resultado.motivo == "ocupado"


def test_respuesta_terminado():
    resultado = m.parsear_respuesta({"tipo": "respuesta", "id": "c3", "resultado": "terminado"})
    assert isinstance(resultado, m.Respuesta)
    assert resultado.resultado == "terminado"


def test_respuesta_sin_id_devuelve_motivo():
    assert isinstance(m.parsear_respuesta({"tipo": "respuesta", "resultado": "aceptado"}), str)


def test_respuesta_tarar_con_vacio_valido():
    resultado = m.parsear_respuesta(_respuesta_tarar())
    assert isinstance(resultado, m.Respuesta)
    assert resultado.vacio_crudo == VACIO_VALIDO
    assert resultado.lecturas == 30


def test_respuesta_tarar_sin_vacio_ni_lecturas_no_es_str():
    resultado = m.parsear_respuesta(
        {"tipo": "respuesta", "id": "c3", "resultado": "terminado"}
    )
    assert isinstance(resultado, m.Respuesta)
    assert resultado.vacio_crudo is None
    assert resultado.lecturas is None


def test_respuesta_tarar_vacio_con_tres_celdas_queda_none():
    vacio = {"C1": 1.0, "C2": 1.0, "C3": 1.0}
    resultado = m.parsear_respuesta(_respuesta_tarar(vacio_crudo=vacio))
    assert isinstance(resultado, m.Respuesta)
    assert resultado.vacio_crudo is None
    assert resultado.lecturas == 30


def test_respuesta_tarar_vacio_con_valor_bool_queda_none():
    vacio = dict(VACIO_VALIDO, C1=True)
    resultado = m.parsear_respuesta(_respuesta_tarar(vacio_crudo=vacio))
    assert isinstance(resultado, m.Respuesta)
    assert resultado.vacio_crudo is None


def test_respuesta_tarar_vacio_fuera_de_rango_queda_none():
    vacio = dict(VACIO_VALIDO, C1=8388608.0)
    resultado = m.parsear_respuesta(_respuesta_tarar(vacio_crudo=vacio))
    assert isinstance(resultado, m.Respuesta)
    assert resultado.vacio_crudo is None


@pytest.mark.parametrize("lecturas", [0, True, 1.0])
def test_respuesta_tarar_lecturas_invalidas_quedan_none(lecturas):
    resultado = m.parsear_respuesta(_respuesta_tarar(lecturas=lecturas))
    assert isinstance(resultado, m.Respuesta)
    assert resultado.lecturas is None
    assert resultado.vacio_crudo == VACIO_VALIDO


def test_respuesta_aceptada_ignora_campos_de_tara():
    msg = {
        "tipo": "respuesta",
        "id": "c1",
        "resultado": "aceptado",
        "vacio_crudo": dict(VACIO_VALIDO),
        "lecturas": 30,
    }
    resultado = m.parsear_respuesta(msg)
    assert isinstance(resultado, m.Respuesta)
    assert resultado.vacio_crudo is None
    assert resultado.lecturas is None


# --- comando -------------------------------------------------------------

def test_comando_iniciar_incluye_prueba_id():
    assert m.comando("iniciar", "c1", "uuid") == {
        "tipo": "iniciar",
        "id": "c1",
        "prueba_id": "uuid",
    }


def test_comando_tarar_sin_prueba_id():
    assert m.comando("tarar", "c3") == {"tipo": "tarar", "id": "c3"}


def test_comando_tarar_con_lecturas():
    assert m.comando("tarar", "c3", lecturas=30) == {"tipo": "tarar", "id": "c3", "lecturas": 30}
