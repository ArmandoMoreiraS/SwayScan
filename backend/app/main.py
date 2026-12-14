import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.acquisition.calibracion import ServicioCalibracion
from app.acquisition.servicio import ServicioPruebas
from app.api import calibraciones, health, pruebas
from app.config import settings
from app.domain.errores import ErrorDominio
from app.infra.calibraciones_repo import RepoCalibracionesPostgres
from app.infra.pruebas_repo import RepoPostgres
from app.ws import dispositivo, stream
from app.ws.difusor import Difusor

logger = logging.getLogger("swayscan")

# Cada cuánto se registra el aviso agregado de descartes sin prueba (segundos)
INTERVALO_DESCARTES_S = 10.0
# Cada cuánto se reintenta guardar las calibraciones que PostgreSQL no pudo guardar (segundos)
INTERVALO_REINTENTO_S = 10.0


async def _avisar_descartes(servicio: ServicioPruebas, difusor: Difusor) -> None:
    """Registra cada `INTERVALO_DESCARTES_S` los descartes y errores del stream (agregados)."""
    while True:
        await asyncio.sleep(INTERVALO_DESCARTES_S)
        avisos = (
            servicio.resumen_descartes(),
            servicio.resumen_publicacion(),
            difusor.resumen_descartes(),
        )
        for aviso in avisos:
            if aviso:
                logger.warning(aviso)


async def _reintentar_pendientes(calibraciones: ServicioCalibracion) -> None:
    """Reintenta cada `INTERVALO_REINTENTO_S` guardar las calibraciones pendientes (RF-15)."""
    while True:
        await asyncio.sleep(INTERVALO_REINTENTO_S)
        try:
            await calibraciones.reintentar_pendientes()
        except Exception:  # noqa: BLE001 - el bucle no debe morir; se reintenta en el siguiente ciclo
            logger.warning("Falló el reintento de calibraciones pendientes")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Los tests instalan sus propios servicios en memoria antes de arrancar la app
    if not hasattr(app.state, "servicio"):
        # El servicio de pruebas recibe siempre el contexto de calibración (cero y vigente)
        repo_calibracion = RepoCalibracionesPostgres(settings)
        app.state.difusor = Difusor()
        app.state.servicio = ServicioPruebas(
            RepoPostgres(settings), contexto=repo_calibracion, publicador=app.state.difusor
        )
        app.state.calibraciones = ServicioCalibracion(app.state.servicio, repo_calibracion)
    servicio = app.state.servicio
    calibraciones_servicio = app.state.calibraciones

    # "swayscan" (este módulo) y "app" (servicio, ws, infra: getLogger(__name__)) a INFO
    for registro in (logger, logging.getLogger("app")):
        if not registro.handlers:
            manejador = logging.StreamHandler()
            manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
            registro.addHandler(manejador)
            registro.setLevel(logging.INFO)

    # El arranque no espera a PostgreSQL: las pruebas huérfanas se cierran en segundo plano
    tareas = [
        asyncio.create_task(servicio.arrancar()),
        asyncio.create_task(_avisar_descartes(servicio, app.state.difusor)),
        asyncio.create_task(calibraciones_servicio.arrancar()),
        asyncio.create_task(_reintentar_pendientes(calibraciones_servicio)),
    ]
    try:
        yield
    finally:
        for tarea in tareas:
            tarea.cancel()
        await asyncio.gather(*tareas, return_exceptions=True)


app = FastAPI(title="SwayScan API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(stream.router)
app.include_router(pruebas.router)
app.include_router(calibraciones.router)
app.include_router(dispositivo.router)


@app.exception_handler(ErrorDominio)
async def manejar_error_dominio(request: Request, error_dominio: ErrorDominio) -> JSONResponse:
    """Traduce un error de dominio a `{"error": {"codigo", "mensaje", "prueba_id"?}}`."""
    error = {"codigo": error_dominio.codigo, "mensaje": error_dominio.mensaje}
    if error_dominio.prueba_id is not None:
        error["prueba_id"] = error_dominio.prueba_id
    return JSONResponse(status_code=error_dominio.status, content={"error": error})
