"""Tests de la API REST de pruebas (002 plan §3.2, tareas T15/T16).

Usan `with TestClient(app) as cliente:` para ejecutar el `lifespan` y el bucle de eventos
del servicio. El servicio en memoria y su repositorio falso los instala `conftest.py`.
"""

import uuid

import pytest
from falsos import ConexionFalsa, presentacion
from fastapi.testclient import TestClient

from app.infra import db_checks
from app.main import app


def _conectar(servicio, auto: str | None = "aceptado") -> ConexionFalsa:
    """Registra un dispositivo de prueba que contesta a los comandos según `auto`."""
    conexion = ConexionFalsa(auto=auto)
    conexion.servicio = servicio
    assert servicio.registrar_dispositivo(conexion, presentacion()) is None
    return conexion


def _repo(servicio):
    """Repositorio falso del servicio (para simular PostgreSQL caído en un test)."""
    return servicio._repo


CUERPO_VALIDO = {"condicion": 1, "duracion_s": 30}


def test_estado_sin_dispositivo(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.get("/estado")
    assert r.status_code == 200
    datos = r.json()
    assert set(datos) == {
        "dispositivo",
        "prueba_activa",
        "descartadas_sin_prueba",
        "calibracion",
        "cero",
    }
    assert set(datos["dispositivo"]) == {
        "conectado",
        "firmware",
        "origen",
        "contrato",
        "conectado_desde",
        "ultima_tara",
        "ultimo_vacio",
        "reenvios",
    }
    assert datos["dispositivo"] == {
        "conectado": False,
        "firmware": None,
        "origen": None,
        "contrato": None,
        "conectado_desde": None,
        "ultima_tara": None,
        "ultimo_vacio": None,
        "reenvios": 0,
    }
    assert datos["prueba_activa"] is None
    assert datos["descartadas_sin_prueba"] == 0
    # Sin calibración ni ceros en la base de datos (memoria): ambos orígenes vacíos
    assert datos["calibracion"] == {
        "disponible": True,
        "vigente": {"real": None, "simulado": None},
        "en_curso": None,
        "pendientes_de_guardar": [],
    }
    assert datos["cero"] == {"real": None, "simulado": None}


def test_estado_con_dispositivo(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        datos = cliente.get("/estado").json()
    dispositivo = datos["dispositivo"]
    assert dispositivo["conectado"] is True
    assert dispositivo["firmware"] == "simulador-0.1"
    assert dispositivo["origen"] == "simulado"
    assert "calibracion" not in dispositivo
    assert dispositivo["contrato"] == "1.0"
    assert dispositivo["conectado_desde"] is not None


def test_iniciar_prueba_devuelve_201(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        r = cliente.post("/pruebas", json=CUERPO_VALIDO)
    assert r.status_code == 201
    prueba = r.json()["prueba"]
    assert prueba["estado"] == "activa"
    assert prueba["origen"] == "simulado"
    assert prueba["condicion"] == 1
    assert prueba["calibracion"] == "SIMULADO"
    uuid.UUID(prueba["id"])


@pytest.mark.parametrize(
    "cuerpo",
    [
        None,
        {"duracion_s": 30},
        {"condicion": 0, "duracion_s": 30},
        {"condicion": 5, "duracion_s": 30},
        {"condicion": "1", "duracion_s": 30},
        {"condicion": 1},
        {"condicion": 1, "duracion_s": 0},
        {"condicion": 1, "duracion_s": -1},
        {"condicion": 1, "duracion_s": "x"},
        {"condicion": 1, "duracion_s": True},
    ],
)
def test_iniciar_con_cuerpo_invalido_422(servicio_en_memoria, cuerpo):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        r = cliente.post("/pruebas", json=cuerpo)
    assert r.status_code == 422


def test_iniciar_sin_dispositivo_409(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post("/pruebas", json=CUERPO_VALIDO)
    assert r.status_code == 409
    assert r.json()["error"]["codigo"] == "dispositivo_no_conectado"
    assert "mensaje" in r.json()["error"]


def test_segundo_inicio_409_prueba_activa(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        primera = cliente.post("/pruebas", json=CUERPO_VALIDO).json()["prueba"]
        r = cliente.post("/pruebas", json=CUERPO_VALIDO)
    assert r.status_code == 409
    error = r.json()["error"]
    assert error["codigo"] == "prueba_activa"
    assert error["prueba_id"] == primera["id"]


def test_detener_prueba_devuelve_200(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        prueba = cliente.post("/pruebas", json=CUERPO_VALIDO).json()["prueba"]
        r = cliente.post(f"/pruebas/{prueba['id']}/detener")
    assert r.status_code == 200
    datos = r.json()
    assert datos["prueba"]["estado"] == "detenida"
    assert datos["prueba"]["fin"] is not None
    assert datos["advertencias"] == []


def test_detener_otra_vez_409_prueba_no_activa(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        prueba = cliente.post("/pruebas", json=CUERPO_VALIDO).json()["prueba"]
        cliente.post(f"/pruebas/{prueba['id']}/detener")
        r = cliente.post(f"/pruebas/{prueba['id']}/detener")
    assert r.status_code == 409
    assert r.json()["error"]["codigo"] == "prueba_no_activa"


def test_detener_con_id_no_uuid_422(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post("/pruebas/no-es-uuid/detener")
    assert r.status_code == 422


def test_tarar_devuelve_200(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        r = cliente.post("/dispositivo/tarar")
    assert r.status_code == 200
    datos = r.json()
    assert datos["resultado"] == "terminado"
    assert datos["ultima_tara"] is not None
    assert set(datos["vacio_crudo"]) == {"C1", "C2", "C3", "C4"}
    assert datos["lecturas"] >= 1
    # Sin contexto de calibración (fixture de la 002) no hay cero que registrar
    assert datos["cero_id"] is None


def test_tarar_con_contexto_devuelve_cero_id(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    servicio_en_memoria._contexto = app.state.calibraciones._repo
    with TestClient(app) as cliente:
        datos = cliente.post("/dispositivo/tarar").json()
    uuid.UUID(datos["cero_id"])


def test_tarar_guarda_el_vacio_en_estado(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        datos = cliente.post("/dispositivo/tarar").json()
        estado = cliente.get("/estado").json()
    assert estado["dispositivo"]["ultimo_vacio"] == {
        "vacio_crudo": datos["vacio_crudo"],
        "lecturas": datos["lecturas"],
    }


def test_tarar_sin_vacio_valido_502_dispositivo_rechazo(servicio_en_memoria):
    conexion = _conectar(servicio_en_memoria)
    conexion.tara_con_vacio = False
    with TestClient(app) as cliente:
        r = cliente.post("/dispositivo/tarar")
    assert r.status_code == 502
    assert r.json()["error"]["codigo"] == "dispositivo_rechazo"


def test_tarar_con_prueba_activa_409(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        prueba = cliente.post("/pruebas", json=CUERPO_VALIDO).json()["prueba"]
        r = cliente.post("/dispositivo/tarar")
    assert r.status_code == 409
    error = r.json()["error"]
    assert error["codigo"] == "prueba_activa"
    assert error["prueba_id"] == prueba["id"]


def test_iniciar_rechazado_502_con_prueba_id(servicio_en_memoria):
    _conectar(servicio_en_memoria, auto="rechazado")
    with TestClient(app) as cliente:
        r = cliente.post("/pruebas", json=CUERPO_VALIDO)
    assert r.status_code == 502
    error = r.json()["error"]
    assert error["codigo"] == "dispositivo_rechazo"
    uuid.UUID(error["prueba_id"])


def test_postgres_caido_503(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    _repo(servicio_en_memoria).falla_crear = True
    with TestClient(app) as cliente:
        r = cliente.post("/pruebas", json=CUERPO_VALIDO)
    assert r.status_code == 503
    assert r.json()["error"]["codigo"] == "postgres_no_disponible"


def test_error_de_dominio_tiene_forma_uniforme(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post("/dispositivo/tarar")
    assert r.status_code == 409
    error = r.json()["error"]
    assert set(error) >= {"codigo", "mensaje"}
    assert isinstance(error["mensaje"], str)


def test_vacio_posterior_prueba_desconocida_404(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        r = cliente.post(f"/pruebas/{uuid.uuid4()}/vacio")
    assert r.status_code == 404
    assert r.json()["error"]["codigo"] == "prueba_no_encontrada"


def test_vacio_posterior_con_id_no_uuid_422(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post("/pruebas/no-es-uuid/vacio")
    assert r.status_code == 422


def test_health_sigue_con_tres_claves(monkeypatch):
    monkeypatch.setattr(db_checks, "check_postgres", lambda s: True)
    monkeypatch.setattr(db_checks, "check_mongo", lambda s: True)
    with TestClient(app) as cliente:
        r = cliente.get("/health")
    assert r.status_code == 200
    assert set(r.json()) == {"estado", "postgres", "mongo"}
