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

**Mecánica SIMULADA (spec 003, plan §3.5).** Por defecto (`senal = "senoidal"`) el simulador emite la senoidal
anterior y `tarar` responde `VACIO_SIM`; ese comportamiento no cambia. Tras `quitar_pesa()`, `colocar_pesa()` o
`colocar_persona()` la señal pasa a `senal = "mecanica"`: los crudos salen de `Mecanica`, una mecánica **SIMULADA**
(valores inventados, no son de la plataforma): cero y sensibilidad por celda, pérdida de carga que depende de la
posición (centro +15 % frente a las esquinas), factor por celda, deriva del cero y ruido gaussiano con semilla fija.
Escenarios SIMULADOS de verificación: deriva excesiva (`configurar(deriva_cuentas_por_s={"C1": 700.0})`), ruido
excesivo (`configurar(ruido_cuentas=2000.0)`) y cambio de mecánica (`cambiar_mecanica(factor_celda={"C1": 1.25})`).
La pesa virtual (`colocar_pesa`) y la persona SIMULADA (`colocar_persona`, COP que oscila ±15 mm alrededor de
(10, −5) mm a 0,3 Hz) son también SIMULADAS.

Uso (desde la raíz del repositorio):

    python scripts/simulador_esp32.py --url ws://127.0.0.1:8000/ws/dispositivo [--modo normal] [--hz 10]

Modos de fallo (`--modo`): sin_presentacion, version_incompatible, sin_prueba, invalidas, salta_seq, duplica,
desordena, desconecta, rechaza_iniciar, no_responde, pierde_primera, iniciar_sin_respuesta. Cada uno provoca un
comportamiento concreto del contrato para que el backend lo descarte, lo cuente o lo rechace. `pierde_primera` no
envía la primera respuesta de cada `id` de comando (el backend la reenvía con el mismo `id`, enmienda 002 D-014);
`iniciar_sin_respuesta` arranca las muestras pero nunca confirma `iniciar` (RF-06c: el backend da 504 y manda `detener`).

