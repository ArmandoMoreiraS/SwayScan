"""Mensajes del contrato ESP32 <-> backend v1.0 (plan 002 §3.1 y §3.4).

Todo es puro: no hay I/O ni relojes. Las funciones `parsear_*` y `validar_muestra` devuelven
el objeto validado o un `str` con el motivo del rechazo (p. ej. `"campo_ausente:seq"`).
No se validan rangos físicos de los pesos: solo que sean números finitos.
"""

import json
import math
import re
import uuid
from dataclasses import dataclass

CONTRATO_VERSION = "1.0"
CELDAS = ("C1", "C2", "C3", "C4")
ORIGENES = ("real", "simulado")

_PATRON_VERSION = re.compile(r"[0-9]+\.[0-9]+")


@dataclass(frozen=True)
class Presentacion:
    """Primer mensaje del dispositivo: identifica firmware, origen y calibración."""

    contrato: str
    firmware: str
    origen: str
    calibracion: str


@dataclass(frozen=True)
class MuestraDisp:
    """Una muestra de las 4 celdas, ya validada y asociada a una prueba."""

    prueba_id: str
    seq: int
    t_ms: int
    celdas_kg: dict[str, float]


@dataclass(frozen=True)
class Respuesta:
    """Confirmación del dispositivo a un comando (`id` = el del comando)."""

    id: str
    resultado: str
    motivo: str | None


def decodificar(texto: str) -> dict | None:
    """Devuelve el objeto JSON si es un objeto con `tipo` str; si no, `None`."""
    try:
        objeto = json.loads(texto)  # acepta NaN/Infinity, que la validación posterior rechaza
    except ValueError:
        return None
    if not isinstance(objeto, dict) or not isinstance(objeto.get("tipo"), str):
        return None
    return objeto


def contrato_compatible(version: str) -> bool:
    """Compatible si la versión es `"MAYOR.MENOR"` con MAYOR == 1; formato inválido -> False."""
    if not isinstance(version, str) or not _PATRON_VERSION.fullmatch(version):
        return False
    return int(version.split(".")[0]) == 1


def _es_entero(valor) -> bool:
    """Entero de Python que no es bool (`True` no cuenta como entero)."""
    return isinstance(valor, int) and not isinstance(valor, bool)


def _texto_no_vacio(msg: dict, campo: str) -> str | None:
    """Devuelve un motivo de rechazo si `campo` falta o no es un str no vacío."""
    if campo not in msg:
        return f"campo_ausente:{campo}"
    if not isinstance(msg[campo], str) or not msg[campo]:
        return f"campo_invalido:{campo}"
    return None


def parsear_presentacion(msg: dict) -> Presentacion | str:
    """Valida la presentación. La compatibilidad de versión se comprueba aparte con
    `contrato_compatible` (cierre 4001); aquí solo se exige el formato `"N.M"` (cierre 4003)."""
    for campo in ("contrato", "firmware", "origen", "calibracion"):
        motivo = _texto_no_vacio(msg, campo)
        if motivo:
            return motivo
    if not _PATRON_VERSION.fullmatch(msg["contrato"]):
        return "campo_invalido:contrato"
    if msg["origen"] not in ORIGENES:
        return "campo_invalido:origen"
    return Presentacion(
        contrato=msg["contrato"],
        firmware=msg["firmware"],
        origen=msg["origen"],
        calibracion=msg["calibracion"],
    )


def validar_muestra(msg: dict, origen_declarado: str) -> MuestraDisp | str:
    """Valida una muestra frente a la presentación (`origen_declarado`)."""
    for campo in ("prueba_id", "seq", "t_ms", "celdas_kg", "origen"):
        if campo not in msg:
            return f"campo_ausente:{campo}"

    seq = msg["seq"]
    if not _es_entero(seq) or seq < 0:
        return "campo_invalido:seq"

    t_ms = msg["t_ms"]
    if not _es_entero(t_ms) or t_ms < 0:
        return "campo_invalido:t_ms"

    prueba_id = msg["prueba_id"]
    if not isinstance(prueba_id, str):
        return "campo_invalido:prueba_id"
    try:
        uuid.UUID(prueba_id)
    except ValueError:
        return "campo_invalido:prueba_id"

    celdas = msg["celdas_kg"]
    if not isinstance(celdas, dict) or set(celdas) != set(CELDAS):
        return "campo_invalido:celdas_kg"
    for valor in celdas.values():
        if isinstance(valor, bool) or not isinstance(valor, (int, float)):
            return "campo_invalido:celdas_kg"
        if not math.isfinite(valor):
            return "campo_invalido:celdas_kg"

    if msg["origen"] not in ORIGENES or msg["origen"] != origen_declarado:
        return "campo_invalido:origen"

    return MuestraDisp(
        prueba_id=prueba_id,
        seq=seq,
        t_ms=t_ms,
        celdas_kg={c: float(celdas[c]) for c in CELDAS},
    )


def parsear_respuesta(msg: dict) -> Respuesta | str:
    """Valida una respuesta a un comando. `resultado` se pasa tal cual: el servicio trata
    cualquier valor distinto de los esperados como `rechazado`."""
    motivo_id = _texto_no_vacio(msg, "id")
    if motivo_id:
        return motivo_id
    motivo_resultado = _texto_no_vacio(msg, "resultado")
    if motivo_resultado:
        return motivo_resultado
    motivo = msg.get("motivo")
    if motivo is not None and not isinstance(motivo, str):
        return "campo_invalido:motivo"
    return Respuesta(id=msg["id"], resultado=msg["resultado"], motivo=motivo)


def comando(tipo: str, id: str, prueba_id: str | None = None) -> dict:
    """Construye un comando backend -> dispositivo. `prueba_id` solo va en `iniciar`/`detener`."""
    mensaje = {"tipo": tipo, "id": id}
    if prueba_id is not None:
        mensaje["prueba_id"] = prueba_id
    return mensaje
