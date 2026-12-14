"""Puente USB entre el ESP32 (Serial) y el backend (WebSocket) — spec 004.

Lee las líneas JSON que el ESP32 envía por USB y las reenvía, tal cual, al WebSocket
`ws://<backend>/ws/dispositivo`; y escribe en el Serial los comandos del backend. Las líneas que empiezan
por `#` son depuración: se muestran en consola y no se reenvían. Al abrir el WebSocket envía
`{"tipo":"presentar"}` por Serial y descarta lo que llegue hasta la `presentacion` del ESP32.

Uso: `python scripts/puente_usb.py [--puerto COM3] [--baudios 115200] [--url ws://localhost:8000/ws/dispositivo]`

No lee variables de entorno ni `.env`: los valores vienen solo de la línea de comandos y de las constantes de este módulo.
Contrato: [transporte-usb-v1.md](../docs/contratos/transporte-usb-v1.md).
"""

import argparse
import asyncio
import contextlib
import json
import signal
import sys
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from urllib.parse import urlsplit, urlunsplit

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, WebSocketException

# --- Constantes (plan §3.2) -----------------------------------------------------------------

PUERTO_DEFECTO = "COM3"
BAUDIOS_DEFECTO = 115200
URL_DEFECTO = "ws://localhost:8000/ws/dispositivo"
ESPERA_REINICIO_S = 3.0
REINTENTO_S = 2.0
RESUMEN_S = 10.0
LECTURA_TIMEOUT_S = 0.1
PRESENTAR = '{"tipo":"presentar"}'
MARCA_ARRANQUE = "# SwayScan"


# --- Configuración y protocolos (plan §3.3) -------------------------------------------------


@dataclass(frozen=True)
class Config:
    """Parámetros efectivos del puente."""

    puerto: str = PUERTO_DEFECTO
    baudios: int = BAUDIOS_DEFECTO
    url: str = URL_DEFECTO
    espera_reinicio_s: float = ESPERA_REINICIO_S
    reintento_s: float = REINTENTO_S
    resumen_s: float = RESUMEN_S


class Serie(Protocol):
    """Lo que el puente necesita de un puerto serie (pyserial lo cumple)."""

    def readline(self) -> bytes:
        """`b""` si vence el timeout sin datos; `OSError` si el puerto falla."""

    def write(self, datos: bytes) -> object:
        """`OSError` si la escritura falla."""

    def close(self) -> None: ...


class Ws(Protocol):
    """Lo que el puente necesita de un WebSocket (`websockets` lo cumple)."""

    close_code: int | None
    close_reason: str | None

    async def send(self, mensaje: str) -> None: ...

    async def close(self, code: int = 1000, reason: str = "") -> None: ...

    def __aiter__(self) -> AsyncIterator[str | bytes]:
        """Lanza `websockets.exceptions.ConnectionClosed` al caer la conexión."""
        ...


AbrirSerie = Callable[[Config], Serie]  # lanza OSError si el puerto no está disponible
ConectarWs = Callable[[str], Awaitable[Ws]]  # lanza OSError / WebSocketException si no conecta


@dataclass
class Contadores:
    """Contadores de tráfico y descartes (los muestra el resumen periódico)."""

    serie_a_ws: int = 0
    ws_a_serie: int = 0
    muestras: int = 0
    desc_sin_backend: int = 0
    desc_antes_presentacion: int = 0
    desc_no_utf8: int = 0
    desc_backend: int = 0

    def a_dict(self) -> dict[str, int]:
        return {
            "serie_a_ws": self.serie_a_ws,
            "ws_a_serie": self.ws_a_serie,
            "muestras": self.muestras,
            "desc_sin_backend": self.desc_sin_backend,
            "desc_antes_presentacion": self.desc_antes_presentacion,
            "desc_no_utf8": self.desc_no_utf8,
            "desc_backend": self.desc_backend,
        }


# --- Funciones puras ------------------------------------------------------------------------


