"""Tests del ESP32 virtual de la verificación del puente USB (spec 004, tarea T14). SIMULADO.

El `Esp32Virtual` es un doble SIMULADO del firmware: cumple `Serie` del puente y emite datos inventados.
Cubren RF-18 (ESP32 virtual como serie) y RF-19 (protocolo completo sin hardware).
Los tiempos son reales y cortos (`intervalo_s` y `retardo_tara_s` reducidos).
"""

import json
import time

import falsos_puente  # noqa: F401  (inserta scripts/ en sys.path)
import pytest

PRUEBA_ID = "7d1c2b3a-4e5f-4a6b-8c9d-0e1f2a3b4c5d"  # UUID SIMULADO
CELDAS = ("C1", "C2", "C3", "C4")
LIMITE_24_BITS = (-8_388_608, 8_388_607)


def _crear(**kw):
    """Crea un `Esp32Virtual` SIMULADO. El import es perezoso: la colección no depende de T15."""
    from verificacion.esp32_virtual import Esp32Virtual

    return Esp32Virtual(**kw)


@pytest.fixture
def virtual():
    """ESP32 virtual SIMULADO con tiempos cortos; se cierra al terminar el test."""
    v = _crear(intervalo_s=0.02, retardo_tara_s=0.05)
    yield v
    v.close()


def _json(linea: bytes) -> dict | None:
    """Mensaje JSON de una línea del ESP32, o None si es comentario o no es JSON."""
    texto = linea.decode("utf-8").strip()
    if not texto or texto.startswith("#"):
        return None
    try:
        return json.loads(texto)
    except ValueError:
        return None


def _esperar_linea(v, prefijo: str, timeout: float = 2.0) -> bytes:
    """Lee hasta encontrar una línea que empiece por `prefijo`."""
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        linea = v.readline()
        if linea.decode("utf-8").startswith(prefijo):
            return linea
    raise AssertionError(f"no llegó una línea que empiece por {prefijo!r}")


def _esperar_mensaje(v, cumple, timeout: float = 2.0) -> dict:
    """Lee hasta encontrar un mensaje JSON que cumpla `cumple`."""
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        mensaje = _json(v.readline())
        if mensaje is not None and cumple(mensaje):
            return mensaje
    raise AssertionError("no llegó el mensaje esperado")


def _leer_durante(v, segundos: float) -> list[dict]:
    """Lee todos los mensajes JSON que lleguen durante `segundos`."""
    fin = time.monotonic() + segundos
    mensajes = []
    while time.monotonic() < fin:
        mensaje = _json(v.readline())
        if mensaje is not None:
            mensajes.append(mensaje)
    return mensajes


def _es_respuesta(id_: str):
    return lambda m: m.get("tipo") == "respuesta" and m.get("id") == id_


def _iniciar(v, id_: str = "i1") -> None:
    v.write(json.dumps({"tipo": "iniciar", "id": id_, "prueba_id": PRUEBA_ID}).encode() + b"\n")
    aceptado = _esperar_mensaje(v, _es_respuesta(id_))
    assert aceptado["resultado"] == "aceptado"


def test_arranque_es_linea_de_comentario_marcada_simulado(virtual):
    """(a) La primera línea es el arranque `# SwayScan ...` y se marca SIMULADO."""
    linea = _esperar_linea(virtual, "# SwayScan").decode("utf-8")
    assert "SIMULADO" in linea


def test_presentar_responde_presentacion_simulada(virtual):
    """(b) `presentar` -> una línea JSON `presentacion` (contrato 1.0, origen simulado)."""
    virtual.write(b'{"tipo":"presentar"}\n')
    mensaje = _esperar_mensaje(virtual, lambda m: m.get("tipo") == "presentacion")
    assert mensaje["contrato"] == "1.0"
    assert mensaje["origen"] == "simulado"
    assert mensaje["firmware"] == "swayscan-fw-0.2-usb"
    assert virtual.lineas_recibidas[-1] == '{"tipo":"presentar"}'


def test_tarar_responde_vacio_crudo_con_30_lecturas(virtual):
    """(c) `tarar` con id -> `respuesta` terminado con `vacio_crudo` C1..C4 y `lecturas` 30. SIMULADO."""
    virtual.write(b'{"tipo":"tarar","id":"c1"}\n')
    respuesta = _esperar_mensaje(virtual, _es_respuesta("c1"))
    assert respuesta["resultado"] == "terminado"
    assert set(respuesta["vacio_crudo"]) == set(CELDAS)
    assert respuesta["lecturas"] == 30


