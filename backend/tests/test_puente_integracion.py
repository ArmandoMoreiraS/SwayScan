"""Prueba de integración del puente USB con un servidor WebSocket local (spec 004, tarea T16). SIMULADO.

El servidor en `127.0.0.1` es un doble SIMULADO del backend: exige la `presentacion` como primer mensaje,
puede rechazar con 4002 y registra lo que recibe. El puente real (`conectar_ws_real`) corre con un
`Esp32Virtual` (SIMULADO) como serie. Cubren RF-11 (códigos de cierre), RF-12 (caída del serie), RF-13 y RF-16
(parada limpia), RF-19 y RNF-03 y RNF-04 (recuperación y latencia de parada). Son tiempos reales: el archivo dura
unos segundos.
"""

import asyncio
import json
import time
from typing import Self

import falsos_puente  # noqa: F401  (inserta scripts/ en sys.path)
import puente_usb as p
from falsos_puente import esperar
from verificacion.esp32_virtual import Esp32Virtual
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

PRUEBA_ID = "7d1c2b3a-4e5f-4a6b-8c9d-0e1f2a3b4c5d"  # UUID SIMULADO
FIRMWARE_SIMULADO = "swayscan-fw-0.2-usb"


class VirtualEspia(Esp32Virtual):
    """ESP32 virtual SIMULADO que cuenta cuántas veces lo cierra el puente."""

    def __init__(self, **kw):
        super().__init__(intervalo_s=0.02, retardo_tara_s=0.05, **kw)
        self.cierres = 0

    def close(self) -> None:
        self.cierres += 1
        super().close()


def _json(texto):
    """Mensaje JSON de una trama recibida, o None si no es JSON."""
    if not isinstance(texto, str):
        return None
    try:
        mensaje = json.loads(texto)
    except ValueError:
        return None
    return mensaje if isinstance(mensaje, dict) else None


def _es_presentacion(texto) -> bool:
    mensaje = _json(texto)
    return mensaje is not None and mensaje.get("tipo") == "presentacion" and mensaje.get("contrato") == "1.0"


class ServidorSimulado:
    """Servidor WebSocket mínimo SIMULADO que hace de backend en `127.0.0.1`."""

    def __init__(self):
        self.puerto = 0
        self.rechazar_con: int | None = None  # si no es None, cierra con ese código nada más aceptar
        self.recibidos: list[str] = []  # tramas que llegan del puente (incluida la presentación)
        self.presentaciones = 0
        self.cierres: list[int | None] = []  # código con el que terminó cada conexión
        self._ws = None
        self._servidor = None

    async def arrancar(self) -> None:
        """Arranca en `self.puerto` (0 = puerto libre; tras la primera vez, el mismo puerto)."""
        self._servidor = await serve(self._manejar, "127.0.0.1", self.puerto)
        self.puerto = self._servidor.sockets[0].getsockname()[1]

    async def parar(self) -> None:
        if self._servidor is not None:
            self._servidor.close()
            await self._servidor.wait_closed()
            self._servidor = None

    async def enviar(self, trama: str) -> None:
        """Envía un comando del backend al puente (SIMULADO)."""
        await self._ws.send(trama)

    async def cortar(self, codigo: int = 1001) -> None:
        """Cierra la conexión activa desde el servidor (SIMULADO): el puente reintentará."""
        if self._ws is not None:
            await self._ws.close(codigo, "corte SIMULADO")

    def mensajes(self) -> list[dict]:
        return [m for m in (_json(t) for t in self.recibidos) if m is not None]

    async def _manejar(self, ws) -> None:
        try:
            if self.rechazar_con is not None:
                await ws.close(self.rechazar_con, "rechazo SIMULADO")
                return
            try:
                primer = await asyncio.wait_for(ws.recv(), 5)
            except TimeoutError:
                primer = None
            if not _es_presentacion(primer):
                await ws.close(4003, "presentacion invalida SIMULADA")
                return
            self.presentaciones += 1
            self.recibidos.append(primer)
            self._ws = ws
            async for trama in ws:
                self.recibidos.append(trama)
        except ConnectionClosed:
            pass
        finally:
            if self._ws is ws:
                self._ws = None
            self.cierres.append(ws.close_code)


class Entorno:
    """Servidor SIMULADO + puente real + ESP32 virtual, en el mismo bucle de eventos."""

    def __init__(self, reintento_s: float = p.REINTENTO_S):
        self.srv = ServidorSimulado()
        self.reintento_s = reintento_s
        self.salida: list[str] = []
        self.virtuales: list[VirtualEspia] = []
        self.parar = asyncio.Event()
        self.tarea: asyncio.Task | None = None

    def _fabrica(self, _config) -> VirtualEspia:
        virtual = VirtualEspia()
        self.virtuales.append(virtual)
        return virtual

    async def __aenter__(self) -> Self:
        await self.srv.arrancar()
        config = p.Config(url=f"ws://127.0.0.1:{self.srv.puerto}/ws/dispositivo", reintento_s=self.reintento_s)
        puente = p.Puente(config, self._fabrica, p.conectar_ws_real, salida=self.salida.append)
        self.tarea = asyncio.create_task(puente.ejecutar(self.parar))
        return self

    async def __aexit__(self, *_args) -> None:
        self.parar.set()
        try:
            await asyncio.wait_for(self.tarea, 3)
        except (TimeoutError, asyncio.CancelledError):
            self.tarea.cancel()
        await self.srv.parar()


async def _conexion_presentada(ent: Entorno, timeout: float = 5) -> bool:
    return await esperar(lambda: ent.srv.presentaciones >= 1, timeout)


