import os

# Valores de prueba (no son credenciales reales). Se definen antes de importar `app`
# para que `Settings()` no falle al cargarse; si ya existen en el entorno, se respetan.
os.environ.setdefault("POSTGRES_USER", "u")
os.environ.setdefault("POSTGRES_PASSWORD", "p-test")
os.environ.setdefault("POSTGRES_DB", "d")
os.environ.setdefault("MONGO_USER", "u")
os.environ.setdefault("MONGO_PASSWORD", "m-test")
os.environ.setdefault("MONGO_DB", "d")