def limpiar_url(url: str) -> str:
    """Quita `usuario:clave@` del `netloc` para mostrar la URL en consola. Host, puerto y ruta no cambian."""
    partes = urlsplit(url)
    if "@" not in partes.netloc:
        return url
    host = partes.netloc.rsplit("@", 1)[1]
    return urlunsplit((partes.scheme, host, partes.path, partes.query, partes.fragment))


def clasificar_linea(datos: bytes) -> tuple[str, str]:
    """Clasifica una línea leída del Serial.

    Devuelve `(categoria, texto)`: categoría `"vacia"`, `"no_utf8"`, `"depuracion"` (empieza por `#`)
    o `"mensaje"`. El texto no incluye `\\r\\n` final.
    """
    sin_fin = datos.rstrip(b"\r\n")
    try:
        texto = sin_fin.decode("utf-8")
    except UnicodeDecodeError:
        return ("no_utf8", sin_fin.decode("utf-8", errors="replace"))
    if not texto:
        return ("vacia", "")
    if texto.startswith("#"):
        return ("depuracion", texto)
    return ("mensaje", texto)


def tipo_de(texto: str) -> str | None:
    """Devuelve el campo `tipo` de un mensaje JSON, o `None` si no es un objeto JSON con `tipo` string."""
    try:
        objeto = json.loads(texto)
    except ValueError:
        return None
    if not isinstance(objeto, dict):
        return None
    tipo = objeto.get("tipo")
    return tipo if isinstance(tipo, str) else None


def formato_resumen(c: Contadores, hora: str) -> str:
    """Línea de resumen periódico: una sola línea, sin contenido de mensajes."""
    return (
        f"[{hora}] resumen: serie->ws={c.serie_a_ws} (muestras={c.muestras}) "
        f"ws->serie={c.ws_a_serie} descartes: sin_backend={c.desc_sin_backend} "
        f"antes_presentacion={c.desc_antes_presentacion} no_utf8={c.desc_no_utf8} "
        f"backend={c.desc_backend}"
    )


def construir_parser() -> argparse.ArgumentParser:
    """Parser de la línea de comandos (RF-01)."""
    parser = argparse.ArgumentParser(
        description="Puente USB entre el ESP32 (Serial) y el backend (WebSocket) de SwayScan."
    )
    parser.add_argument("--puerto", default=PUERTO_DEFECTO, help="puerto serie (p. ej. COM3)")
    parser.add_argument("--baudios", type=int, default=BAUDIOS_DEFECTO, help="baudios del Serial")
    parser.add_argument("--url", default=URL_DEFECTO, help="URL del WebSocket del backend")
    return parser


# --- Adaptadores reales (T13) ---------------------------------------------------------------

# Avisos que se añaden a la línea de cierre del WebSocket (plan §3.3).
AVISOS_CIERRE = {
    4002: " (hay otro dispositivo conectado, p. ej. el simulador)",
    4003: " (no llegó una presentación válida; ¿el firmware es la variante usb?)",
}


def abrir_serie_real(config: Config) -> Serie:
    """Abre el puerto serie real con pyserial. El import es perezoso: los tests no lo necesitan."""
    try:
        import serial
    except ImportError as error:
        raise OSError("falta pyserial: pip install -r scripts/requirements.txt") from error
    return serial.Serial(config.puerto, config.baudios, timeout=LECTURA_TIMEOUT_S)


async def conectar_ws_real(url: str) -> Ws:
    """Abre el WebSocket real del backend. Sin ping propio: el backend y el puente son locales."""
    return await connect(url, open_timeout=3, ping_interval=None)


def puertos_disponibles() -> list[str]:
    """Nombres de los puertos serie del sistema (solo nombres); `[]` si no se pueden listar."""
    try:
        from serial.tools import list_ports

        return [puerto.device for puerto in list_ports.comports()]
    except Exception:  # noqa: BLE001 - listar puertos solo informa; cualquier fallo da []
        return []


