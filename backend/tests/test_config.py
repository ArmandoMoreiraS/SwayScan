import pytest
from pydantic import ValidationError

from app.config import Settings


def test_falta_password_postgres(monkeypatch):
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)
    # Se nombra el campo, pero nunca aparece el valor de la contraseña de prueba
    assert "postgres_password" in str(exc.value)
    assert "m-test" not in str(exc.value)


def test_valores_por_defecto():
    s = Settings(_env_file=None)
    assert s.postgres_host == "localhost"
    assert s.mongo_port == 27017
