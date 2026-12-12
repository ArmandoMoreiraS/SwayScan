"""WebSocket del dispositivo ESP32 `/ws/dispositivo` (002 plan §3.1, tarea T18).

El ESP32 es cliente de este canal: se presenta con una trama `presentacion`, después envía
muestras y recibe comandos (`iniciar`, `detener`, `tarar`). Todo el estado vive en
`ServicioPruebas` (`ws.app.state.servicio`). Este módulo solo adapta el WebSocket.
"""

import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.domain.mensajes_dispositivo import Presentacion, decodificar, parsear_presentacion

router = APIRouter()
logger = logging.getLogger(__name__)

# Tiempo máximo para recibir la presentación tras conectar (segundos)
TIMEOUT_PRESENTACION_S = 5.0


class ConexionWS:
    """Envuelve un `WebSocket` con la interfaz que espera `ServicioPruebas` (`ConexionDispositivo`)."""

    def __init__(self, ws: WebSocket):
        self._ws = ws

    async def enviar_json(self, msg: dict) -> None:
        await self._ws.send_json(msg)

    async def cerrar(self, codigo: int, motivo: str) -> None:
        try:
            await self._ws.close(code=codigo, reason=motivo)
        except Exception as error:  # noqa: BLE001 - la conexión puede estar ya rota
            logger.debug("No se pudo cerrar el WebSocket (%s)", type(error).__name__)


@router.websocket("/ws/dispositivo")
async def dispositivo(ws: WebSocket) -> None:
    await ws.accept()
    servicio = ws.app.state.servicio
    conexion = ConexionWS(ws)

    try:
        texto = await asyncio.wait_for(ws.receive_text(), TIMEOUT_PRESENTACION_S)
    except Exception:  # noqa: BLE001 - timeout o desconexión: la presentación no llegó
        await conexion.cerrar(4003, "presentacion_invalida")
        return

    msg = decodificar(texto)
    presentacion = None
    if msg is not None and msg["tipo"] == "presentacion":
        presentacion = parsear_presentacion(msg)
    if not isinstance(presentacion, Presentacion):
        await conexion.cerrar(4003, "presentacion_invalida")
        return

    motivo = servicio.registrar_dispositivo(conexion, presentacion)
    if motivo is not None:
        codigo = 4001 if motivo == "version_contrato_incompatible" else 4002
        await conexion.cerrar(codigo, motivo)
        return

    try:
        while True:
            servicio.procesar_mensaje(await ws.receive_text())
    except WebSocketDisconnect:
        pass
    except Exception as error:  # noqa: BLE001 - trama no textual o conexión rota
        logger.warning("Conexión del dispositivo interrumpida (%s)", type(error).__name__)
    finally:
        await servicio.dispositivo_desconectado(conexion)
