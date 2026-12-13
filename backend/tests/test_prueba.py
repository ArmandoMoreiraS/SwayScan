"""Tests del seguimiento de una prueba (plan 002 §3.1 reglas de secuencia, §3.2 y §3.4).

Se escribieron antes que `app/domain/prueba.py` (T06 → T07). Los tiempos de recepción
se pasan por parámetro: no hay relojes en el dominio.
"""

import uuid
from datetime import UTC, datetime

from app.domain.prueba import Contadores, EstadoPrueba, SeguimientoPrueba


def _seguimiento() -> SeguimientoPrueba:
    return SeguimientoPrueba(
        id=str(uuid.uuid4()),
        condicion=1,
        duracion_s=30.0,
        inicio=datetime.now(UTC),
        origen="simulado",
        calibracion="SIMULADO",
        firmware="simulador-0.1",
        contrato="1.0",
    )


def test_secuencia_correcta_sin_perdidas():
    seg = _seguimiento()
    for seq in range(5):
        assert seg.registrar_valida(seq, float(seq) * 0.1) == "valida"
    assert seg.contadores.validas == 5
    assert seg.contadores.recibidas == 5
    assert seg.contadores.perdidas == 0


def test_primera_muestra_con_seq_mayor_que_cero_cuenta_perdidas():
    seg = _seguimiento()
    assert seg.registrar_valida(3, 0.0) == "valida"
    assert seg.contadores.perdidas == 3


def test_salto_de_secuencia_suma_perdidas():
    seg = _seguimiento()
    for seq in range(5):
        seg.registrar_valida(seq, float(seq) * 0.1)
    assert seg.registrar_valida(8, 0.5) == "valida"
    assert seg.contadores.perdidas == 3
    assert seg.contadores.validas == 6


def test_repetir_seq_es_duplicada():
    seg = _seguimiento()
    seg.registrar_valida(0, 0.0)
    assert seg.registrar_valida(0, 0.1) == "duplicada"
    assert seg.contadores.duplicadas == 1
    assert seg.contadores.validas == 1
    assert seg.contadores.recibidas == 2


def test_seq_menor_al_ultimo_es_fuera_de_orden():
    seg = _seguimiento()
    for seq in range(5):
        seg.registrar_valida(seq, float(seq) * 0.1)
    assert seg.registrar_valida(2, 0.5) == "fuera_de_orden"
    assert seg.contadores.fuera_de_orden == 1
    assert seg.contadores.validas == 5
    assert seg.contadores.recibidas == 6


def test_muestra_invalida_suma_invalidas_y_recibidas():
    seg = _seguimiento()
    seg.registrar_invalida()
    assert seg.contadores.invalidas == 1
    assert seg.contadores.recibidas == 1
    assert seg.contadores.validas == 0


def test_descartadas_es_suma_de_invalidas_fuera_de_orden_y_duplicadas():
    seg = _seguimiento()
    seg.registrar_valida(0, 0.0)
    seg.registrar_valida(0, 0.1)  # duplicada
    seg.registrar_valida(1, 0.2)
    seg.registrar_valida(0, 0.3)  # fuera de orden
    seg.registrar_invalida()
    c = seg.contadores
    assert c.descartadas == c.invalidas + c.fuera_de_orden + c.duplicadas == 3


def test_frecuencia_none_con_menos_de_dos_validas():
    seg = _seguimiento()
    assert seg.frecuencia_hz() is None
    seg.registrar_valida(0, 0.0)
    assert seg.frecuencia_hz() is None


def test_frecuencia_diez_hz_con_once_validas_a_100_ms():
    seg = _seguimiento()
    for seq in range(11):
        seg.registrar_valida(seq, seq * 0.1)
    assert abs(seg.frecuencia_hz() - 10.0) <= 0.01


