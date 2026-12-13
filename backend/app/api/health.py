import asyncio

from fastapi import APIRouter

from app.config import settings
from app.infra import db_checks

router = APIRouter()

# Tiempo máximo por comprobación de BD; el endpoint nunca espera más que esto.
# 2.5 s deja margen para que la respuesta completa llegue en ≤ 3 s (RNF-03 de la 001).
TIMEOUT_S: float = 2.5


async def _comprobar(fn, *args) -> bool:
    """Ejecuta una comprobación bloqueante en un hilo con timeout. Cualquier fallo es False."""
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn, *args), TIMEOUT_S)
    except Exception:  # noqa: BLE001 - incluye TimeoutError; el detalle no sale del servidor
        return False


@router.get("/health")
async def health() -> dict:
    postgres_ok, mongo_ok = await asyncio.gather(
        _comprobar(db_checks.check_postgres, settings),
        _comprobar(db_checks.check_mongo, settings),
    )
    return {
        "estado": "ok" if postgres_ok and mongo_ok else "degradado",
        "postgres": "disponible" if postgres_ok else "no_disponible",
        "mongo": "disponible" if mongo_ok else "no_disponible",
    }
