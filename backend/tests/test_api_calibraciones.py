"""Tests de la API REST de calibración y validación rápida (spec 003, REST v1.2 y plan §3.2; T28).

Usan `with TestClient(app) as cliente:` y la fixture autouse de `conftest.py` (servicios en memoria:
`app.state.servicio` y `app.state.calibraciones` con `RepoCalibracionesMemoria`).

**SIMULADO:** los valores de sensibilidad y de pesas de estos tests son inventados para ejercitar la API.
No se simula ninguna captura completa aquí: eso lo cubren `test_servicio_calibracion.py` y el E2E (T32).
"""

import time
import uuid

import pytest
from falsos import ConexionFalsa, presentacion
from fastapi.testclient import TestClient

from app.main import app

SENS = {"C1": 21000, "C2": -19500, "C3": 22500, "C4": -20500}  # SIMULADO
PESAS = {"20lb": 9.072, "10lb": 4.536}
CUERPO_CALIBRACION = {"sensibilidad_aprox": SENS, "pesas": PESAS}
DESCONOCIDO = str(uuid.uuid4())


def _conectar(servicio, auto: str | None = "aceptado") -> ConexionFalsa:
    """Registra un dispositivo de prueba que contesta a los comandos según `auto`."""
    conexion = ConexionFalsa(auto=auto)
    conexion.servicio = servicio
    assert servicio.registrar_dispositivo(conexion, presentacion()) is None
    return conexion


def _crear_calibracion(cliente) -> dict:
    r = cliente.post("/calibraciones", json=CUERPO_CALIBRACION)
    assert r.status_code == 201
    return r.json()["procedimiento"]


# ----- Procedimiento y creación -----