def test_frecuencia_ignora_duplicadas():
    seg = _seguimiento()
    for seq in range(11):
        seg.registrar_valida(seq, seq * 0.1)
    seg.registrar_valida(5, 0.55)  # duplicada, no debe alterar la frecuencia
    assert abs(seg.frecuencia_hz() - 10.0) <= 0.01


def test_a_dict_activa_tiene_claves_del_contrato_rest():
    seg = _seguimiento()
    prueba = seg.a_dict(EstadoPrueba.ACTIVA, None)
    assert set(prueba) == {
        "id",
        "condicion",
        "duracion_s",
        "estado",
        "inicio",
        "fin",
        "origen",
        "calibracion",
        "firmware",
        "contrato_dispositivo",
        "contadores",
        "calibracion_id",
        "cero_id",
        "cero_usado",
    }
    assert prueba["estado"] == "activa"
    assert prueba["fin"] is None
    assert prueba["inicio"] == seg.inicio.isoformat()
    assert set(prueba["contadores"]) == {
        "recibidas",
        "validas",
        "descartadas",
        "invalidas",
        "fuera_de_orden",
        "duplicadas",
        "perdidas",
        "frecuencia_hz",
    }
    assert prueba["contadores"]["frecuencia_hz"] is None


def test_ids_de_calibracion_por_defecto_son_none():
    prueba = _seguimiento().a_dict(EstadoPrueba.ACTIVA, None)
    assert prueba["calibracion_id"] is None
    assert prueba["cero_id"] is None
    assert prueba["cero_usado"] is None


def test_a_dict_expone_ids_de_calibracion_y_cero():
    seg = SeguimientoPrueba(
        id=str(uuid.uuid4()),
        condicion=1,
        duracion_s=30.0,
        inicio=datetime.now(UTC),
        origen="real",
        calibracion="cal-3",
        firmware="fw-1",
        contrato="1.0",
        calibracion_id="11111111-1111-1111-1111-111111111111",
        cero_id="22222222-2222-2222-2222-222222222222",
        cero_usado="anterior",
    )
    prueba = seg.a_dict(EstadoPrueba.ACTIVA, None)
    assert prueba["calibracion_id"] == "11111111-1111-1111-1111-111111111111"
    assert prueba["cero_id"] == "22222222-2222-2222-2222-222222222222"
    assert prueba["cero_usado"] == "anterior"


def test_a_dict_redondea_frecuencia_a_dos_decimales():
    seg = _seguimiento()
    # 3 muestras válidas en 3 s -> (3-1)/3 = 0.666... Hz, debe salir redondeada a 0.67
    for seq, t in ((0, 0.0), (1, 1.0), (2, 3.0)):
        seg.registrar_valida(seq, t)
    prueba = seg.a_dict(EstadoPrueba.COMPLETADA, datetime.now(UTC))
    assert prueba["contadores"]["frecuencia_hz"] == 0.67
    assert prueba["estado"] == "completada"
    assert prueba["fin"] is not None


def test_contadores_a_dict_expone_descartadas():
    c = Contadores(recibidas=4, validas=1, invalidas=1, fuera_de_orden=1, duplicadas=1)
    assert c.descartadas == 3
    assert c.a_dict(None)["descartadas"] == 3


def test_calibracion_para_simulado_es_simulado():
    # Import diferido: hasta T39 `calibracion_para` no existe y el test falla, no la colección
    from app.domain.prueba import calibracion_para

    assert calibracion_para("simulado") == "SIMULADO"


def test_calibracion_para_real_es_sin_calibracion():
    # Import diferido: hasta T39 `calibracion_para` no existe y el test falla, no la colección
    from app.domain.prueba import calibracion_para

    assert calibracion_para("real") == "sin_calibracion"


def test_calibracion_para_otro_origen_es_sin_calibracion():
    # Import diferido: hasta T39 `calibracion_para` no existe y el test falla, no la colección
    from app.domain.prueba import calibracion_para

    assert calibracion_para("otro") == "sin_calibracion"