def test_iniciar_emite_muestras_con_seq_consecutivo_y_enteros_de_24_bits(virtual):
    """(d) `iniciar` -> `aceptado`, luego `muestra` con `seq` 0,1,2... enteros dentro de 24 bits. SIMULADO."""
    virtual.write(
        json.dumps({"tipo": "iniciar", "id": "i1", "prueba_id": PRUEBA_ID}).encode() + b"\n"
    )
    assert _esperar_mensaje(virtual, _es_respuesta("i1"))["resultado"] == "aceptado"
    muestras = []
    while len(muestras) < 3:
        muestras.append(_esperar_mensaje(virtual, lambda m: m.get("tipo") == "muestra"))
    assert [m["seq"] for m in muestras] == [0, 1, 2]
    for muestra in muestras:
        assert muestra["prueba_id"] == PRUEBA_ID
        assert muestra["origen"] == "simulado"
        assert set(muestra["celdas_crudo"]) == set(CELDAS)
        for valor in muestra["celdas_crudo"].values():
            assert type(valor) is int
            assert LIMITE_24_BITS[0] <= valor <= LIMITE_24_BITS[1]


def test_sin_iniciar_no_hay_muestras(virtual):
    """(d, bis) Sin `iniciar` el ESP32 virtual no envía `muestra`."""
    assert [m for m in _leer_durante(virtual, 0.3) if m.get("tipo") == "muestra"] == []


def test_detener_acepta_y_no_salen_mas_muestras(virtual):
    """(e) `detener` -> `aceptado` y, después, ninguna `muestra`. SIMULADO."""
    _iniciar(virtual)
    _esperar_mensaje(virtual, lambda m: m.get("tipo") == "muestra")
    virtual.write(
        json.dumps({"tipo": "detener", "id": "d1", "prueba_id": PRUEBA_ID}).encode() + b"\n"
    )
    assert _esperar_mensaje(virtual, _es_respuesta("d1"))["resultado"] == "aceptado"
    assert [m for m in _leer_durante(virtual, 0.3) if m.get("tipo") == "muestra"] == []


def test_presentar_durante_prueba_la_detiene(virtual):
    """(f) `presentar` durante una prueba la detiene y responde `presentacion`."""
    _iniciar(virtual)
    _esperar_mensaje(virtual, lambda m: m.get("tipo") == "muestra")
    virtual.write(b'{"tipo":"presentar"}\n')
    _esperar_mensaje(virtual, lambda m: m.get("tipo") == "presentacion")
    assert [m for m in _leer_durante(virtual, 0.3) if m.get("tipo") == "muestra"] == []


def test_frecuencia_de_muestras_cercana_a_10_hz():
    """(g) Con `intervalo_s=0.1`, en 1.0 s salen entre 8 y 12 muestras. SIMULADO."""
    v = _crear(intervalo_s=0.1)
    try:
        _iniciar(v)
        muestras = [m for m in _leer_durante(v, 1.0) if m.get("tipo") == "muestra"]
        assert 8 <= len(muestras) <= 12
    finally:
        v.close()


def test_caer_hace_fallar_lectura_y_escritura():
    """(h) `caer()` -> `readline` y `write` lanzan OSError (cable desenchufado simulado)."""
    v = _crear()
    v.caer()
    with pytest.raises(OSError):
        v.readline()
    with pytest.raises(OSError):
        v.write(b'{"tipo":"presentar"}\n')
    v.close()


def test_reiniciar_vuelve_a_emitir_arranque_y_detiene_muestras(virtual):
    """(h, bis) `reiniciar()` -> vuelve a salir la línea de arranque y se detienen las muestras."""
    _iniciar(virtual)
    _esperar_mensaje(virtual, lambda m: m.get("tipo") == "muestra")
    virtual.reiniciar()
    assert _esperar_linea(virtual, "# SwayScan").decode("utf-8").startswith("# SwayScan")
    assert [m for m in _leer_durante(virtual, 0.3) if m.get("tipo") == "muestra"] == []


def test_lineas_mal_formadas_se_ignoran_sin_excepcion(virtual):
    """(i) Basura, JSON sin `tipo` y líneas vacías no lanzan excepción; el protocolo sigue. SIMULADO."""
    virtual.write(b"basura no json\n")
    virtual.write(b'{"sin":"tipo"}\n')
    virtual.write(b"\n")
    virtual.write(b'{"tipo":"presentar"}\n')
    _esperar_mensaje(virtual, lambda m: m.get("tipo") == "presentacion")


def test_tarar_durante_prueba_se_rechaza(virtual):
    """Una `tarar` con prueba activa responde `rechazado` (plan §3.4)."""
    _iniciar(virtual)
    virtual.write(b'{"tipo":"tarar","id":"c2"}\n')
    respuesta = _esperar_mensaje(virtual, _es_respuesta("c2"))
    assert respuesta["resultado"] == "rechazado"


def test_linea_demasiado_larga_se_ignora_con_aviso(virtual):
    """Una línea de más de 511 caracteres se ignora y el ESP32 lo indica con una línea `#`. SIMULADO."""
    virtual.write(b'{"tipo":"presentar","relleno":"' + b"x" * 600 + b'"}\n')
    _esperar_linea(virtual, "# línea demasiado larga")
    assert _leer_durante(virtual, 0.2) == []