def test_procedimiento_describe_los_pasos(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.get("/calibraciones/procedimiento")
    assert r.status_code == 200
    datos = r.json()
    assert datos["captura_s"] == 4.0
    assert len(datos["posiciones"]["ajuste"]) == 9
    assert len(datos["posiciones"]["validacion"]) == 5
    assert datos["posiciones"]["rapida"] == ["A5", "A3", "A7"]
    a1 = datos["posiciones"]["ajuste"][0]
    assert (a1["id"], a1["x_mm"], a1["y_mm"], a1["pesa"]) == ("A1", -200, 200, "20lb")
    assert datos["pesas"] == ["20lb", "10lb"]
    assert datos["modelo"] == "polinomio_posicion_v1"
    assert {"peso_pct", "cop_mm"} <= set(datos["umbrales"])
    assert "apoyos" in datos["coordenadas"]


def test_crear_calibracion_201_con_forma_del_procedimiento(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        r = cliente.post("/calibraciones", json=CUERPO_CALIBRACION)
    assert r.status_code == 201
    proc = r.json()["procedimiento"]
    uuid.UUID(proc["id"])
    assert proc["tipo"] == "calibracion"
    assert proc["estado"] == "en_curso"
    assert proc["completados"] == 0
    assert proc["total"] == 45
    siguiente = proc["siguiente_paso"]
    assert siguiente["id"] == "A1:vacio_ant"
    assert siguiente["tipo"] == "vacio_ant"
    assert siguiente["posicion"] == {"id": "A1", "x_mm": -200, "y_mm": 200}
    assert siguiente["pesa"] is None  # el vacío no lleva pesa
    assert isinstance(siguiente["indicacion"], str)


@pytest.mark.parametrize(
    "cuerpo",
    [
        {"sensibilidad_aprox": {**SENS, "C1": 0}, "pesas": PESAS},
        {"sensibilidad_aprox": SENS},
        {"sensibilidad_aprox": {**SENS, "C1": "21000"}, "pesas": PESAS},
        {"sensibilidad_aprox": SENS, "pesas": {"20lb": -9.0, "10lb": 4.536}},
        {"sensibilidad_aprox": SENS, "pesas": {"20lb": 9.072}},
    ],
)
def test_crear_calibracion_con_cuerpo_invalido_422(servicio_en_memoria, cuerpo):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        r = cliente.post("/calibraciones", json=cuerpo)
    assert r.status_code == 422


def test_crear_calibracion_sin_dispositivo_409(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post("/calibraciones", json=CUERPO_CALIBRACION)
    assert r.status_code == 409
    assert r.json()["error"]["codigo"] == "dispositivo_no_conectado"


def test_segunda_calibracion_409_procedimiento_en_curso(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        _crear_calibracion(cliente)
        r = cliente.post("/calibraciones", json=CUERPO_CALIBRACION)
    assert r.status_code == 409
    assert r.json()["error"]["codigo"] == "procedimiento_en_curso"


def test_crear_calibracion_con_postgres_caido_503(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    app.state.calibraciones._repo.falla = True
    with TestClient(app) as cliente:
        r = cliente.post("/calibraciones", json=CUERPO_CALIBRACION)
    assert r.status_code == 503
    assert r.json()["error"]["codigo"] == "postgres_no_disponible"


# ----- Capturas -----


def test_captura_con_paso_inesperado_409(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        proc = _crear_calibracion(cliente)
        r = cliente.post(
            f"/calibraciones/{proc['id']}/capturas", json={"paso": "A2:carga"}
        )
    assert r.status_code == 409
    error = r.json()["error"]
    assert error["codigo"] == "paso_inesperado"
    # El contrato pide `esperado`; hoy va dentro del mensaje (ver informe de T29)
    assert "A1:vacio_ant" in error["mensaje"]


def test_captura_con_id_desconocido_404(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post(
            f"/calibraciones/{DESCONOCIDO}/capturas", json={"paso": "A1:vacio_ant"}
        )
    assert r.status_code == 404
    assert r.json()["error"]["codigo"] == "procedimiento_no_encontrado"


def test_captura_con_id_no_uuid_422(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post("/calibraciones/no-es-uuid/capturas", json={"paso": "A1:vacio_ant"})
    assert r.status_code == 422


def test_captura_sin_paso_422(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post(f"/calibraciones/{DESCONOCIDO}/capturas", json={})
    assert r.status_code == 422


# ----- Abandono -----


def test_abandonar_deja_incompleta_y_no_se_reanuda(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        proc = _crear_calibracion(cliente)
        r = cliente.post(f"/calibraciones/{proc['id']}/abandonar", json={"motivo": "prueba"})
        assert r.status_code == 200
        assert r.json()["calibracion"]["estado"] == "incompleta"
        captura = cliente.post(
            f"/calibraciones/{proc['id']}/capturas", json={"paso": "A1:vacio_ant"}
        )
        otra_vez = cliente.post(f"/calibraciones/{proc['id']}/abandonar")
    assert captura.status_code == 409
    assert captura.json()["error"]["codigo"] == "procedimiento_no_activo"
    assert otra_vez.status_code == 409
    assert otra_vez.json()["error"]["codigo"] == "procedimiento_no_activo"


def test_abandonar_sin_cuerpo_tambien_vale(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        proc = _crear_calibracion(cliente)
        r = cliente.post(f"/calibraciones/{proc['id']}/abandonar")
    assert r.status_code == 200


def test_abandonar_id_desconocido_404_calibracion_no_encontrada(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post(f"/calibraciones/{DESCONOCIDO}/abandonar")
    assert r.status_code == 404
    assert r.json()["error"]["codigo"] == "calibracion_no_encontrada"


# ----- Consulta -----


def test_listar_calibraciones_vacio(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.get("/calibraciones")
    assert r.status_code == 200
    assert r.json() == {"calibraciones": []}


def test_listar_y_detallar_tras_abandonar(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        proc = _crear_calibracion(cliente)
        cliente.post(f"/calibraciones/{proc['id']}/abandonar")
        listado = cliente.get("/calibraciones").json()["calibraciones"]
        detalle = cliente.get(f"/calibraciones/{proc['id']}")
    assert [c["id"] for c in listado] == [proc["id"]]
    assert set(listado[0]) == {
        "id", "version", "creada_en", "origen", "estado", "vigente",
        "en_duda", "reemplazada", "metricas_resumen",
    }
    assert listado[0]["estado"] == "incompleta"
    assert detalle.status_code == 200
    assert detalle.json()["calibracion"]["estado"] == "incompleta"


def test_detalle_con_incluir_crudos(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        proc = _crear_calibracion(cliente)
        r = cliente.get(f"/calibraciones/{proc['id']}?incluir_crudos=true")
    assert r.status_code == 200
    assert "calibracion" in r.json()


def test_detalle_desconocido_404(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.get(f"/calibraciones/{DESCONOCIDO}")
    assert r.status_code == 404
    assert r.json()["error"]["codigo"] == "calibracion_no_encontrada"


def test_detalle_con_id_no_uuid_422(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.get("/calibraciones/no-es-uuid")
    assert r.status_code == 422


def test_listar_con_postgres_caido_503(servicio_en_memoria):
    app.state.calibraciones._repo.falla = True
    with TestClient(app) as cliente:
        r = cliente.get("/calibraciones")
    assert r.status_code == 503
    assert r.json()["error"]["codigo"] == "postgres_no_disponible"


# ----- Retirada -----


def test_retirar_con_motivo_vacio_422(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post(f"/calibraciones/{DESCONOCIDO}/retirar", json={"motivo": "   "})
    assert r.status_code == 422


def test_retirar_sin_motivo_422(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post(f"/calibraciones/{DESCONOCIDO}/retirar", json={})
    assert r.status_code == 422


def test_retirar_desconocida_404(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post(f"/calibraciones/{DESCONOCIDO}/retirar", json={"motivo": "error"})
    assert r.status_code == 404
    assert r.json()["error"]["codigo"] == "calibracion_no_encontrada"


def test_retirar_no_vigente_409(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        proc = _crear_calibracion(cliente)
        cliente.post(f"/calibraciones/{proc['id']}/abandonar")
        r = cliente.post(f"/calibraciones/{proc['id']}/retirar", json={"motivo": "error"})
    assert r.status_code == 409
    assert r.json()["error"]["codigo"] == "calibracion_no_vigente"


# ----- Validación rápida -----


def test_validacion_rapida_sin_dispositivo_409(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post("/validaciones-rapidas")
    assert r.status_code == 409
    assert r.json()["error"]["codigo"] == "dispositivo_no_conectado"


def test_validacion_rapida_sin_vigente_409(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        r = cliente.post("/validaciones-rapidas")
    assert r.status_code == 409
    assert r.json()["error"]["codigo"] == "sin_calibracion_vigente"


def test_listar_validaciones_vacio(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.get("/validaciones-rapidas")
    assert r.status_code == 200
    assert r.json() == {"validaciones": []}


def test_validacion_desconocida_404(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.get(f"/validaciones-rapidas/{DESCONOCIDO}")
    assert r.status_code == 404
    assert r.json()["error"]["codigo"] == "validacion_no_encontrada"


def test_abandonar_validacion_desconocida_404(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post(f"/validaciones-rapidas/{DESCONOCIDO}/abandonar")
    assert r.status_code == 404
    assert r.json()["error"]["codigo"] == "validacion_no_encontrada"


def test_capturar_validacion_desconocida_404(servicio_en_memoria):
    with TestClient(app) as cliente:
        r = cliente.post(
            f"/validaciones-rapidas/{DESCONOCIDO}/capturas", json={"paso": "A5:vacio_ant"}
        )
    assert r.status_code == 404
    assert r.json()["error"]["codigo"] == "procedimiento_no_encontrado"


# ----- GET /estado con calibración -----


def test_estado_con_calibracion_en_curso(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        proc = _crear_calibracion(cliente)
        datos = cliente.get("/estado").json()
    en_curso = datos["calibracion"]["en_curso"]
    assert en_curso == {"tipo": "calibracion", "id": proc["id"], "siguiente_paso": "A1:vacio_ant"}


def test_estado_degradado_si_postgres_no_responde(servicio_en_memoria):
    app.state.calibraciones._repo.falla = True
    with TestClient(app) as cliente:
        datos = cliente.get("/estado").json()
    assert datos["calibracion"] == {"disponible": False}
    assert datos["cero"] is None


def test_estado_responde_en_menos_de_un_segundo_con_postgres_lento(servicio_en_memoria, monkeypatch):
    """La consulta a PostgreSQL tiene un tope de 1 s en total (aunque sean dos orígenes)."""
    repo = app.state.calibraciones._repo

    def contexto_lento(origen):
        time.sleep(1.5)
        return {"vigente": None, "validacion": None, "cero": None}

    monkeypatch.setattr(repo, "contexto", contexto_lento)
    with TestClient(app) as cliente:
        inicio = time.monotonic()
        r = cliente.get("/estado")
        duracion = time.monotonic() - inicio
    assert r.status_code == 200
    assert r.json()["calibracion"] == {"disponible": False}
    assert duracion < 1.4



def test_ruta_de_validacion_no_actua_sobre_una_calibracion_en_curso(servicio_en_memoria):
    _conectar(servicio_en_memoria)
    with TestClient(app) as cliente:
        proc = _crear_calibracion(cliente)
        abandono = cliente.post(f"/validaciones-rapidas/{proc['id']}/abandonar")
        captura = cliente.post(
            f"/validaciones-rapidas/{proc['id']}/capturas", json={"paso": "A1:vacio_ant"}
        )
        sigue = cliente.post(f"/calibraciones/{proc['id']}/abandonar")
    assert abandono.status_code == 404
    assert abandono.json()["error"]["codigo"] == "validacion_no_encontrada"
    assert captura.status_code == 404
    assert captura.json()["error"]["codigo"] == "procedimiento_no_encontrado"
    assert sigue.status_code == 200
