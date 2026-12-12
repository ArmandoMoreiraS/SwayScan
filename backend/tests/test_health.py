import time

from fastapi.testclient import TestClient

from app.api import health
from app.infra import db_checks
from app.main import app

client = TestClient(app)


def test_ambas_disponibles(monkeypatch):
    monkeypatch.setattr(db_checks, "check_postgres", lambda s: True)
    monkeypatch.setattr(db_checks, "check_mongo", lambda s: True)
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"estado": "ok", "postgres": "disponible", "mongo": "disponible"}


def test_mongo_caida(monkeypatch):
    monkeypatch.setattr(db_checks, "check_postgres", lambda s: True)
    monkeypatch.setattr(db_checks, "check_mongo", lambda s: False)
    r = client.get("/health")
    assert r.status_code == 200
    datos = r.json()
    assert datos["estado"] == "degradado"
    assert datos["postgres"] == "disponible"
    assert datos["mongo"] == "no_disponible"


def test_postgres_caida(monkeypatch):
    monkeypatch.setattr(db_checks, "check_postgres", lambda s: False)
    monkeypatch.setattr(db_checks, "check_mongo", lambda s: True)
    r = client.get("/health")
    assert r.status_code == 200
    datos = r.json()
    assert datos["estado"] == "degradado"
    assert datos["postgres"] == "no_disponible"
    assert datos["mongo"] == "disponible"


def test_ambas_caidas(monkeypatch):
    monkeypatch.setattr(db_checks, "check_postgres", lambda s: False)
    monkeypatch.setattr(db_checks, "check_mongo", lambda s: False)
    r = client.get("/health")
    assert r.status_code == 200
    datos = r.json()
    assert datos["estado"] == "degradado"
    assert datos["postgres"] == "no_disponible"
    assert datos["mongo"] == "no_disponible"


def test_excepcion_en_check(monkeypatch):
    def check_con_error(s):
        raise RuntimeError("secreto-xyz")

    monkeypatch.setattr(db_checks, "check_postgres", check_con_error)
    monkeypatch.setattr(db_checks, "check_mongo", lambda s: True)
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["postgres"] == "no_disponible"
    # El detalle de la excepción no debe filtrarse en la respuesta
    assert "secreto-xyz" not in r.text


def test_check_colgado_responde_a_tiempo(monkeypatch):
    def check_lento(s):
        time.sleep(1)
        return True

    monkeypatch.setattr("app.api.health.TIMEOUT_S", 0.2)
    monkeypatch.setattr(db_checks, "check_postgres", lambda s: True)
    monkeypatch.setattr(db_checks, "check_mongo", check_lento)

    # Se usa TestClient como context manager: sin él, cada petición crea un portal y
    # su cierre espera al hilo que sigue durmiendo, lo que falsea la medición.
    with TestClient(app) as cliente_vivo:
        inicio = time.monotonic()
        r = cliente_vivo.get("/health")
        duracion = time.monotonic() - inicio

    assert duracion < 0.9
    datos = r.json()
    assert datos["mongo"] == "no_disponible"
    assert datos["postgres"] == "disponible"


def test_timeout_maximo_3s():
    assert health.TIMEOUT_S <= 3


def test_solo_tres_claves(monkeypatch):
    monkeypatch.setattr(db_checks, "check_postgres", lambda s: True)
    monkeypatch.setattr(db_checks, "check_mongo", lambda s: True)
    assert set(client.get("/health").json()) == {"estado", "postgres", "mongo"}
