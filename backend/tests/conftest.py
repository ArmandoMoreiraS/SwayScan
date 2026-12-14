import os

# Valores de prueba (no son credenciales reales). Se definen antes de importar `app`
# para que `Settings()` no falle al cargarse; si ya existen en el entorno, se respetan.
os.environ.setdefault("POSTGRES_USER", "u")
os.environ.setdefault("POSTGRES_PASSWORD", "p-test")
os.environ.setdefault("POSTGRES_DB", "d")
os.environ.setdefault("MONGO_USER", "u")
os.environ.setdefault("MONGO_PASSWORD", "m-test")
os.environ.setdefault("MONGO_DB", "d")


# Fixture autouse (002 T15): instala un `ServicioPruebas` en memoria en la app. Así el `lifespan`
# no crea `RepoPostgres` y ningún test de API/WS toca PostgreSQL real.
import pytest


@pytest.fixture(autouse=True)
def servicio_en_memoria():
    from falsos import RepoCalibracionesMemoria, RepoMemoria

    from app.acquisition.calibracion import ServicioCalibracion
    from app.acquisition.servicio import ServicioPruebas
    from app.main import app
    from app.ws.difusor import Difusor

    # Difusor del stream (spec 005 T10): el servicio publica en él, como en producción
    difusor = Difusor()
    servicio = ServicioPruebas(RepoMemoria(), publicador=difusor)
    app.state.servicio = servicio
    app.state.difusor = difusor
    # Servicio de calibración en memoria (plan 003 T17)
    app.state.calibraciones = ServicioCalibracion(servicio, RepoCalibracionesMemoria())
    return servicio
