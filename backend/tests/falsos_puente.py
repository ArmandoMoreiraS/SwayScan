"""Falsos y utilidades de prueba del puente USB (spec 004, plan §3.5, tarea T03).

Todo lo que emiten estos dobles es **SIMULADO**: no hay puerto serie, ESP32 ni backend reales.

- `SerieFalso` cumple el protocolo `Serie` de `scripts/puente_usb.py`: el "ESP32" son las líneas que se
  encolan con `meter` y lo que el puente escribe queda en `escrito`.
- `WsFalso` cumple el protocolo `Ws`: los comandos del "backend" se meten con `meter_comando` y lo que el
  puente envía queda en `enviados`.
- `ConectorWsFalso` cumple `ConectarWs`: sigue un guion de intentos (abrir o fallar).
- `esperar` sondea una condición hasta que se cumple o vence el tiempo.

Este módulo inserta `scripts/` en `sys.path` para que los tests puedan hacer `import puente_usb`.
"""

import asyncio
import queue
import sys
import threading
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path

from websockets.exceptions import ConnectionClosed
from websockets.frames import Close

RAIZ = Path(__file__).resolve().parents[2]
if str(RAIZ / "scripts") not in sys.path:
    sys.path.insert(0, str(RAIZ / "scripts"))

# Marcadores que el iterador del WS interpreta al cerrarse (cierre remoto o local).
_FIN_REMOTO = object()
_FIN_LOCAL = object()


def _a_bytes(linea: bytes | str) -> bytes:
    """Convierte una línea SIMULADA a bytes (las cadenas se codifican en UTF-8)."""
    return linea.encode("utf-8") if isinstance(linea, str) else linea


class SerieFalso:
    """Serie SIMULADA. Cumple `Serie`: `readline`, `write` y `close`."""

    def __init__(self, timeout_s: float = 0.01):
        self.timeout_s = timeout_s
        self._cola: queue.Queue[bytes] = queue.Queue()
        self._falla = False
        self.escrito: list[bytes] = []
        self.instantes_escritura: list[float] = []
        self.cerrado = False

    def meter(self, *lineas: bytes | str) -> None:
        """Encola líneas que "emite el ESP32" (se añade `\\n` a cada una)."""
        for linea in lineas:
            self._cola.put(_a_bytes(linea) + b"\n")

    def meter_en(self, retardo_s: float, linea: bytes | str) -> None:
        """Encola una línea tras `retardo_s` segundos (desde un hilo temporizador)."""
        temporizador = threading.Timer(retardo_s, self.meter, args=(linea,))
        temporizador.daemon = True
        temporizador.start()

    def fallar(self) -> None:
        """A partir de ahora `readline` y `write` lanzan `OSError` (cable desenchufado simulado)."""
        self._falla = True

    def readline(self) -> bytes:
        if self._falla:
            raise OSError("simulado")
        try:
            return self._cola.get(timeout=self.timeout_s)
        except queue.Empty:
            return b""

    def write(self, datos: bytes) -> int:
        if self._falla:
            raise OSError("simulado")
        self.escrito.append(datos)
        self.instantes_escritura.append(time.monotonic())
        return len(datos)

    def close(self) -> None:
        self.cerrado = True


class WsFalso:
    """WebSocket SIMULADO. Cumple `Ws`: `send`, `close` y `async for`."""

    def __init__(self):
        self._entrantes: asyncio.Queue | None = None
        try:
            self._bucle = asyncio.get_running_loop()
            self._entrantes = asyncio.Queue()
        except RuntimeError:
            # Creado fuera de un bucle: la cola se crea en el primer uso desde el bucle.
            self._bucle = None
        self.enviados: list[str] = []
        self.instantes_envio: list[float] = []
        self.cerrado_con: tuple[int, str] | None = None
        self.close_code: int | None = None
        self.close_reason: str | None = None
        self._cerrado = False

    def _cola_entrante(self) -> asyncio.Queue:
        if self._entrantes is None:
            self._entrantes = asyncio.Queue()
        return self._entrantes

    def _encolar(self, valor: object) -> None:
        """Encola desde cualquier hilo: si no estamos en el bucle del WS, se delega a él."""
        cola = self._cola_entrante()
        if self._bucle is None:
            cola.put_nowait(valor)
            return
        try:
            asyncio.get_running_loop()
            cola.put_nowait(valor)
        except RuntimeError:
            self._bucle.call_soon_threadsafe(cola.put_nowait, valor)

    def meter_comando(self, trama: str | bytes) -> None:
        """Encola un comando SIMULADO del backend hacia el puente."""
        self._encolar(trama)

    def cerrar_desde_backend(self, codigo: int, motivo: str = "") -> None:
        """Simula que el backend cierra el WS: el iterador lanza `ConnectionClosed`."""
        self._cerrado = True
        self.close_code = codigo
        self.close_reason = motivo
        self._encolar((_FIN_REMOTO, codigo, motivo))

    async def send(self, mensaje: str) -> None:
        if self._cerrado:
            raise ConnectionClosed(Close(self.close_code or 1000, self.close_reason or ""), None)
        self.enviados.append(mensaje)
        self.instantes_envio.append(time.monotonic())

    async def close(self, code: int = 1000, reason: str = "") -> None:
        """Cierre iniciado por el puente. Idempotente; despierta al iterador sin error."""
        if self._cerrado:
            return
        self._cerrado = True
        self.cerrado_con = (code, reason)
        self.close_code = code
        self.close_reason = reason
        self._encolar(_FIN_LOCAL)

    def __aiter__(self) -> AsyncIterator[str | bytes]:
        return self._iterar()

    async def _iterar(self) -> AsyncIterator[str | bytes]:
        while True:
            valor = await self._cola_entrante().get()
            if valor is _FIN_LOCAL:
                return
            if isinstance(valor, tuple) and valor and valor[0] is _FIN_REMOTO:
                _, codigo, motivo = valor
                raise ConnectionClosed(Close(codigo, motivo), None)
            yield valor


class ConectorWsFalso:
    """Conector SIMULADO. Cumple `ConectarWs`: cada llamada consume un paso del guion.

    El guion admite `"ok"` (abre un `WsFalso` nuevo) o una excepción (se lanza). Al agotarse, abre.
    """

    def __init__(self, guion: list[str | BaseException] | tuple = ()):
        for paso in guion:
            if not (paso == "ok" or isinstance(paso, BaseException)):
                raise TypeError(f"paso de guion no válido: {paso!r}")
        self.guion: list[str | BaseException] = list(guion)
        self.conexiones: list[WsFalso] = []
        self.intentos = 0
        self.instantes: list[float] = []

    async def __call__(self, url: str) -> WsFalso:
        self.intentos += 1
        self.instantes.append(time.monotonic())
        paso = self.guion.pop(0) if self.guion else "ok"
        if isinstance(paso, BaseException):
            raise paso
        ws = WsFalso()
        self.conexiones.append(ws)
        return ws


async def esperar(cond: Callable[[], bool], timeout_s: float = 2.0) -> bool:
    """Sondea `cond` cada 5 ms hasta que se cumpla o venza `timeout_s`. Devuelve si se cumplió."""
    limite = time.monotonic() + timeout_s
    while time.monotonic() < limite:
        if cond():
            return True
        await asyncio.sleep(0.005)
    return cond()