async def _dormir(parar: asyncio.Event, segundos: float) -> None:
    """Espera `segundos`, o hasta que se pida parar si eso ocurre antes."""
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(parar.wait(), timeout=segundos)


class Puente:
    """Ciclo de vida del puente: serie, WebSocket, reenvío y consola (plan §1, T10 a T12)."""

    contadores: Contadores

    def __init__(
        self,
        config: Config,
        abrir_serie: AbrirSerie,
        conectar_ws: ConectarWs,
        salida: Callable[[str], None] = print,
        reloj: Callable[[], float] = time.monotonic,
        ahora: Callable[[], datetime] = datetime.now,
    ):
        self.config = config
        self.contadores = Contadores()
        self._fabrica_serie = abrir_serie
        self._fabrica_ws = conectar_ws
        self._salida = salida
        self._reloj = reloj
        self._ahora = ahora
        self._ws: Ws | None = None
        self._presentado = False
        self._reiniciar = asyncio.Event()  # el ESP32 se ha reiniciado con el WS abierto (RF-13)
        self._ultima_causa: str | None = None

    async def ejecutar(self, parar: asyncio.Event) -> int:
        """Bucle principal. Devuelve 0 al terminar (Ctrl+C o `parar`)."""
        cfg = self.config
        self._mostrar(f"puerto={cfg.puerto} baudios={cfg.baudios} url={limpiar_url(cfg.url)}")
        resumen = asyncio.create_task(self._resumen_periodico())
        try:
            while not parar.is_set():
                serie = await self._abrir_serie(parar)
                if serie is None:
                    break
                try:
                    await self._sesion(serie, parar)
                except OSError as error:
                    # Caída del serie (RF-12): el WS ya se ha cerrado con 1001; se reabre el serie.
                    self._mostrar(f"serie caído: {self._describir(error)}")
                    await _dormir(parar, cfg.reintento_s)
                finally:
                    with contextlib.suppress(OSError):
                        serie.close()
        finally:
            resumen.cancel()
            await asyncio.gather(resumen, return_exceptions=True)
            self._salida(formato_resumen(self.contadores, self._hora()))
        return 0

    # --- consola --------------------------------------------------------------------------

    def _hora(self) -> str:
        return self._ahora().strftime("%H:%M:%S")

    def _mostrar(self, texto: str) -> None:
        self._salida(f"[{self._hora()}] {texto}")

    def _avisar_causa(self, causa: str, texto: str) -> None:
        """Muestra `texto` solo si la causa cambió desde el último aviso (RF-14)."""
        if causa == self._ultima_causa:
            return
        self._ultima_causa = causa
        self._mostrar(texto)

    def _describir(self, error: BaseException) -> str:
        """Nombre y texto del error, sin credenciales de la URL (RF-15)."""
        detalle = str(error)
        partes = urlsplit(self.config.url)
        if "@" in partes.netloc:
            userinfo = partes.netloc.rsplit("@", 1)[0]
            detalle = detalle.replace(self.config.url, limpiar_url(self.config.url))
            detalle = detalle.replace(userinfo, "***")
        nombre = type(error).__name__
        return f"{nombre}: {detalle}" if detalle else nombre

    def _registrar_cierre(self, ws: Ws) -> None:
        aviso = AVISOS_CIERRE.get(ws.close_code, "")
        self._mostrar(f"websocket cerrado codigo={ws.close_code} motivo={ws.close_reason or ''}{aviso}")

    async def _resumen_periodico(self) -> None:
        while True:
            await asyncio.sleep(self.config.resumen_s)
            self._salida(formato_resumen(self.contadores, self._hora()))

    # --- serie ----------------------------------------------------------------------------

    async def _abrir_serie(self, parar: asyncio.Event) -> Serie | None:
        """Abre el serie; si falla, avisa y reintenta cada `reintento_s` (RF-12)."""
        cfg = self.config
        while not parar.is_set():
            try:
                serie = await asyncio.to_thread(self._fabrica_serie, cfg)
            except OSError as error:
                descripcion = self._describir(error)
                texto = f"serie no disponible en {cfg.puerto}: {descripcion}"
                puertos = puertos_disponibles()
                if puertos and cfg.puerto not in puertos:
                    texto += f" (puertos: {', '.join(puertos)})"
                self._avisar_causa(f"serie:{descripcion}", texto)
                await _dormir(parar, cfg.reintento_s)
                continue
            self._ultima_causa = None
            self._mostrar(f"serie abierto {cfg.puerto}")
            return serie
        return None

    async def _sesion(self, serie: Serie, parar: asyncio.Event) -> None:
        """Una sesión de serie: espera el arranque, luego lee el serie y gestiona el WS en paralelo."""
        await self._esperar_reinicio(serie, parar)
        if parar.is_set():
            return
        lector = asyncio.create_task(self._leer_serie(serie))
        gestor = asyncio.create_task(self._gestionar_ws(serie, parar))
        parada = asyncio.create_task(parar.wait())
        try:
            await asyncio.wait({lector, gestor, parada}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            parada.cancel()
            if parar.is_set():
                await self._cerrar_ws(1000, "parada del puente")
            else:
                await self._cerrar_ws(1001, "serie caído")
            lector.cancel()
            gestor.cancel()
            resultados = await asyncio.gather(lector, gestor, parada, return_exceptions=True)
        for resultado in resultados:
            # Un OSError (serie caído) se re-lanza para que `ejecutar` reabra el serie.
            if isinstance(resultado, BaseException) and not isinstance(
                resultado, asyncio.CancelledError
            ):
                raise resultado

    async def _esperar_reinicio(self, serie: Serie, parar: asyncio.Event) -> None:
        """Lee hasta la línea `# SwayScan` o hasta `espera_reinicio_s`; lo leído no se reenvía (RF-03)."""
        limite = self._reloj() + self.config.espera_reinicio_s
        while not parar.is_set() and self._reloj() < limite:
            datos = await asyncio.to_thread(serie.readline)
            categoria, texto = clasificar_linea(datos)
            if categoria == "depuracion":
                self._mostrar(texto)
                if texto.startswith(MARCA_ARRANQUE):
                    return

    async def _leer_serie(self, serie: Serie) -> None:
        """Lee el serie mientras esté abierto: depuración a consola, mensajes al WS (RF-08 a RF-10)."""
        while True:
            datos = await asyncio.to_thread(serie.readline)
            categoria, texto = clasificar_linea(datos)
            if categoria == "vacia":
                continue
            if categoria == "no_utf8":
                self.contadores.desc_no_utf8 += 1
                continue
            if categoria == "depuracion":
                self._mostrar(texto)
                if texto.startswith(MARCA_ARRANQUE) and self._ws is not None:
                    self._reiniciar.set()  # RF-13
                continue
            await self._reenviar_a_ws(texto)

    async def _reenviar_a_ws(self, texto: str) -> None:
        """Reenvía una línea del ESP32 al WS, con los descartes de RF-05 y RF-09."""
        ws = self._ws
        contadores = self.contadores
        if ws is None:
            contadores.desc_sin_backend += 1
            return
        tipo = tipo_de(texto)
        presentacion_inicial = False
        if not self._presentado:
            if tipo != "presentacion":
                contadores.desc_antes_presentacion += 1
                return
            self._presentado = True
            presentacion_inicial = True
        try:
            await ws.send(texto)
        except (ConnectionClosed, OSError):
            contadores.desc_sin_backend += 1
            return
        if presentacion_inicial:
            return  # la presentación no cuenta como tráfico de la serie
        contadores.serie_a_ws += 1
        if tipo == "muestra":
            contadores.muestras += 1
        elif tipo == "respuesta":
            self._mostrar(f"<- ESP32: {texto}")

    # --- WebSocket ------------------------------------------------------------------------

    async def _gestionar_ws(self, serie: Serie, parar: asyncio.Event) -> None:
        """Conecta el WS, envía `presentar` por serie y recibe comandos; repite al caer (RF-02, RF-04, RF-11)."""
        cfg = self.config
        while not parar.is_set():
            try:
                ws = await self._fabrica_ws(cfg.url)
            except (OSError, WebSocketException, TimeoutError) as error:
                descripcion = self._describir(error)
                self._avisar_causa(
                    f"ws:{descripcion}", f"websocket no conecta: {descripcion}; reintentando"
                )
                await _dormir(parar, cfg.reintento_s)
                continue
            self._ws = ws
            self._presentado = False
            self._reiniciar.clear()
            self._ultima_causa = None
            self._mostrar(f"websocket abierto {limpiar_url(cfg.url)}")
            try:
                await asyncio.to_thread(serie.write, PRESENTAR.encode("utf-8") + b"\n")
                await self._recibir(ws, serie)
            finally:
                if self._ws is ws:  # cierre remoto: el puente no lo ha cerrado aún
                    self._ws = None
                    self._registrar_cierre(ws)
            await _dormir(parar, cfg.reintento_s)

    async def _recibir(self, ws: Ws, serie: Serie) -> None:
        """Reenvía al serie los comandos del backend hasta que el WS se cierre (RF-07)."""
        vigilante = asyncio.create_task(self._cerrar_al_reiniciar(ws))
        try:
            async for trama in ws:
                if isinstance(trama, str) and "\n" not in trama and "\r" not in trama:
                    await asyncio.to_thread(serie.write, trama.encode("utf-8") + b"\n")
                    self.contadores.ws_a_serie += 1
                    self._mostrar(f"-> ESP32: {trama}")
                else:
                    self.contadores.desc_backend += 1
        except ConnectionClosed:
            pass
        finally:
            vigilante.cancel()

    async def _cerrar_al_reiniciar(self, ws: Ws) -> None:
        """Cierra el WS si el ESP32 se reinicia mientras está abierto (RF-13)."""
        await self._reiniciar.wait()
        await ws.close(1000, "reinicio del ESP32")

    async def _cerrar_ws(self, codigo: int, motivo: str) -> None:
        ws = self._ws
        if ws is None:
            return
        self._ws = None
        await ws.close(codigo, motivo)
        self._registrar_cierre(ws)


async def _principal(
    config: Config,
    abrir_serie: AbrirSerie,
    conectar_ws: ConectarWs,
    parar: asyncio.Event | None,
) -> int:
    """Ejecuta el puente con Ctrl+C (SIGINT) como parada limpia (RF-16)."""
    evento = parar if parar is not None else asyncio.Event()
    bucle = asyncio.get_running_loop()

    def al_ctrl_c(*_args: object) -> None:
        bucle.call_soon_threadsafe(evento.set)

    try:
        manejador_previo = signal.signal(signal.SIGINT, al_ctrl_c)
    except ValueError:  # solo se pueden instalar manejadores desde el hilo principal
        manejador_previo = None
    try:
        return await Puente(config, abrir_serie, conectar_ws).ejecutar(evento)
    finally:
        if manejador_previo is not None:
            signal.signal(signal.SIGINT, manejador_previo)


def main(
    argv: list[str] | None = None,
    abrir_serie: AbrirSerie = abrir_serie_real,
    conectar_ws: ConectarWs = conectar_ws_real,
    parar: asyncio.Event | None = None,
) -> int:
    """Punto de entrada: lee los argumentos y ejecuta el puente hasta Ctrl+C. Devuelve 0 (RF-01)."""
    args = construir_parser().parse_args(argv)
    config = Config(puerto=args.puerto, baudios=args.baudios, url=args.url)
    return asyncio.run(_principal(config, abrir_serie, conectar_ws, parar))


if __name__ == "__main__":
    sys.exit(main())
