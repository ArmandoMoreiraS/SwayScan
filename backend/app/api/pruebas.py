"""API REST de pruebas y del dispositivo (002 plan §3.2, tarea T16).

Cada endpoint delega en `ServicioPruebas` (instalado en `app.state.servicio` por el `lifespan`).
Los errores de dominio (`ErrorDominio`) los traduce el manejador de `app/main.py`.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.acquisition.servicio import ServicioPruebas
from app.api.calibraciones import Calibraciones

router = APIRouter()


class IniciarPrueba(BaseModel):
    """Cuerpo de `POST /pruebas`. Tipos estrictos: sin conversiones de texto ni de booleanos."""

    condicion: Annotated[int, Field(strict=True, ge=1, le=4)]
    duracion_s: Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]


def get_servicio(request: Request) -> ServicioPruebas:
    """Devuelve el servicio de pruebas de la aplicación."""
    return request.app.state.servicio


Servicio = Annotated[ServicioPruebas, Depends(get_servicio)]


@router.post("/pruebas", status_code=201)
async def iniciar_prueba(cuerpo: IniciarPrueba, servicio: Servicio) -> dict:
    return await servicio.iniciar(cuerpo.condicion, cuerpo.duracion_s)


@router.post("/pruebas/{prueba_id}/detener")
async def detener_prueba(prueba_id: UUID, servicio: Servicio) -> dict:
    return await servicio.detener(str(prueba_id))


@router.post("/pruebas/{prueba_id}/vacio")
async def vacio_posterior(prueba_id: UUID, servicio: Servicio) -> dict:
    return await servicio.vacio_posterior(str(prueba_id))


@router.post("/dispositivo/tarar")
async def tarar(servicio: Servicio) -> dict:
    return await servicio.tarar()


@router.get("/estado")
async def estado(servicio: Servicio, calibraciones: Calibraciones) -> dict:
    # Bloque de calibración y cero (REST v1.2): la consulta a PostgreSQL tiene tope de 1 s
    return {**servicio.estado(), **await calibraciones.estado()}
