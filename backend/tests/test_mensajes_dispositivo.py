"""Tests del contrato ESP32 <-> backend v1.0 (funciones puras, plan 002 §3.1 y §3.4).

Estos tests se escribieron antes que `app/domain/mensajes_dispositivo.py` (T04 → T05).
"""

import uuid

from app.domain import mensajes_dispositivo as m

UUID_VALIDO = str(uuid.uuid4())


def _muestra_valida(**cambios):
    """Devuelve una muestra válida; `cambios` sobrescribe campos (None elimina el campo)."""
    msg = {
        "tipo": "muestra",
        "prueba_id": UUID_VALIDO,
        "seq": 0,
        "t_ms": 1234,
        "celdas_kg": {"C1": 10.012, "C2": 9.987, "C3": 10.031, "C4": 10.004},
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
        "calibracion": "SIMULADO",
    }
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
    assert resultado.calibracion == "SIMULADO"


def test_presentacion_sin_firmware_devuelve_motivo():
    assert isinstance(m.parsear_presentacion(_presentacion_valida(firmware=None)), str)


def test_presentacion_origen_desconocido_devuelve_motivo():
    assert isinstance(m.parsear_presentacion(_presentacion_valida(origen="otro")), str)


def test_presentacion_calibracion_vacia_devuelve_motivo():
    assert isinstance(m.parsear_presentacion(_presentacion_valida(calibracion="")), str)


# --- validar_muestra -----------------------------------------------------

def test_muestra_valida_devuelve_objeto():
    resultado = m.validar_muestra(_muestra_valida(), "simulado")
    assert isinstance(resultado, m.MuestraDisp)
    assert resultado.prueba_id == UUID_VALIDO
    assert resultado.seq == 0
    assert resultado.t_ms == 1234
    assert set(resultado.celdas_kg) == {"C1", "C2", "C3", "C4"}


def test_muestra_sin_seq_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(seq=None), "simulado"), str)


def test_muestra_seq_negativo_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(seq=-1), "simulado"), str)


def test_muestra_seq_bool_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(seq=True), "simulado"), str)


def test_muestra_t_ms_str_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(t_ms="1234"), "simulado"), str)


def test_muestra_sin_celdas_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_kg=None), "simulado"), str)


def test_muestra_tres_celdas_devuelve_motivo():
    celdas = {"C1": 1.0, "C2": 1.0, "C3": 1.0}
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_kg=celdas), "simulado"), str)


def test_muestra_cinco_celdas_devuelve_motivo():
    celdas = {"C1": 1.0, "C2": 1.0, "C3": 1.0, "C4": 1.0, "C5": 1.0}
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_kg=celdas), "simulado"), str)


def test_muestra_claves_distintas_de_c1_c4_devuelve_motivo():
    celdas = {"A": 1.0, "B": 1.0, "C": 1.0, "D": 1.0}
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_kg=celdas), "simulado"), str)


def test_muestra_valor_no_numerico_devuelve_motivo():
    celdas = {"C1": "abc", "C2": 1.0, "C3": 1.0, "C4": 1.0}
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_kg=celdas), "simulado"), str)


def test_muestra_nan_devuelve_motivo():
    celdas = {"C1": float("nan"), "C2": 1.0, "C3": 1.0, "C4": 1.0}
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_kg=celdas), "simulado"), str)


def test_muestra_inf_devuelve_motivo():
    celdas = {"C1": float("inf"), "C2": 1.0, "C3": 1.0, "C4": 1.0}
    assert isinstance(m.validar_muestra(_muestra_valida(celdas_kg=celdas), "simulado"), str)


def test_muestra_origen_distinto_al_declarado_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(origen="real"), "simulado"), str)


def test_muestra_prueba_id_no_uuid_devuelve_motivo():
    assert isinstance(m.validar_muestra(_muestra_valida(prueba_id="no-uuid"), "simulado"), str)


def test_muestra_valores_negativos_finitos_son_validos():
    # La validación no comprueba rangos físicos: un peso negativo finito se acepta.
    celdas = {"C1": -0.5, "C2": -0.001, "C3": 0.0, "C4": 12.3}
    resultado = m.validar_muestra(_muestra_valida(celdas_kg=celdas), "simulado")
    assert isinstance(resultado, m.MuestraDisp)
    assert resultado.celdas_kg["C1"] == -0.5


# --- parsear_respuesta ---------------------------------------------------

def test_respuesta_aceptada():
    resultado = m.parsear_respuesta({"tipo": "respuesta", "id": "c1", "resultado": "aceptado"})
    assert isinstance(resultado, m.Respuesta)
    assert resultado.id == "c1"
    assert resultado.resultado == "aceptado"
    assert resultado.motivo is None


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


# --- comando -------------------------------------------------------------

def test_comando_iniciar_incluye_prueba_id():
    assert m.comando("iniciar", "c1", "uuid") == {
        "tipo": "iniciar",
        "id": "c1",
        "prueba_id": "uuid",
    }


def test_comando_tarar_sin_prueba_id():
    assert m.comando("tarar", "c3") == {"tipo": "tarar", "id": "c3"}
