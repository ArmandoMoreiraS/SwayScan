"""Simulador del ESP32 para probar el backend sin hardware (spec 002, contrato docs/contratos/esp32-backend-v1.md).

**Todos los datos que produce este simulador son SIMULADOS.** No representan a ninguna persona ni derivan de
mediciones reales. La señal de cada celda se genera primero en kg SIMULADOS, una senoidal de prueba con fase
distinta por celda:

    kg_i = round(10.0 + 0.5*sin(2π·0.3·t + fase_i), 3)

y después se transforma en cuentas crudas SIMULADAS del HX711 (enteros de 24 bits):

    crudo_i = round(CERO_SIM[Ci] + SENS_SIM[Ci]·kg_i)

El cero y la sensibilidad de cada celda son **inventados**, con signos distintos entre celdas. No representan la
plataforma ni ninguna calibración. Los mensajes viajan con `celdas_crudo` y sin calibración: el backend asigna la
calibración `SIMULADO` al registro de la prueba. `tarar` responde con un vacío SIMULADO (`VACIO_SIM`).

Sirve solo para comprobar el flujo del backend (presentación, comandos, muestras, descartes). No es una señal
representativa de la plataforma ni de una evaluación.

Uso (desde la raíz del repositorio):

    python scripts/simulador_esp32.py --url ws://127.0.0.1:8000/ws/dispositivo [--modo normal] [--hz 10]

Modos de fallo (`--modo`): sin_presentacion, version_incompatible, sin_prueba, invalidas, salta_seq, duplica,
desordena, desconecta, rechaza_iniciar, no_responde. Cada uno provoca un comportamiento concreto del contrato
para que el backend lo descarte, lo cuente o lo rechace.

No lee variables de entorno ni ficheros `.env`. No reconecta: si el backend cierra la conexión, termina.
"""

import argparse
import asyncio
import json
import logging
import math
import time

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

# Modos de simulación (plan 002 §3.6).
MODOS = (
    "normal",
    "sin_presentacion",
    "version_incompatible",
    "sin_prueba",
    "invalidas",
    "salta_seq",
    "duplica",
    "desordena",
    "desconecta",
    "rechaza_iniciar",
    "no_responde",
)

# Marca fija de origen en la presentación y en cada muestra (contrato v1.0).
ORIGEN = "simulado"
FIRMWARE = "simulador-0.2"

# Cero y sensibilidad SIMULADOS por celda (cuentas y cuentas/kg). Son inventados, con signos distintos entre
# celdas; no representan la plataforma ni ninguna calibración.
CERO_SIM = {"C1": 120000, "C2": -85000, "C3": 40000, "C4": -15000}
SENS_SIM = {"C1": 21000, "C2": -19500, "C3": 22500, "C4": -20500}

# Vacío SIMULADO que devuelve `tarar`: el cero más un desplazamiento fijo, para que sean decimales.
VACIO_SIM = {"C1": 120000.4, "C2": -84999.6, "C3": 40000.2, "C4": -15000.1}

# Lecturas del vacío por defecto si el comando `tarar` no trae `lecturas` válido (contrato v1.0).
LECTURAS_TARA_DEFECTO = 30

# Prueba inexistente que usa el modo sin_prueba (plan 002 §3.6).
PRUEBA_NULA = "00000000-0000-0000-0000-000000000000"

# Versión que declara el modo version_incompatible.
VERSION_INCOMPATIBLE = "2.0"

# Tipos de muestra mal formada que rota el modo invalidas.
FALLOS_MUESTRA = ("sin_celdas", "celda_abc", "celda_nan", "tres_celdas", "celda_decimal", "celda_fuera_rango")

# Tiempo que tarda `tarar` en responder.
RETARDO_TARA_S = 0.5

# Nombres de los contadores de `Simulador.enviadas`.
CONTADORES = ("validas", "invalidas", "saltadas", "duplicadas", "fuera_de_orden", "sin_prueba")

log = logging.getLogger("simulador_esp32")


