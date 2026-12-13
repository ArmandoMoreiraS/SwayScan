"""Tests del WebSocket del dispositivo `/ws/dispositivo` (002 plan §3.1, tareas T17/T18).

Usan `with TestClient(app) as cliente:` y el servicio en memoria de `conftest.py`. Como el
servidor procesa las tramas en otro hilo/bucle, el estado se comprueba con `_esperar`.
"""

import json
import time
import uuid

import pytest
from falsos import muestra_json
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app

RUTA = "/ws/dispositivo"


def _presentacion(**cambios) -> str:
    """Presentación válida del contrato 1.0 (firmware simulado, sin calibración)."""
    datos = {
        "tipo": "presentacion",
        "contrato": "1.0",
        "firmware": "simulador-0.1",
        "origen": "simulado",
    }
    datos.update(cambios)
    return json.dumps(datos)


def _esperar(condicion, limite: float = 2.0) -> bool:
    """Reintenta `condicion` hasta que sea verdadera o se agote `limite` segundos."""
    fin = time.monotonic() + limite
    while time.monotonic() < fin:
        if condicion():
            return True
        time.sleep(0.02)
    return condicion()


def _estado(cliente) -> dict:
    return cliente.get("/estado").json()


def test_presentacion_valida_conecta_dispositivo():
    with TestClient(app) as cliente, cliente.websocket_connect(RUTA) as ws:
        ws.send_text(_presentacion())
        assert _esperar(lambda: _estado(cliente)["dispositivo"]["conectado"])
        dispositivo = _estado(cliente)["dispositivo"]
        assert dispositivo["firmware"] == "simulador-0.1"
        assert dispositivo["origen"] == "simulado"
        assert "calibracion" not in dispositivo
        assert dispositivo["contrato"] == "1.0"


def test_presentacion_con_calibracion_extra_se_acepta_y_se_ignora():
    with TestClient(app) as cliente, cliente.websocket_connect(RUTA) as ws:
        ws.send_text(_presentacion(calibracion="X"))
        assert _esperar(lambda: _estado(cliente)["dispositivo"]["conectado"])
        dispositivo = _estado(cliente)["dispositivo"]
        assert dispositivo["conectado"] is True
        assert "calibracion" not in dispositivo


def test_conexion_sin_presentacion_se_cierra_4003(monkeypatch):
    monkeypatch.setattr("app.ws.dispositivo.TIMEOUT_PRESENTACION_S", 0.3)
    with (
        TestClient(app) as cliente,
        cliente.websocket_connect(RUTA) as ws,
        pytest.raises(WebSocketDisconnect) as aviso,
    ):
        ws.receive_text()
    assert aviso.value.code == 4003


def test_primer_mensaje_que_no_es_presentacion_cierra_4003():
    with TestClient(app) as cliente, cliente.websocket_connect(RUTA) as ws:
        ws.send_text(muestra_json(str(uuid.uuid4()), 0))
        with pytest.raises(WebSocketDisconnect) as aviso:
            ws.receive_text()
    assert aviso.value.code == 4003


def test_contrato_incompatible_cierra_4001_y_no_registra():
    with TestClient(app) as cliente:
        with cliente.websocket_connect(RUTA) as ws:
            ws.send_text(_presentacion(contrato="2.0"))
            with pytest.raises(WebSocketDisconnect) as aviso:
                ws.receive_text()
        assert aviso.value.code == 4001
        assert _estado(cliente)["dispositivo"]["conectado"] is False


def test_segunda_conexion_cierra_4002_y_la_primera_sigue():
    with TestClient(app) as cliente, cliente.websocket_connect(RUTA) as primera:
        primera.send_text(_presentacion())
        assert _esperar(lambda: _estado(cliente)["dispositivo"]["conectado"])
        with cliente.websocket_connect(RUTA) as segunda:
            segunda.send_text(_presentacion())
            with pytest.raises(WebSocketDisconnect) as aviso:
                segunda.receive_text()
        assert aviso.value.code == 4002
        assert _estado(cliente)["dispositivo"]["conectado"] is True


def test_al_cerrar_el_ws_vuelve_a_no_conectado():
    with TestClient(app) as cliente:
        with cliente.websocket_connect(RUTA) as ws:
            ws.send_text(_presentacion())
            assert _esperar(lambda: _estado(cliente)["dispositivo"]["conectado"])
        assert _esperar(lambda: _estado(cliente)["dispositivo"]["conectado"] is False)


def test_muestra_sin_prueba_se_cuenta_como_descartada():
    with TestClient(app) as cliente, cliente.websocket_connect(RUTA) as ws:
        ws.send_text(_presentacion())
        assert _esperar(lambda: _estado(cliente)["dispositivo"]["conectado"])
        ws.send_text(muestra_json(str(uuid.uuid4()), 0))
        assert _esperar(lambda: _estado(cliente)["descartadas_sin_prueba"] == 1)


def test_texto_no_json_no_cierra_la_conexion():
    with TestClient(app) as cliente, cliente.websocket_connect(RUTA) as ws:
        ws.send_text(_presentacion())
        assert _esperar(lambda: _estado(cliente)["dispositivo"]["conectado"])
        ws.send_text("esto no es json")
        ws.send_text(muestra_json(str(uuid.uuid4()), 0))
        assert _esperar(lambda: _estado(cliente)["descartadas_sin_prueba"] == 2)
        assert _estado(cliente)["dispositivo"]["conectado"] is True
