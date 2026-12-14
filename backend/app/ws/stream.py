"""Canal de salida `/ws/stream` hacia el frontend (spec 005, plan §3.2, contrato ws-stream v1).

Solo envía. Al conectar, el cliente recibe primero el `estado` (sin historial) y después los
mensajes del difusor. Cualquier trama que envíe el cliente se ignora (RF-15).
"""

import asyncio

from fastapi import APIRouter, WebSocket

router = APIRouter()


@router.websocket("/ws/stream")
async def stream(ws: WebSocket) -> None:
    await ws.accept()
    servicio = ws.app.state.servicio
    difusor = ws.app.state.difusor
    # Sin `await` entre construir el `estado` y registrar al cliente: no se pierde ningún mensaje
    cliente = difusor.registrar(servicio.mensaje_estado())

    async def enviar() -> None:
        """Envía a este cliente lo que le llega del difusor. Termina si la conexión falla."""
        while True:
            try:
                await ws.send_text(await cliente.siguiente())
            except Exception:  # noqa: BLE001 - conexión rota: el bucle termina y se quita el cliente
                return

    tarea_envio = asyncio.create_task(enviar())
    try:
        while True:
            mensaje = await ws.receive()
            if mensaje["type"] == "websocket.disconnect":
                break
            # Cualquier otra trama del cliente se ignora (RF-15)
    finally:
        tarea_envio.cancel()
        await asyncio.gather(tarea_envio, return_exceptions=True)
        difusor.quitar(cliente)