class Simulador:
    """Simula un ESP32 conectado al backend por WebSocket.

    Atributos públicos (para pruebas):
        presentado: se activa al enviar la presentación.
        terminado: se activa al cerrarse la conexión.
        cierre: (código, motivo) de la trama de cierre, o None si no hubo cierre.
        comandos: comandos recibidos, con la clave extra "recibido_en" (time.monotonic()).
        enviadas: contadores de mensajes enviados (ver CONTADORES).
    """

    def __init__(
        self,
        url: str,
        modo: str = "normal",
        hz: float = 10.0,
        cantidad: int = 20,
        desconecta_tras: int = 10,
        version_contrato: str = "1.0",
    ):
        self.url = url
        self.modo = modo
        self.hz = hz
        self.cantidad = cantidad
        self.desconecta_tras = desconecta_tras
        self.version_contrato = version_contrato

        self.presentado = asyncio.Event()
        self.terminado = asyncio.Event()
        self.cierre: tuple[int | None, str] | None = None
        self.comandos: list[dict] = []
        self.enviadas: dict[str, int] = {clave: 0 for clave in CONTADORES}

        self._prueba_id: str | None = None
        self._tarea_muestras: asyncio.Task | None = None
        self._tarea_sin_prueba: asyncio.Task | None = None

    async def ejecutar(self) -> None:
        """Conecta, se presenta y atiende comandos hasta que la conexión se cierra."""
        async with connect(self.url) as ws:
            if self.modo != "sin_presentacion":
                await ws.send(json.dumps(self._presentacion()))
                self.presentado.set()
                log.info("SIMULADO: presentación enviada (modo %s)", self.modo)
            if self.modo == "sin_prueba":
                self._tarea_sin_prueba = asyncio.create_task(self._emitir_muestras(ws, None, sin_prueba=True))
            try:
                async for trama in ws:
                    await self._procesar_comando(ws, trama)
            except ConnectionClosed as ex:
                marco = ex.rcvd
                self.cierre = (marco.code, marco.reason) if marco is not None else (None, "")
            else:
                self.cierre = (ws.close_code, ws.close_reason or "")
            finally:
                self._parar_muestras()
                if self._tarea_sin_prueba is not None:
                    self._tarea_sin_prueba.cancel()
                self.terminado.set()
                codigo, motivo = self.cierre or (None, "")
                log.info("conexión cerrada: código=%s motivo=%r", codigo, motivo)

    def _presentacion(self) -> dict:
        contrato = VERSION_INCOMPATIBLE if self.modo == "version_incompatible" else self.version_contrato
        return {
            "tipo": "presentacion",
            "contrato": contrato,
            "firmware": FIRMWARE,
            "origen": ORIGEN,
        }

    async def _procesar_comando(self, ws, trama: str) -> None:
        """Registra un comando y lo responde según su tipo. Ignora tramas que no son JSON con `tipo`."""
        try:
            comando = json.loads(trama)
        except (TypeError, ValueError):
            log.info("SIMULADO: trama no JSON ignorada")
            return
        if not isinstance(comando, dict) or not isinstance(comando.get("tipo"), str):
            return

        registro = dict(comando)
        registro["recibido_en"] = time.monotonic()
        self.comandos.append(registro)

        if self.modo in ("no_responde", "sin_presentacion"):
            return

        tipo = comando["tipo"]
        if tipo == "iniciar":
            await self._iniciar(ws, comando)
        elif tipo == "detener":
            await self._detener(ws, comando)
        elif tipo == "tarar":
            await asyncio.sleep(RETARDO_TARA_S)
            lecturas = comando.get("lecturas")
            if type(lecturas) is not int or lecturas < 1:
                lecturas = LECTURAS_TARA_DEFECTO
            await self._responder(
                ws, comando, "terminado", extra={"vacio_crudo": dict(VACIO_SIM), "lecturas": lecturas}
            )

    async def _iniciar(self, ws, comando: dict) -> None:
        """Acepta la prueba y arranca el envío de muestras desde seq 0 (o la rechaza en rechaza_iniciar)."""
        if self.modo == "rechaza_iniciar":
            await self._responder(ws, comando, "rechazado", motivo="simulado")
            return
        self._parar_muestras()
        self._prueba_id = comando.get("prueba_id")
        await self._responder(ws, comando, "aceptado")
        self._tarea_muestras = asyncio.create_task(self._emitir_muestras(ws, self._prueba_id))

    async def _detener(self, ws, comando: dict) -> None:
        """Para el envío de muestras. Si hay prueba activa y el `prueba_id` no coincide, la rechaza."""
        if self._prueba_id is not None and comando.get("prueba_id") != self._prueba_id:
            await self._responder(ws, comando, "rechazado", motivo="prueba_distinta")
            return
        self._parar_muestras()
        await self._responder(ws, comando, "aceptado")

    async def _responder(
        self, ws, comando: dict, resultado: str, motivo: str | None = None, extra: dict | None = None
    ) -> None:
        respuesta = {"tipo": "respuesta", "id": comando.get("id"), "resultado": resultado}
        if motivo is not None:
            respuesta["motivo"] = motivo
        if extra is not None:
            respuesta.update(extra)
        await ws.send(json.dumps(respuesta))

    def _parar_muestras(self) -> None:
        if self._tarea_muestras is not None:
            self._tarea_muestras.cancel()
            self._tarea_muestras = None
        self._prueba_id = None

    async def _emitir_muestras(self, ws, prueba_id: str | None, sin_prueba: bool = False) -> None:
        """Envía muestras a `hz` con planificación absoluta (sin deriva acumulada).

        Con `sin_prueba=True` envía `cantidad` muestras con la prueba nula y termina.
        En otro caso envía muestras de la prueba `prueba_id` hasta que se cancela la tarea.
        """
        inicio = time.monotonic()
        proximo = inicio
        periodo = 1.0 / self.hz
        seq = 0
        n = 0
        try:
            while not sin_prueba or n < self.cantidad:
                t_ms = int((time.monotonic() - inicio) * 1000)
                if sin_prueba:
                    await ws.send(json.dumps(self._muestra(PRUEBA_NULA, n, t_ms)))
                    self.enviadas["sin_prueba"] += 1
                else:
                    seq = await self._enviar_tick(ws, prueba_id, seq, n, t_ms)
                    if self.modo == "desconecta" and self.enviadas["validas"] >= self.desconecta_tras:
                        # Corte sin cierre limpio: el backend ve una desconexión abrupta.
                        ws.transport.abort()
                        return
                n += 1
                proximo += periodo
                await asyncio.sleep(max(0.0, proximo - time.monotonic()))
        except ConnectionClosed:
            return

    async def _enviar_tick(self, ws, prueba_id: str, seq: int, n: int, t_ms: int) -> int:
        """Envía lo que toca en este tick según el modo. Devuelve el siguiente `seq` válido."""
        if self.modo == "invalidas" and n % 3 == 2:
            mala = self._muestra_invalida(prueba_id, seq, t_ms, (n // 3) % len(FALLOS_MUESTRA))
            await ws.send(json.dumps(mala))
            self.enviadas["invalidas"] += 1
            return seq

        if self.modo == "desordena" and seq % 10 == 0:
            # Se envía seq+1 antes que seq; después continúa en seq+2.
            await ws.send(json.dumps(self._muestra(prueba_id, seq + 1, t_ms)))
            await ws.send(json.dumps(self._muestra(prueba_id, seq, t_ms)))
            self.enviadas["validas"] += 2
            self.enviadas["fuera_de_orden"] += 1
            return seq + 2

        mensaje = self._muestra(prueba_id, seq, t_ms)
        await ws.send(json.dumps(mensaje))
        self.enviadas["validas"] += 1
        siguiente = seq + 1

        if self.modo == "salta_seq" and seq == 5:
            siguiente += 3
            self.enviadas["saltadas"] += 3
        if self.modo == "duplica" and (seq + 1) % 5 == 0:
            await ws.send(json.dumps(mensaje))
            self.enviadas["duplicadas"] += 1
        return siguiente

    def _muestra(self, prueba_id: str, seq: int, t_ms: int) -> dict:
        return {
            "tipo": "muestra",
            "prueba_id": prueba_id,
            "seq": seq,
            "t_ms": t_ms,
            "celdas_crudo": self._celdas_crudo(t_ms / 1000.0),
            "origen": ORIGEN,
        }

    def _muestra_invalida(self, prueba_id: str, seq: int, t_ms: int, indice: int) -> dict:
        """Muestra mal formada del tipo `FALLOS_MUESTRA[indice]`."""
        mala = self._muestra(prueba_id, seq, t_ms)
        fallo = FALLOS_MUESTRA[indice]
        if fallo == "sin_celdas":
            del mala["celdas_crudo"]
        elif fallo == "celda_abc":
            mala["celdas_crudo"]["C1"] = "abc"
        elif fallo == "celda_nan":
            mala["celdas_crudo"]["C1"] = float("nan")
        elif fallo == "celda_decimal":
            mala["celdas_crudo"]["C1"] = 1.5
        elif fallo == "celda_fuera_rango":
            mala["celdas_crudo"]["C1"] = 8388608
        else:
            del mala["celdas_crudo"]["C4"]
        return mala

    @staticmethod
    def _celdas_crudo(t: float) -> dict[str, int]:
        """Cuentas crudas SIMULADAS (enteros de 24 bits) por celda, montaje C1..C4.

        Primero calcula kg SIMULADOS (10 kg ± 0.5 kg, con fases distintas) y luego los pasa a cuentas con
        `CERO_SIM` y `SENS_SIM`. Los valores son de prueba, no de la plataforma.
        """
        crudo: dict[str, int] = {}
        for i in range(4):
            celda = f"C{i + 1}"
            kg = round(10.0 + 0.5 * math.sin(2 * math.pi * 0.3 * t + i * math.pi / 2), 3)
            crudo[celda] = round(CERO_SIM[celda] + SENS_SIM[celda] * kg)
        return crudo


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Simulador del ESP32 de SwayScan. TODOS LOS DATOS SON SIMULADOS (no son de una persona)."
    )
    parser.add_argument("--url", required=True, help="URL del WebSocket, p. ej. ws://127.0.0.1:8000/ws/dispositivo")
    parser.add_argument("--modo", default="normal", choices=MODOS, help="Modo de simulación (normal por defecto)")
    parser.add_argument("--hz", type=float, default=10.0, help="Frecuencia de muestras (10 por defecto)")
    parser.add_argument("--version-contrato", default="1.0", help="Versión que declara en la presentación")
    parser.add_argument("--cantidad", type=int, default=20, help="Muestras del modo sin_prueba (20 por defecto)")
    parser.add_argument(
        "--desconecta-tras", type=int, default=10, help="Muestras antes de cortar en modo desconecta (10 por defecto)"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = construir_parser().parse_args(argv)
    simulador = Simulador(
        url=args.url,
        modo=args.modo,
        hz=args.hz,
        cantidad=args.cantidad,
        desconecta_tras=args.desconecta_tras,
        version_contrato=args.version_contrato,
    )
    try:
        asyncio.run(simulador.ejecutar())
    except KeyboardInterrupt:
        log.info("detenido por el usuario")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
