"""Comprobaciones síncronas de disponibilidad de las bases de datos.

Son funciones bloqueantes: el endpoint /health las ejecuta en un hilo con timeout.
No registran ni imprimen excepciones ni credenciales: cualquier fallo devuelve False.
"""

import psycopg
import pymongo

from app.config import Settings


def check_postgres(s: Settings) -> bool:
    """Devuelve True si PostgreSQL responde a SELECT 1."""
    try:
        with psycopg.connect(
            host=s.postgres_host,
            port=s.postgres_port,
            user=s.postgres_user,
            password=s.postgres_password,
            dbname=s.postgres_db,
            connect_timeout=2,
        ) as conexion, conexion.cursor() as cursor:
            cursor.execute("SELECT 1")
        return True
    except Exception:  # noqa: BLE001 - cualquier fallo significa "no disponible" (sin detalles)
        return False


def check_mongo(s: Settings) -> bool:
    """Devuelve True si MongoDB responde a ping en la base configurada."""
    cliente = None
    try:
        cliente = pymongo.MongoClient(
            host=s.mongo_host,
            port=s.mongo_port,
            username=s.mongo_user,
            password=s.mongo_password,
            authSource="admin",
            serverSelectionTimeoutMS=2000,
        )
        cliente[s.mongo_db].command("ping")
        return True
    except Exception:  # noqa: BLE001 - cualquier fallo significa "no disponible" (sin detalles)
        return False
    finally:
        if cliente is not None:
            cliente.close()