No lee variables de entorno ni ficheros `.env`. No reconecta: si el backend cierra la conexión, termina.
"""

import argparse
import asyncio
import json
import logging
import math
import random
import time
from dataclasses import dataclass, field, fields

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
    "pierde_primera",
    "iniciar_sin_respuesta",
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

# ---------------------------------------------------------------------------------------------------------------
# Mecánica SIMULADA (plan 003 §3.5). TODOS LOS VALORES DE ESTA SECCIÓN SON SIMULADOS: son inventados para probar
# el backend y el ajuste; no son de la plataforma real ni de `firmware/calibracion/resultados/`.
# ---------------------------------------------------------------------------------------------------------------
CELDAS = ("C1", "C2", "C3", "C4")
# Apoyos a ±250 mm del centro (SIMULADO, plan 003 §3.1): C1 (+,−), C2 (+,+), C3 (−,+), C4 (−,−).
SEMILADO_MM = 250.0
# Radio de referencia de la pérdida de carga en el centro: g(x,y) = 1 + A·(1 − (x²+y²)/(2·200²)).
RADIO_PERDIDA_MM = 200.0
# Rango de cuentas del HX711 (24 bits con signo).
CRUDO_MIN = -8388608
CRUDO_MAX = 8388607
# Semilla fija del ruido gaussiano (reproducible entre ejecuciones).
SEMILLA_RUIDO = 12345
# Persona SIMULADA: el COP oscila ±15 mm alrededor de (10, −5) mm a 0,3 Hz.
PERSONA_CENTRO_MM = (10.0, -5.0)
PERSONA_AMPLITUD_MM = 15.0
PERSONA_FRECUENCIA_HZ = 0.3


def phi(x_mm: float, y_mm: float) -> dict[str, float]:
    """Pesos estáticos SIMULADOS de una carga unitaria en (x, y) mm (plan 003 §3.1). Suman 1."""
    u = x_mm / SEMILADO_MM
    v = y_mm / SEMILADO_MM
    return {
        "C1": (1 + u) * (1 - v) / 4,
        "C2": (1 + u) * (1 + v) / 4,
        "C3": (1 - u) * (1 + v) / 4,
        "C4": (1 - u) * (1 - v) / 4,
    }


def ganancia(x_mm: float, y_mm: float, perdida_centro: float) -> float:
    """g(x,y) SIMULADA = 1 + A·(1 − (x²+y²)/(2·200²)): el centro responde más que las esquinas."""
    return 1 + perdida_centro * (1 - (x_mm * x_mm + y_mm * y_mm) / (2 * RADIO_PERDIDA_MM**2))


@dataclass
class Mecanica:
    """Mecánica SIMULADA de la plataforma. **SIMULADO:** todos los valores son inventados, no son medidas.

    `crudo(t_s, carga)` con `carga = (masa_kg, x_mm, y_mm)` o `None` (sin carga):
        c_i = round(cero_i + deriva_i·t_s + sens_i·factor_i·masa·φ_i(x,y)·g(x,y) + ruido), recortado a 24 bits.
    """

    cero: dict = field(default_factory=lambda: dict(CERO_SIM))
    sensibilidad: dict = field(default_factory=lambda: dict(SENS_SIM))
    perdida_centro: float = 0.15
    factor_celda: dict = field(default_factory=lambda: {c: 1.0 for c in CELDAS})
    deriva_cuentas_por_s: dict = field(default_factory=lambda: {c: 0.0 for c in CELDAS})
    ruido_cuentas: float = 15.0
    _rng: random.Random = field(default_factory=lambda: random.Random(SEMILLA_RUIDO), repr=False)

    def crudo(self, t_s: float, carga: tuple[float, float, float] | None) -> dict[str, int]:
        """Crudos enteros SIMULADOS. Con `ruido_cuentas = 0` el resultado es determinista."""
        pesos = phi(carga[1], carga[2]) if carga is not None else None
        g = ganancia(carga[1], carga[2], self.perdida_centro) if carga is not None else None
        crudo: dict[str, int] = {}
        for c in CELDAS:
            valor = self.cero[c] + self.deriva_cuentas_por_s[c] * t_s
            if carga is not None:
                valor = valor + self.sensibilidad[c] * self.factor_celda[c] * carga[0] * pesos[c] * g
            if self.ruido_cuentas > 0:
                valor = valor + self._rng.gauss(0.0, self.ruido_cuentas)
            crudo[c] = min(max(round(valor), CRUDO_MIN), CRUDO_MAX)
        return crudo

    def vacio(self, t_s: float) -> dict[str, float]:
        """Vacío SIMULADO de `tarar` en el modo mecánica: `cero + deriva·t` con 1 decimal (sin ruido)."""
        return {c: round(self.cero[c] + self.deriva_cuentas_por_s[c] * t_s, 1) for c in CELDAS}


class Simulador:
    """Simula un ESP32 conectado al backend por WebSocket.

    Atributos públicos (para pruebas):
        presentado: se activa al enviar la presentación.
        terminado: se activa al cerrarse la conexión.
        cierre: (código, motivo) de la trama de cierre, o None si no hubo cierre.
        comandos: comandos recibidos, con la clave extra "recibido_en" (time.monotonic()).
        enviadas: contadores de mensajes enviados (ver CONTADORES).
        marcas_envio: instante `time.monotonic()` del envío por `seq` de la prueba en curso (SIMULADO; solo con
            `registrar_envios=True`, para la verificación de latencia). Se vacía en cada `iniciar`.
    """

    def __init__(
        self,
        url: str,
        modo: str = "normal",
        hz: float = 10.0,
        cantidad: int = 20,
        desconecta_tras: int = 10,
        version_contrato: str = "1.0",
        registrar_envios: bool = False,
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
        self.registrar_envios = registrar_envios
        self.marcas_envio: dict[int, float] = {}

        self._prueba_id: str | None = None
        self._tarea_muestras: asyncio.Task | None = None
        self._tarea_sin_prueba: asyncio.Task | None = None
        # Modo pierde_primera: ids de comando cuya primera respuesta ya se descartó
        self._ids_con_respuesta_perdida: set[str] = set()

        # Mecánica SIMULADA (plan 003 §3.5). Por defecto la señal es la senoidal de siempre.
        self.senal = "senoidal"
        self.mecanica = Mecanica()
        self._carga: tuple[float, float, float] | None = None
        self._persona_kg: float | None = None
        self._inicio = time.monotonic()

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
            if self.senal == "mecanica":
                vacio = self.mecanica.vacio(time.monotonic() - self._inicio)
            else:
                vacio = dict(VACIO_SIM)
            await self._responder(ws, comando, "terminado", extra={"vacio_crudo": vacio, "lecturas": lecturas})

    async def _iniciar(self, ws, comando: dict) -> None:
        """Acepta la prueba y arranca el envío de muestras desde seq 0 (o la rechaza en rechaza_iniciar)."""
        self.marcas_envio = {}
        if self.modo == "rechaza_iniciar":
            await self._responder(ws, comando, "rechazado", motivo="simulado")
            return
        self._parar_muestras()
        self._prueba_id = comando.get("prueba_id")
        if self.modo == "iniciar_sin_respuesta":
            # Acepta y transmite, pero la confirmación nunca sale del dispositivo
            log.info("SIMULADO: iniciar aceptado sin enviar respuesta (modo iniciar_sin_respuesta)")
        else:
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
        # pierde_primera: la primera respuesta de cada id se pierde; el reenvío del backend (mismo id) sí se contesta
        if self.modo == "pierde_primera" and comando.get("id") not in self._ids_con_respuesta_perdida:
            self._ids_con_respuesta_perdida.add(comando.get("id"))
            log.info("SIMULADO: respuesta a %s descartada (modo pierde_primera)", comando.get("tipo"))
            return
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
        if self.registrar_envios:
            self.marcas_envio[seq] = time.monotonic()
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

    def quitar_pesa(self) -> None:
        """Quita la pesa y la persona SIMULADAS (carga nula). Pasa la señal a la mecánica SIMULADA."""
        self._carga = None
        self._persona_kg = None
        self.senal = "mecanica"

    def colocar_pesa(self, masa_kg: float, x_mm: float, y_mm: float) -> None:
        """Coloca una pesa SIMULADA de `masa_kg` en (x_mm, y_mm). Pasa la señal a la mecánica SIMULADA."""
        self._carga = (float(masa_kg), float(x_mm), float(y_mm))
        self._persona_kg = None
        self.senal = "mecanica"

    def colocar_persona(self, masa_kg: float) -> None:
        """Coloca una persona SIMULADA de `masa_kg` cuyo COP oscila alrededor de (10, −5) mm (SIMULADO)."""
        self._persona_kg = float(masa_kg)
        self._carga = None
        self.senal = "mecanica"

    def cambiar_mecanica(self, **cambios) -> None:
        """Cambia campos de la `Mecanica` SIMULADA (p. ej. `factor_celda={"C1": 1.25}`).

        Los campos de tipo diccionario se fusionan con los anteriores: `factor_celda={"C1": 1.25}` cambia solo C1.
        """
        campos = {f.name for f in fields(Mecanica) if not f.name.startswith("_")}
        for nombre, valor in cambios.items():
            if nombre not in campos:
                raise ValueError(f"campo de mecánica desconocido: {nombre}")
            actual = getattr(self.mecanica, nombre)
            if isinstance(actual, dict):
                valor = {**actual, **valor}
            setattr(self.mecanica, nombre, valor)

    def configurar(self, **kw) -> None:
        """Ajusta deriva, ruido o pérdida de carga de la mecánica SIMULADA (SIMULADO)."""
        permitidos = {"deriva_cuentas_por_s", "ruido_cuentas", "perdida_centro"}
        desconocidos = set(kw) - permitidos
        if desconocidos:
            raise ValueError(f"configuración no permitida: {sorted(desconocidos)}")
        self.cambiar_mecanica(**kw)

    def _carga_en(self, t_s: float) -> tuple[float, float, float] | None:
        """Carga presente en el instante `t_s`. La persona SIMULADA tiene un COP que oscila (SIMULADO)."""
        if self._persona_kg is None:
            return self._carga
        angulo = 2 * math.pi * PERSONA_FRECUENCIA_HZ * t_s
        x = PERSONA_CENTRO_MM[0] + PERSONA_AMPLITUD_MM * math.sin(angulo)
        y = PERSONA_CENTRO_MM[1] + PERSONA_AMPLITUD_MM * math.cos(angulo)
        return (self._persona_kg, x, y)

    def _celdas_actuales(self, t_ms: int) -> dict[str, int]:
        """Crudos de la muestra: senoidal por defecto, o mecánica SIMULADA tras colocar/quitar pesa."""
        if self.senal == "mecanica":
            t_s = time.monotonic() - self._inicio
            return self.mecanica.crudo(t_s, self._carga_en(t_s))
        return self._celdas_crudo(t_ms / 1000.0)

    def _muestra(self, prueba_id: str, seq: int, t_ms: int) -> dict:
        return {
            "tipo": "muestra",
            "prueba_id": prueba_id,
            "seq": seq,
            "t_ms": t_ms,
            "celdas_crudo": self._celdas_actuales(t_ms),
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
