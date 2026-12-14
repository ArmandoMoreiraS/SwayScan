"""Tests del WebSocket de salida `/ws/stream` (spec 005, plan §3.1 y §3.2, T09).

Usan `with TestClient(app) as cliente:` y el servicio y el difusor en memoria que instala
`conftest.py`. El dispositivo es una `ConexionFalsa` registrada antes de conectar los clientes
del stream; las pruebas se arrancan y detienen por REST (todo se publica dentro del bucle de la
app). El cliente lento se modela a nivel de `Difusor`: el TestClient no aplica contrapresión.
Los valores de muestra son SIMULADOS (mecánica de `mecanica_simulada.py`).
"""

import asyncio
import json
import time

from falsos import ConexionFalsa, presentacion
from fastapi.testclient import TestClient
from mecanica_simulada import CERO

from app.main import app

RUTA_STREAM = "/ws/stream"
RUTA_DISPOSITIVO = "/ws/dispositivo"


def _presentacion_json() -> str:
    """Presentación válida del contrato 1.0 para el dispositivo real (SIMULADO)."""
    return json.dumps(
        {
            "tipo": "presentacion",
            "contrato": "1.0",
            "firmware": "simulador-0.1",
            "origen": "simulado",
        }
    )


def _conectar_dispositivo(servicio, generador=None) -> ConexionFalsa:
    """Dispositivo de prueba registrado en el servicio. Debe hacerse antes de conectar clientes."""
    conexion = ConexionFalsa(auto="aceptado")
    conexion.servicio = servicio
    conexion.generador = generador
    assert servicio.registrar_dispositivo(conexion, presentacion()) is None
    return conexion


def _leer_hasta(ws, tipo: str, limite: int = 2000) -> list[dict]:
    """Lee mensajes del stream hasta el primero de `tipo` (incluido)."""
    mensajes: list[dict] = []
    for _ in range(limite):
        mensaje = json.loads(ws.receive_text())
        mensajes.append(mensaje)
        if mensaje["tipo"] == tipo:
            return mensajes
    raise AssertionError(f"No llegó un mensaje `{tipo}`")


def _esperar(condicion, limite: float = 10.0) -> bool:
    """Reintenta `condicion` hasta que sea verdadera o se agote `limite` segundos."""
    fin = time.monotonic() + limite
    while time.monotonic() < fin:
        if condicion():
            return True
        time.sleep(0.02)
    return condicion()


def _iniciar(cliente, duracion_s: float = 30) -> dict:
    respuesta = cliente.post("/pruebas", json={"condicion": 1, "duracion_s": duracion_s})
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()["prueba"]


def _detener(cliente, prueba_id: str) -> None:
    respuesta = cliente.post(f"/pruebas/{prueba_id}/detener")
    assert respuesta.status_code == 200, respuesta.text


def _generador_crudos(seq: int) -> dict:
    """Muestras crudas constantes SIMULADAS (sin modelo: la prueba es `sin_calibracion`)."""
    return dict(CERO)


# (1) primer mensaje `estado` sin dispositivo
def test_primer_mensaje_es_estado_sin_dispositivo():
    with TestClient(app) as cliente, cliente.websocket_connect(RUTA_STREAM) as ws:
        estado = json.loads(ws.receive_text())

        assert estado["tipo"] == "estado"
        assert estado["contrato"] == "1.0"
        assert estado["dispositivo"]["conectado"] is False
        assert estado["prueba"] is None


# (2) dispositivo conectado
def test_estado_con_dispositivo_conectado_con_origen_simulado():
    _conectar_dispositivo(app.state.servicio)
    with TestClient(app) as cliente, cliente.websocket_connect(RUTA_STREAM) as ws:
        estado = json.loads(ws.receive_text())

        assert estado["dispositivo"]["conectado"] is True
        assert estado["dispositivo"]["origen"] == "simulado"
        assert estado["dispositivo"]["firmware"] == "simulador-0.1"


# (3) conexión a mitad de prueba
def test_cliente_a_mitad_de_prueba_recibe_estado_con_prueba_y_solo_muestras_posteriores():
    _conectar_dispositivo(app.state.servicio, generador=_generador_crudos)
    with TestClient(app) as cliente:
        prueba = _iniciar(cliente)
        assert _esperar(lambda: app.state.servicio.estado()["prueba_activa"]["contadores"]["validas"] >= 5)
        validas_antes = app.state.servicio.estado()["prueba_activa"]["contadores"]["validas"]

        with cliente.websocket_connect(RUTA_STREAM) as ws:
            estado = json.loads(ws.receive_text())
            assert estado["prueba"] is not None
            assert estado["prueba"]["prueba_id"] == prueba["id"]
            assert estado["prueba"]["conversion"] == "sin_calibracion"
            assert "tipo" not in estado["prueba"]

            muestra = _leer_hasta(ws, "muestra")[-1]
            assert muestra["prueba_id"] == prueba["id"]
            assert muestra["seq"] >= validas_antes

        _detener(cliente, prueba["id"])


