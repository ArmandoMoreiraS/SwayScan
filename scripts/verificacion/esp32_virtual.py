"""ESP32 virtual para la verificación del puente USB (spec 004, plan §3.4, tarea T15).

Todo lo que produce es **SIMULADO**; no representa la plataforma. Cumple el protocolo `Serie` de
`scripts/puente_usb.py` (`readline`, `write`, `close`) sin hardware: el puente lo usa en lugar del puerto
serie real, y `tests/test_esp32_virtual.py` y `tests/test_puente_integracion.py` lo usan para probar el puente.

Protocolo (transporte USB 1.0, `docs/contratos/transporte-usb-v1.md`): líneas `\\n`, JSON del contrato
ESP32↔backend 1.0 y comentarios `#`. No importa `serial` ni `websockets`.
"""

import json
import queue
import threading
import time

# Línea de arranque (SIMULADA): el puente espera `# SwayScan` tras abrir el puerto.
FIRMWARE_SIMULADO = "swayscan-fw-0.2-usb"
CONTRATO_SIMULADO = "1.0"
LINEA_ARRANQUE = f"# SwayScan {FIRMWARE_SIMULADO} (contrato {CONTRATO_SIMULADO}) SIMULADO"

# Longitud máxima de una línea recibida (plan §3.1 y transporte USB 1.0).
LIMITE_LINEA = 511

# Valores SIMULADOS de las celdas (cuentas crudas inventadas, enteros de 24 bits) y de la tara.
CELDAS_SIMULADAS = {"C1": 330000, "C2": -289750, "C3": 265000, "C4": -209750}
VACIO_SIMULADO = {"C1": 120000.4, "C2": -84999.6, "C3": 40000.2, "C4": -15000.1}
LECTURAS_SIMULADAS = 30

# Espera de lectura de `readline` (el puente la trata como "sin datos" si vence).
ESPERA_LECTURA_S = 0.05


