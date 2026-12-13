"""API REST de calibración y validación rápida (spec 003, REST v1.2 y plan §3.2; tarea T29).

Cada endpoint delega en `ServicioCalibracion` (instalado en `app.state.calibraciones` por el `lifespan`).
Los errores de dominio (`ErrorDominio`) los traduce el manejador de `app/main.py`. Los ids de ruta son
UUID: un id mal formado da `422` y no llega a PostgreSQL.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.acquisition.calibracion import ServicioCalibracion
from app.domain.errores import ErrorDominio

router = APIRouter()

# Números estrictos: sin conversión desde texto (un `"21000"` da 422)
Numero = Annotated[float, Field(strict=True, allow_inf_nan=False)]


class IniciarCalibracion(BaseModel):
    """Cuerpo de `POST /calibraciones`. Las claves y los valores se validan en el servicio (422)."""

    sensibilidad_aprox: dict[str, Numero]
    pesas: dict[str, Numero]


class CapturaEntrada(BaseModel):
    """Cuerpo de `POST .../capturas`. `peso_referencia_kg` solo lo usa el paso `P:carga`."""

    paso: str
    peso_referencia_kg: Numero | None = None
    incertidumbre_kg: Numero = 0.1


class Abandono(BaseModel):
    """Cuerpo opcional de `POST .../abandonar`."""

    motivo: str | None = None


class Retiro(BaseModel):
    """Cuerpo de `POST /calibraciones/{id}/retirar`. El servicio rechaza el motivo vacío (422)."""

    motivo: str


def get_calibraciones(request: Request) -> ServicioCalibracion:
    """Devuelve el servicio de calibración de la aplicación."""
    return request.app.state.calibraciones


Calibraciones = Annotated[ServicioCalibracion, Depends(get_calibraciones)]


@contextmanager
def _no_encontrado_como(codigo: str, mensaje: str) -> Iterator[None]:
    """El servicio responde `procedimiento_no_encontrado` a un id desconocido. El contrato pide
    `calibracion_no_encontrada` o `validacion_no_encontrada` según el recurso de la ruta."""
    try:
        yield
    except ErrorDominio as error:
        if error.codigo == "procedimiento_no_encontrado":
            raise ErrorDominio(codigo, mensaje, 404) from None
        raise


# La ruta fija `/calibraciones/procedimiento` va antes que `/calibraciones/{id}`
@router.get("/calibraciones/procedimiento")
async def procedimiento(servicio: Calibraciones) -> dict:
    return servicio.procedimiento_descripcion()


@router.post("/calibraciones", status_code=201)
async def iniciar_calibracion(cuerpo: IniciarCalibracion, servicio: Calibraciones) -> dict:
    return await servicio.iniciar_calibracion(cuerpo.sensibilidad_aprox, cuerpo.pesas)


@router.post("/calibraciones/{id}/capturas")
async def capturar_calibracion(id: UUID, cuerpo: CapturaEntrada, servicio: Calibraciones) -> dict:
    return await servicio.capturar(
        str(id), cuerpo.paso, cuerpo.peso_referencia_kg, cuerpo.incertidumbre_kg, tipo="calibracion"
    )


@router.post("/calibraciones/{id}/abandonar")
async def abandonar_calibracion(
    id: UUID, servicio: Calibraciones, cuerpo: Abandono | None = None
) -> dict:
    with _no_encontrado_como("calibracion_no_encontrada", "No existe una calibración con ese id"):
        return await servicio.abandonar(str(id), cuerpo.motivo if cuerpo else None, tipo="calibracion")


@router.get("/calibraciones")
async def listar_calibraciones(servicio: Calibraciones) -> dict:
    return await servicio.listar()


@router.get("/calibraciones/{id}")
async def detalle_calibracion(
    id: UUID, servicio: Calibraciones, incluir_crudos: bool = False
) -> dict:
    return await servicio.detalle(str(id), incluir_crudos)


@router.post("/calibraciones/{id}/retirar")
async def retirar_calibracion(id: UUID, cuerpo: Retiro, servicio: Calibraciones) -> dict:
    return await servicio.retirar(str(id), cuerpo.motivo)


# ----- Validación rápida -----


@router.post("/validaciones-rapidas", status_code=201)
async def iniciar_validacion_rapida(servicio: Calibraciones) -> dict:
    return await servicio.iniciar_validacion_rapida()


@router.post("/validaciones-rapidas/{id}/capturas")
async def capturar_validacion(id: UUID, cuerpo: CapturaEntrada, servicio: Calibraciones) -> dict:
    return await servicio.capturar(
        str(id), cuerpo.paso, cuerpo.peso_referencia_kg, cuerpo.incertidumbre_kg, tipo="validacion_rapida"
    )


@router.post("/validaciones-rapidas/{id}/abandonar")
async def abandonar_validacion(
    id: UUID, servicio: Calibraciones, cuerpo: Abandono | None = None
) -> dict:
    with _no_encontrado_como("validacion_no_encontrada", "No existe una validación con ese id"):
        return await servicio.abandonar(str(id), cuerpo.motivo if cuerpo else None, tipo="validacion_rapida")


@router.get("/validaciones-rapidas")
async def listar_validaciones(servicio: Calibraciones) -> dict:
    return await servicio.listar_validaciones()


@router.get("/validaciones-rapidas/{id}")
async def detalle_validacion(id: UUID, servicio: Calibraciones) -> dict:
    return await servicio.detalle_validacion(str(id))
