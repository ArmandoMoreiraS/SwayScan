"""Grupo del puente USB de la verificación automática (spec 004, plan §4.1 filas U01..U04; T17).

Ejecuta el puente real (`scripts/puente_usb.py`) con un ESP32 virtual (`verificacion/esp32_virtual.py`) como
puerto serie y comprueba, contra el backend Docker, que el dispositivo se conecta con origen `simulado`, que
tarar, iniciar y detener funcionan y que las muestras llegan.

**Todo es SIMULADO**: el ESP32 es un doble que genera datos inventados (origen `simulado`). No abre ningún
puerto COM ni toca hardware. Si ya hay un dispositivo conectado (p. ej. el simulador), las filas se marcan
OMITIDA porque el backend solo admite un dispositivo a la vez (`4002`).

Las filas usan las funciones del núcleo (`nucleo.py`); no se escribe SQL propio.
"""

import asyncio
import threading

import puente_usb as p

from verificacion.esp32_virtual import Esp32Virtual
from verificacion.nucleo import (
    Tabla,
    comprobar,
    conectado_a,
    detener_prueba,
    es_uuid,
    esperar_a,
    estado_a,
    http_a,
    ws_url,
)

# Filas de la verificación del puente (plan §4.1).
FILAS = (
    ("U01", "Puente + ESP32 virtual: /estado muestra dispositivo conectado con origen simulado", "RF-18, RF-19"),
    ("U02", "POST /dispositivo/tarar: 200 con resultado terminado y lecturas 30", "RF-18"),
    ("U03", "POST /pruebas y ≈ 3 s después la prueba tiene ≥ 1 muestra válida y 0 inválidas", "RF-18, RF-06"),
    ("U04", "POST /pruebas/{id}/detener: la prueba queda detenida", "RF-18"),
)

MOTIVO_OMITIDA = "ya hay un dispositivo conectado (p. ej. el simulador); el backend admite uno solo"

# Estado compartido entre las filas de este grupo (se reinicia en `ejecutar`).
_ESTADO: dict[str, str | None] = {"prueba_id": None}


class _PuenteEnHilo:
    """Puente real en un hilo con su propio bucle de eventos. Su serie es un ESP32 virtual SIMULADO."""

    def __init__(self, virtual: Esp32Virtual, url: str):
        self._virtual = virtual
        self._url = url
        self._listo = threading.Event()
        self._bucle: asyncio.AbstractEventLoop | None = None
        self._parar: asyncio.Event | None = None
        self._hilo = threading.Thread(target=self._correr, daemon=True)

    def iniciar(self) -> None:
        """Arranca el hilo; no lanza excepción si tarda: las filas U fallarán por su cuenta."""
        self._hilo.start()
        self._listo.wait(5)

    def parar(self) -> None:
        """Pide la parada del puente (Ctrl+C simulado) y espera a que termine."""
        if self._bucle is not None and self._parar is not None:
            self._bucle.call_soon_threadsafe(self._parar.set)
        self._hilo.join(5)

    def _correr(self) -> None:
        asyncio.run(self._principal())

    async def _principal(self) -> None:
        self._bucle = asyncio.get_running_loop()
        self._parar = asyncio.Event()
        # `salida` descartada: la consola del puente no forma parte de la tabla.
        puente = p.Puente(
            p.Config(url=self._url),
            lambda _config: self._virtual,
            p.conectar_ws_real,
            salida=lambda _linea: None,
        )
        self._listo.set()
        await puente.ejecutar(self._parar)


# ---------------------------------------------------------------------------
# Filas (SIMULADAS)
# ---------------------------------------------------------------------------


async def _no_conectado() -> bool:
    return not await conectado_a()


async def _u01() -> tuple[bool, str]:
    conectado = await esperar_a(conectado_a, 15)
    if not conectado:
        return False, "el dispositivo no se conectó en 15 s"
    dispositivo = (await estado_a()).get("dispositivo", {})
    origen = dispositivo.get("origen")
    return origen == "simulado", f"conectado: sí; origen={origen}"


async def _u02() -> tuple[bool, str]:
    codigo, cuerpo, _ = await http_a("POST", "/dispositivo/tarar")
    cuerpo = cuerpo if isinstance(cuerpo, dict) else {}
    resultado = cuerpo.get("resultado")
    lecturas = cuerpo.get("lecturas")
    ok = codigo == 200 and resultado == "terminado" and lecturas == 30
    return ok, f"HTTP {codigo}; resultado={resultado}; lecturas={lecturas}"


async def _u03() -> tuple[bool, str]:
    codigo, cuerpo, _ = await http_a("POST", "/pruebas", {"condicion": 1, "duracion_s": 30})
    prueba = cuerpo.get("prueba") if isinstance(cuerpo, dict) else None
    pid = prueba.get("id") if isinstance(prueba, dict) else None
    if codigo != 201 or not es_uuid(pid or ""):
        return False, f"HTTP {codigo}; sin prueba con UUID"
    _ESTADO["prueba_id"] = pid
    await asyncio.sleep(3)
    activa = (await estado_a()).get("prueba_activa") or {}
    contadores = activa.get("contadores") or {}
    validas = contadores.get("validas")
    invalidas = contadores.get("invalidas")
    ok = type(validas) is int and validas >= 1 and invalidas == 0
    return ok, f"muestras válidas={validas}; inválidas={invalidas} (SIMULADAS)"


async def _u04() -> tuple[bool, str]:
    pid = _ESTADO.get("prueba_id")
    if not es_uuid(pid or ""):
        return False, "no hay prueba que detener (U03 no la creó)"
    codigo, cuerpo, _ = await http_a("POST", f"/pruebas/{pid}/detener")
    prueba = cuerpo.get("prueba") if isinstance(cuerpo, dict) else None
    estado = prueba.get("estado") if isinstance(prueba, dict) else None
    _ESTADO["prueba_id"] = None
    return codigo == 200 and estado == "detenida", f"HTTP {codigo}; estado={estado}"


# ---------------------------------------------------------------------------
# Grupo
# ---------------------------------------------------------------------------


def ejecutar(tabla: Tabla) -> None:
    """Filas U01..U04 con el puente real y un ESP32 virtual SIMULADO. Si ya hay un dispositivo, se omiten."""
    _ESTADO["prueba_id"] = None
    if asyncio.run(conectado_a()):
        for id_, descripcion, requisitos in FILAS:
            tabla.omitir(id_, descripcion, requisitos, MOTIVO_OMITIDA)
        return

    puente = _PuenteEnHilo(Esp32Virtual(), ws_url())
    puente.iniciar()
    try:
        comprobar(tabla, "U01", FILAS[0][1], FILAS[0][2], lambda: asyncio.run(_u01()))
        comprobar(tabla, "U02", FILAS[1][1], FILAS[1][2], lambda: asyncio.run(_u02()))
        comprobar(tabla, "U03", FILAS[2][1], FILAS[2][2], lambda: asyncio.run(_u03()))
        comprobar(tabla, "U04", FILAS[3][1], FILAS[3][2], lambda: asyncio.run(_u04()))
    finally:
        # Limpieza: detener la prueba si quedó activa, parar el puente y esperar a la desconexión.
        try:
            asyncio.run(detener_prueba(_ESTADO.get("prueba_id")))
        finally:
            _ESTADO["prueba_id"] = None
            puente.parar()
            asyncio.run(esperar_a(_no_conectado, 10))