# (4) varios clientes: mismo orden y mismas seq; uno se cierra a mitad
def test_tres_clientes_reciben_la_misma_secuencia_y_cerrar_uno_no_afecta_a_los_demas():
    _conectar_dispositivo(app.state.servicio, generador=_generador_crudos)
    with TestClient(app) as cliente, cliente.websocket_connect(RUTA_STREAM) as ws1, cliente.websocket_connect(
        RUTA_STREAM
    ) as ws3:
        ws1.receive_text()  # estado
        ws3.receive_text()  # estado
        with cliente.websocket_connect(RUTA_STREAM) as ws2:
            ws2.receive_text()  # estado
            _iniciar(cliente, duracion_s=0.3)
            parcial = [json.loads(ws2.receive_text()) for _ in range(5)]
        # ws2 se cierra a mitad de la prueba: ws1 y ws3 siguen recibiendo

        mensajes1 = _leer_hasta(ws1, "prueba_terminada")
        mensajes3 = _leer_hasta(ws3, "prueba_terminada")
        assert mensajes1 == mensajes3
        assert parcial == mensajes1[: len(parcial)]
        seqs = [m["seq"] for m in mensajes1 if m["tipo"] == "muestra"]
        assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)


# (5) mensajes del cliente ignorados
def test_mensajes_del_cliente_se_ignoran_y_la_conexion_sigue():
    _conectar_dispositivo(app.state.servicio)
    with TestClient(app) as cliente, cliente.websocket_connect(RUTA_STREAM) as ws:
        ws.receive_text()  # estado
        ws.send_text("hola")
        ws.send_text('{"tipo": "otra_cosa"}')
        ws.send_bytes(b"\x00\x01")

        prueba = _iniciar(cliente, duracion_s=30)
        assert _leer_hasta(ws, "prueba_iniciada")[-1]["prueba_id"] == prueba["id"]
        _detener(cliente, prueba["id"])


# (6) cliente lento: no frena a los demás y pierde sus muestras más antiguas (RF-14)
def test_cliente_lento_pierde_sus_muestras_antiguas_y_el_rapido_recibe_todas():
    servicio = app.state.servicio
    difusor = app.state.difusor
    _conectar_dispositivo(servicio, generador=_generador_crudos)
    lento = difusor.registrar(servicio.mensaje_estado())  # sin consumir: se modela el cliente lento

    with TestClient(app) as cliente, cliente.websocket_connect(RUTA_STREAM) as rapido:
        rapido.receive_text()  # estado
        prueba = _iniciar(cliente, duracion_s=60)
        assert _esperar(lambda: servicio.estado()["prueba_activa"]["contadores"]["validas"] >= 200)
        _detener(cliente, prueba["id"])

        mensajes_rapido = _leer_hasta(rapido, "prueba_terminada")
        terminada = mensajes_rapido[-1]
        total = terminada["contadores"]["validas"]
        muestras_rapido = [m for m in mensajes_rapido if m["tipo"] == "muestra"]
        assert len(muestras_rapido) == total

    assert lento.descartadas == total - 50
    assert lento.muestras_pendientes == 50
    mensajes_lento = asyncio.run(_consumir_hasta(lento, "prueba_terminada"))
    seqs_lento = [m["seq"] for m in mensajes_lento if m["tipo"] == "muestra"]
    assert seqs_lento == list(range(total - 50, total))
    assert mensajes_lento[-1]["tipo"] == "prueba_terminada"
    difusor.quitar(lento)


async def _consumir_hasta(cliente_stream, tipo: str) -> list[dict]:
    mensajes: list[dict] = []
    while True:
        mensaje = json.loads(await cliente_stream.siguiente())
        mensajes.append(mensaje)
        if mensaje["tipo"] == tipo:
            return mensajes


# (7) dispositivo desconectado llega al cliente tras la prueba
def test_desconexion_del_dispositivo_llega_al_cliente_del_stream():
    with TestClient(app) as cliente, cliente.websocket_connect(RUTA_STREAM) as ws:
        ws.receive_text()  # estado sin dispositivo
        with cliente.websocket_connect(RUTA_DISPOSITIVO) as dispositivo:
            dispositivo.send_text(_presentacion_json())
            conectado = _leer_hasta(ws, "dispositivo")[-1]
            assert conectado["conectado"] is True
        desconectado = _leer_hasta(ws, "dispositivo")[-1]
        assert desconectado["conectado"] is False
        assert desconectado["origen"] is None


# (8) sin fugas: un cliente desconectado sale del difusor
def test_cliente_desconectado_sale_del_difusor():
    difusor = app.state.difusor
    with (
        TestClient(app) as cliente,
        cliente.websocket_connect(RUTA_STREAM) as ws1,
        cliente.websocket_connect(RUTA_STREAM) as ws2,
    ):
        ws1.receive_text()
        ws2.receive_text()
        assert len(difusor._clientes) == 2
        ws2.close()
        assert _esperar(lambda: len(difusor._clientes) == 1)
