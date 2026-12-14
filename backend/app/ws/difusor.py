"""Difusor del stream `/ws/stream` y cola por cliente (spec 005, plan §3.2, RF-13, RF-14, RNF-03).

Cada cliente tiene su cola. Si un cliente no consume, solo se descartan sus `muestra` más antiguas
(con `MAX_MUESTRAS_PENDIENTES` pendientes); los mensajes de control nunca se descartan. `publicar`
es síncrono: nunca espera a un cliente lento ni lanza por un cliente roto. Sin importar FastAPI.
"""

import asyncio
import collections
import json
import logging

logger = logging.getLogger(__name__)

# Muestras pendientes por cliente antes de descartar las más antiguas (contrato ws-stream, sección 6).
MAX_MUESTRAS_PENDIENTES = 50


class ClienteStream:
    """Cola de mensajes de un cliente del stream. `descartadas` es el total acumulado."""

    def __init__(self, max_muestras: int = MAX_MUESTRAS_PENDIENTES):
        self._max_muestras = max_muestras
        self._cola: collections.deque[tuple[str, str]] = collections.deque()
        self._evento = asyncio.Event()
        self._muestras = 0
        self.descartadas = 0
        # Descartes ya incluidos en un `resumen_descartes` anterior (lo lleva el `Difusor`).
        self._descartadas_reportadas = 0

    @property
    def muestras_pendientes(self) -> int:
        """Número de `muestra` pendientes de consumir por este cliente."""
        return self._muestras

    def encolar(self, tipo: str, texto: str) -> None:
        """Añade un mensaje a la cola. Si es `muestra` y la cola de muestras está llena, descarta la más antigua."""
        if tipo == "muestra" and self._muestras >= self._max_muestras:
            for indice, (tipo_pendiente, _) in enumerate(self._cola):
                if tipo_pendiente == "muestra":
                    del self._cola[indice]
                    break
            self._muestras -= 1
            self.descartadas += 1
        self._cola.append((tipo, texto))
        if tipo == "muestra":
            self._muestras += 1
        self._evento.set()

    async def siguiente(self) -> str:
        """Espera y devuelve el texto JSON del siguiente mensaje de la cola."""
        while not self._cola:
            self._evento.clear()
            await self._evento.wait()
        tipo, texto = self._cola.popleft()
        if tipo == "muestra":
            self._muestras -= 1
        return texto


class Difusor:
    """Reparte cada mensaje a todos los clientes registrados, cada uno con su cola."""

    def __init__(self, max_muestras: int = MAX_MUESTRAS_PENDIENTES):
        self._max_muestras = max_muestras
        self._clientes: set[ClienteStream] = set()
        # Descartes de clientes ya quitados que aún no se han informado.
        self._descartes_quitados = 0

    def registrar(self, inicial: dict) -> ClienteStream:
        """Crea un cliente. `inicial` (el `estado`) queda como primer mensaje de su cola."""
        cliente = ClienteStream(self._max_muestras)
        cliente.encolar(inicial["tipo"], json.dumps(inicial, ensure_ascii=False))
        self._clientes.add(cliente)
        return cliente

    def quitar(self, cliente: ClienteStream) -> None:
        """Quita un cliente. Es idempotente: quitar dos veces no cuenta los descartes dos veces."""
        if cliente not in self._clientes:
            return
        self._clientes.discard(cliente)
        self._descartes_quitados += cliente.descartadas - cliente._descartadas_reportadas
        cliente._descartadas_reportadas = cliente.descartadas

    def publicar(self, mensaje: dict) -> None:
        """Envía el mensaje a todos los clientes. El JSON se genera una sola vez. Nunca espera ni lanza."""
        try:
            texto = json.dumps(mensaje, ensure_ascii=False)
            tipo = mensaje["tipo"]
        except Exception as error:  # noqa: BLE001 - un mensaje no serializable no tumba el stream
            logger.warning("Mensaje del stream no publicado (%s)", type(error).__name__)
            return
        for cliente in list(self._clientes):
            try:
                cliente.encolar(tipo, texto)
            except Exception as error:  # noqa: BLE001 - un cliente roto se quita sin afectar a los demás
                logger.warning("Cliente del stream retirado por error (%s)", type(error).__name__)
                self.quitar(cliente)

    def resumen_descartes(self) -> str | None:
        """Texto con los descartes desde la última llamada, o `None` si no hubo. No incluye contenido."""
        total = self._descartes_quitados
        self._descartes_quitados = 0
        for cliente in self._clientes:
            total += cliente.descartadas - cliente._descartadas_reportadas
            cliente._descartadas_reportadas = cliente.descartadas
        if total == 0:
            return None
        return f"Muestras descartadas a clientes lentos del stream: {total} en el último intervalo"