class Esp32Virtual:
    """ESP32 SIMULADO que habla el protocolo USB del firmware. Todo lo que emite es SIMULADO."""

    def __init__(self, intervalo_s: float = 0.1, retardo_tara_s: float = 0.3, origen: str = "simulado"):
        self.intervalo_s = intervalo_s
        self.retardo_tara_s = retardo_tara_s
        self.origen = origen
        # Lo que el ESP32 virtual ha recibido del puente (líneas completas, sin `\r\n`).
        self.lineas_recibidas: list[str] = []
        self._salida: queue.Queue[bytes] = queue.Queue()
        self._bloqueo = threading.Lock()
        self._buffer = bytearray()
        self._descartando = False  # línea demasiado larga en curso: se descarta hasta el `\n`
        self._caido = False
        self._cerrado = False
        self._prueba_id: str | None = None
        self._parar_muestras: threading.Event | None = None
        self._temporizadores: list[threading.Timer] = []
        self._tareas_tara: list[object] = []  # tokens de las taras pendientes (se anulan al presentar)
        self._encolar_linea(LINEA_ARRANQUE)

    # --- protocolo Serie -------------------------------------------------------------------

    def readline(self) -> bytes:
        """Devuelve la siguiente línea emitida, o `b""` si en 0.05 s no hay ninguna."""
        if self._caido:
            raise OSError("simulado: cable desenchufado")
        try:
            return self._salida.get(timeout=ESPERA_LECTURA_S)
        except queue.Empty:
            return b""

    def write(self, datos: bytes) -> int:
        """Acumula bytes del puente y procesa cada línea completa."""
        if self._caido:
            raise OSError("simulado: cable desenchufado")
        with self._bloqueo:
            self._buffer.extend(datos)
            while True:
                posicion = self._buffer.find(b"\n")
                if posicion < 0:
                    if len(self._buffer) > LIMITE_LINEA:
                        # Línea sin fin: se descarta y se avisa al terminar con `\n`.
                        self._buffer.clear()
                        self._descartando = True
                    break
                linea = bytes(self._buffer[:posicion])
                del self._buffer[: posicion + 1]
                if self._descartando:
                    self._descartando = False
                    self._encolar_comentario("línea demasiado larga")
                    continue
                self._procesar(linea)
        return len(datos)

    def close(self) -> None:
        """Detiene el hilo de muestras y las taras pendientes."""
        with self._bloqueo:
            self._cerrado = True
            self._detener_todo()

    # --- control de la simulación ----------------------------------------------------------

    def caer(self) -> None:
        """Simula el cable desenchufado: `readline` y `write` lanzan `OSError` desde ahora."""
        with self._bloqueo:
            self._caido = True
            self._detener_todo()

    def reiniciar(self) -> None:
        """Simula el reinicio del ESP32: sin prueba activa y con la línea de arranque de nuevo."""
        with self._bloqueo:
            self._detener_todo()
            self._buffer.clear()
            self._descartando = False
            self._encolar_linea(LINEA_ARRANQUE)

    # --- despacho de mensajes (llamado con `_bloqueo` tomado) ------------------------------

    def _procesar(self, linea: bytes) -> None:
        texto = linea.rstrip(b"\r")
        if not texto.strip():
            return
        if len(texto) > LIMITE_LINEA:
            self._encolar_comentario("línea demasiado larga")
            return
        cadena = texto.decode("utf-8", errors="replace")
        self.lineas_recibidas.append(cadena)
        try:
            mensaje = json.loads(cadena)
        except ValueError:
            self._encolar_comentario("línea ignorada")
            return
        if not isinstance(mensaje, dict) or "tipo" not in mensaje:
            self._encolar_comentario("línea ignorada")
            return
        tipo = mensaje["tipo"]
        if tipo == "presentar":
            self._detener_todo()
            self._encolar_json(self._presentacion())
        elif tipo == "tarar":
            self._tarar(mensaje)
        elif tipo == "iniciar":
            self._iniciar(mensaje)
        elif tipo == "detener":
            self._detener_prueba()
            self._encolar_json(self._respuesta(mensaje, "aceptado"))
        else:
            self._encolar_comentario("línea ignorada")

    def _tarar(self, mensaje: dict) -> None:
        if self._prueba_id is not None:
            self._encolar_json(self._respuesta(mensaje, "rechazado", motivo="prueba_activa"))
            return
        token = object()
        self._tareas_tara.append(token)
        temporizador = threading.Timer(self.retardo_tara_s, self._terminar_tara, args=(mensaje, token))
        temporizador.daemon = True
        self._temporizadores.append(temporizador)
        temporizador.start()

    def _terminar_tara(self, mensaje: dict, token: object) -> None:
        """Llamado por el temporizador: emite el `terminado` si la tara no se anuló entretanto."""
        with self._bloqueo:
            if self._cerrado or token not in self._tareas_tara:
                return
            self._tareas_tara.remove(token)
            respuesta = self._respuesta(
                mensaje,
                "terminado",
                vacio_crudo=dict(VACIO_SIMULADO),
                lecturas=LECTURAS_SIMULADAS,
            )
            self._encolar_json(respuesta)

    def _iniciar(self, mensaje: dict) -> None:
        if self._prueba_id is not None:
            self._encolar_json(self._respuesta(mensaje, "rechazado", motivo="prueba_activa"))
            return
        self._prueba_id = mensaje.get("prueba_id")
        self._encolar_json(self._respuesta(mensaje, "aceptado"))
        parar = threading.Event()
        self._parar_muestras = parar
        hilo = threading.Thread(target=self._bucle_muestras, args=(self._prueba_id, parar), daemon=True)
        hilo.start()

    def _detener_prueba(self) -> None:
        """Para el hilo de muestras y olvida la prueba activa."""
        if self._parar_muestras is not None:
            self._parar_muestras.set()
            self._parar_muestras = None
        self._prueba_id = None

    def _detener_todo(self) -> None:
        """Detiene prueba, taras pendientes y temporizadores."""
        self._detener_prueba()
        for temporizador in self._temporizadores:
            temporizador.cancel()
        self._temporizadores.clear()
        self._tareas_tara.clear()

    def _bucle_muestras(self, prueba_id: str | None, parar: threading.Event) -> None:
        """Emite `muestra` SIMULADAS con `seq` consecutivo a `intervalo_s`, hasta que se pare."""
        inicio = time.monotonic()
        siguiente = inicio
        seq = 0
        while not parar.is_set():
            with self._bloqueo:
                # La comprobación va bajo el bloqueo: tras `detener` no sale ninguna muestra más.
                if parar.is_set():
                    break
                celdas = {celda: valor + (seq % 5) for celda, valor in CELDAS_SIMULADAS.items()}
                self._encolar_json(
                    {
                        "tipo": "muestra",
                        "prueba_id": prueba_id,
                        "seq": seq,
                        "t_ms": int((time.monotonic() - inicio) * 1000),
                        "celdas_crudo": celdas,
                        "origen": self.origen,
                    }
                )
            seq += 1
            siguiente += self.intervalo_s
            espera = siguiente - time.monotonic()
            if espera > 0:
                parar.wait(espera)
            else:
                siguiente = time.monotonic()

    # --- construcción de mensajes ----------------------------------------------------------

    def _presentacion(self) -> dict:
        return {
            "tipo": "presentacion",
            "contrato": CONTRATO_SIMULADO,
            "firmware": FIRMWARE_SIMULADO,
            "origen": self.origen,
        }

    @staticmethod
    def _respuesta(mensaje: dict, resultado: str, **extra) -> dict:
        respuesta = {"tipo": "respuesta", "resultado": resultado, **extra}
        if "id" in mensaje:
            respuesta["id"] = mensaje["id"]
        return respuesta

    def _encolar_json(self, mensaje: dict) -> None:
        self._encolar_linea(json.dumps(mensaje, separators=(",", ":")))

    def _encolar_comentario(self, texto: str) -> None:
        self._encolar_linea(f"# {texto}")

    def _encolar_linea(self, texto: str) -> None:
        self._salida.put((texto + "\n").encode("utf-8"))
