"""Dobles de prueba para `ServicioPruebas` (plan 002 §3.4, tareas T08 y T10).

- `RepoMemoria` implementa `RepoPruebas` en memoria (sin PostgreSQL).
- `ConexionFalsa` implementa `ConexionDispositivo` y, si se le asigna un servicio, contesta
  a los comandos como lo haría el dispositivo (`auto` decide la respuesta).
"""

import json
import uuid
from datetime import UTC, datetime

from app.domain.mensajes_dispositivo import Presentacion


class RepoMemoria:
    """Repositorio de pruebas en memoria. `falla_crear`/`falla_cerrar` simulan PostgreSQL caído."""

    def __init__(self):
        self.registros: dict[str, dict] = {}
        self.falla_crear = False
        self.falla_cerrar = False

    def crear(
        self,
        condicion: int,
        duracion_s: float,
        origen: str,
        calibracion: str,
        firmware: str,
        contrato: str,
    ) -> tuple[str, datetime]:
        if self.falla_crear:
            raise RuntimeError("pg caida")
        id_prueba = str(uuid.uuid4())
        inicio = datetime.now(UTC)
        self.registros[id_prueba] = {
            "condicion": condicion,
            "duracion_s": duracion_s,
            "estado": "activa",
            "inicio": inicio,
            "fin": None,
            "origen": origen,
            "calibracion": calibracion,
            "firmware": firmware,
            "contrato": contrato,
            "contadores": None,
            "frecuencia_hz": None,
        }
        return id_prueba, inicio

    def cerrar(self, prueba_id, estado, fin, contadores, frecuencia_hz) -> None:
        if self.falla_cerrar:
            raise RuntimeError("pg caida")
        registro = self.registros[prueba_id]
        if registro["estado"] != "activa":
            return
        registro.update(
            estado=estado,
            fin=fin,
            contadores=contadores.a_dict(frecuencia_hz),
            frecuencia_hz=frecuencia_hz,
        )

    def cerrar_huerfanas(self) -> int:
        afectadas = 0
        for registro in self.registros.values():
            if registro["estado"] == "activa":
                registro["estado"] = "interrumpida"
                registro["fin"] = datetime.now(UTC)
                afectadas += 1
        return afectadas


class ConexionFalsa:
    """Conexión WebSocket de mentira que guarda lo enviado.

    Si `servicio` está definido y `auto` no es None, responde a cada comando llamando a
    `servicio.procesar_mensaje` (como haría el dispositivo). `auto` puede ser `"aceptado"`,
    `"rechazado"` (con `motivo`) o `None` (no responde). El `tarar` responde `tara_resultado`
    (por defecto `"terminado"`); si es `"terminado"` y `tara_con_vacio`, añade el vacío crudo
    y las `lecturas` pedidas (`msg.get("lecturas", 1)`).
    """

    def __init__(self, auto: str | None = "aceptado"):
        self.enviados: list[dict] = []
        self.cerrada: tuple | None = None
        self.servicio = None
        self.auto = auto
        self.tara_resultado: str = "terminado"
        self.tara_con_vacio: bool = True

    async def enviar_json(self, msg: dict) -> None:
        self.enviados.append(msg)
        if self.servicio is not None and self.auto is not None:
            if msg["tipo"] == "tarar":
                respuesta = {
                    "tipo": "respuesta",
                    "id": msg["id"],
                    "resultado": self.tara_resultado,
                }
                if self.tara_resultado == "terminado" and self.tara_con_vacio:
                    respuesta["vacio_crudo"] = {
                        "C1": 120000.4,
                        "C2": -84999.6,
                        "C3": 40000.2,
                        "C4": -15000.1,
                    }
                    respuesta["lecturas"] = msg.get("lecturas", 1)
            else:
                respuesta = {"tipo": "respuesta", "id": msg["id"], "resultado": self.auto}
                if self.auto == "rechazado":
                    respuesta["motivo"] = "x"
            self.servicio.procesar_mensaje(json.dumps(respuesta))

    async def cerrar(self, codigo: int, motivo: str) -> None:
        self.cerrada = (codigo, motivo)


def presentacion(origen: str = "simulado", contrato: str = "1.0") -> Presentacion:
    """Presentación de un dispositivo de prueba (firmware simulado, sin calibración)."""
    return Presentacion(
        contrato=contrato,
        firmware="simulador-0.1",
        origen=origen,
    )


def muestra_json(prueba_id: str, seq: int, t_ms: int = 0, origen: str = "simulado") -> str:
    """Trama `muestra` del contrato v1.0 con enteros crudos constantes en las 4 celdas."""
    return json.dumps(
        {
            "tipo": "muestra",
            "prueba_id": prueba_id,
            "seq": seq,
            "t_ms": t_ms,
            "origen": origen,
            "celdas_crudo": {"C1": 1000, "C2": -1000, "C3": 2000, "C4": -2000},
        }
    )