async def _test_conexion() -> None:
    async with Entorno() as ent:
        assert await _conexion_presentada(ent)
        primera = _json(ent.srv.recibidos[0])
        assert primera["origen"] == "simulado"
        assert primera["firmware"] == FIRMWARE_SIMULADO
        assert not any(m.get("tipo") == "presentar" for m in ent.srv.mensajes())


def test_conexion_envia_presentacion_y_nunca_presentar():
    """(a) El primer mensaje es `presentacion` (origen simulado) y `presentar` nunca llega al WS."""
    asyncio.run(_test_conexion())


async def _test_comandos() -> None:
    async with Entorno() as ent:
        assert await _conexion_presentada(ent)
        srv = ent.srv

        await srv.enviar('{"tipo":"tarar","id":"t1"}')
        assert await esperar(
            lambda: any(m.get("tipo") == "respuesta" and m.get("id") == "t1" for m in srv.mensajes()), 5
        )
        tara = next(m for m in srv.mensajes() if m.get("id") == "t1")
        assert tara["resultado"] == "terminado"

        iniciar = json.dumps({"tipo": "iniciar", "id": "i1", "prueba_id": PRUEBA_ID})
        await srv.enviar(iniciar)
        assert await esperar(
            lambda: any(m.get("tipo") == "respuesta" and m.get("id") == "i1" for m in srv.mensajes()), 5
        )
        assert await esperar(lambda: sum(m.get("tipo") == "muestra" for m in srv.mensajes()) >= 5, 5)
        seqs = [m["seq"] for m in srv.mensajes() if m.get("tipo") == "muestra"][:5]
        assert seqs == list(range(seqs[0], seqs[0] + 5))  # SIMULADO: consecutivos

        await srv.enviar(json.dumps({"tipo": "detener", "id": "d1", "prueba_id": PRUEBA_ID}))
        assert await esperar(
            lambda: any(m.get("tipo") == "respuesta" and m.get("id") == "d1" for m in srv.mensajes()), 5
        )
        respuesta = next(m for m in srv.mensajes() if m.get("id") == "d1")
        assert respuesta["resultado"] == "aceptado"


def test_comandos_tarar_iniciar_detener_ida_y_vuelta():
    """(b) El backend envía tarar, iniciar y detener; las respuestas y las muestras vuelven por el WS."""
    asyncio.run(_test_comandos())


async def _test_rechazo_4002() -> None:
    async with Entorno(reintento_s=0.2) as ent:
        assert await _conexion_presentada(ent)
        ent.srv.rechazar_con = 4002
        await ent.srv.cortar()  # el rechazo afecta a las conexiones nuevas: se fuerza un reintento
        assert await esperar(lambda: 4002 in ent.srv.cierres, 5)
        assert await esperar(lambda: any("codigo=4002" in linea for linea in ent.salida), 2)
        base = ent.srv.presentaciones
        ent.srv.rechazar_con = None
        assert await esperar(lambda: ent.srv.presentaciones > base, 5)


def test_rechazo_4002_se_muestra_y_reintenta_solo():
    """(c) Con 4002 el puente lo imprime y reintenta; al quitar el rechazo se conecta solo (RF-11)."""
    asyncio.run(_test_rechazo_4002())


async def _test_reinicio_servidor() -> None:
    async with Entorno() as ent:
        assert await _conexion_presentada(ent)
        base = ent.srv.presentaciones
        await ent.srv.parar()
        await asyncio.sleep(0.5)
        await ent.srv.arrancar()  # mismo puerto
        inicio = time.monotonic()
        assert await esperar(lambda: ent.srv.presentaciones > base, 3.5)
        assert time.monotonic() - inicio <= 3.5


def test_recupera_la_conexion_tras_volver_el_servidor():
    """(d) RNF-03: con el reintento real de 2 s, la presentación vuelve ≤ 3 s después de reiniciar el servidor."""
    asyncio.run(_test_reinicio_servidor())


async def _test_parada() -> None:
    async with Entorno() as ent:
        assert await _conexion_presentada(ent)
        virtual = ent.virtuales[0]
        ent.parar.set()
        inicio = time.monotonic()
        codigo = await asyncio.wait_for(ent.tarea, 2)
        assert codigo == 0
        assert time.monotonic() - inicio <= 2
        assert await esperar(lambda: 1000 in ent.srv.cierres, 2)
        assert virtual.cierres == 1
        lineas = len(virtual.lineas_recibidas)
        await asyncio.sleep(0.3)
        assert len(virtual.lineas_recibidas) == lineas  # nada se escribe tras la parada


def test_parada_cierra_con_1000_y_el_serie_virtual():
    """(e) RF-16 y RNF-04: `parar` termina en ≤ 2 s, el servidor ve 1000 y el serie se cierra sin escrituras."""
    asyncio.run(_test_parada())


async def _test_caida_serie() -> None:
    async with Entorno() as ent:
        assert await _conexion_presentada(ent)
        ent.virtuales[0].caer()
        assert await esperar(lambda: 1001 in ent.srv.cierres, 3)
        base = ent.srv.presentaciones
        inicio = time.monotonic()
        assert await esperar(lambda: ent.srv.presentaciones > base, 6)
        assert time.monotonic() - inicio <= 6  # 2 s + 3 s + 1 s (plan §4)
        assert len(ent.virtuales) == 2  # el puente abrió un serie nuevo (SIMULADO)


def test_caida_del_serie_se_recupera_con_un_virtual_nuevo():
    """(f) RF-12: `caer()` cierra el WS con 1001 y, con un serie nuevo, la presentación vuelve en plazo."""
    asyncio.run(_test_caida_serie())
