"""Mensajes del contrato ESP32 <-> backend v1.0 (plan 002 §3.1, §3.4 y §7, enmienda D-009).

Todo es puro: no hay I/O ni relojes. Las funciones `parsear_*` y `validar_muestra` devuelven
el objeto validado o un `str` con el motivo del rechazo (p. ej. `"campo_ausente:seq"`).
Las celdas llegan como lecturas crudas del HX711: enteros de 24 bits con signo. No se
validan rangos físicos ni se aplica tara ni factor de calibración.
"""

import json
import math
import re
import uuid
from dataclasses import dataclass

CONTRATO_VERSION = "1.0"
CELDAS = ("C1", "C2", "C3", "C4")
ORIGENES = ("real", "simulado")
CRUDO_MIN = -8_388_608
CRUDO_MAX = 8_388_607

_PATRON_VERSION = re.compile(r"[0-9]+\.[0-9]+")


@dataclass(frozen=True)
class Presentacion:
    """Primer mensaje del dispositivo: identifica firmware y origen (sin calibración)."""

    contrato: str
    firmware: str
    origen: str


@dataclass(frozen=True)
class MuestraDisp:
    """Una muestra de las 4 celdas en crudo, ya validada y asociada a una prueba."""

    prueba_id: str
    seq: int
    t_ms: int
    celdas_crudo: dict[str, int]


@dataclass(frozen=True)
class Respuesta:
    """Confirmación del dispositivo a un comando (`id` = el del comando).

    `vacio_crudo` y `lecturas` solo se leen en la respuesta `terminado` de `tarar`.
    """

    id: str
    resultado: str
    motivo: str | None = None
    vacio_crudo: dict[str, float] | None = None
    lecturas: int | None = None


def es_crudo_24(valor) -> bool:
    """Entero de 24 bits con signo. `type(...) is int` excluye `bool` y `float` (p. ej. `1.0`)."""
    return type(valor) is int and CRUDO_MIN <= valor <= CRUDO_MAX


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
    `contrato_compatible` (cierre 4001); aquí solo se exige el formato `"N.M"` (cierre 4003).
    Un campo `calibracion` que envíe el dispositivo se ignora."""
    for campo in ("contrato", "firmware", "origen"):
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
    )


def validar_muestra(msg: dict, origen_declarado: str) -> MuestraDisp | str:
    """Valida una muestra frente a la presentación (`origen_declarado`).
    Solo acepta enteros de 24 bits; no se validan rangos físicos."""
    for campo in ("prueba_id", "seq", "t_ms", "celdas_crudo", "origen"):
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

    celdas = msg["celdas_crudo"]
    if not isinstance(celdas, dict) or set(celdas) != set(CELDAS):
        return "campo_invalido:celdas_crudo"
    for valor in celdas.values():
        if not es_crudo_24(valor):
            return "campo_invalido:celdas_crudo"

    if msg["origen"] not in ORIGENES or msg["origen"] != origen_declarado:
        return "campo_invalido:origen"

    return MuestraDisp(
        prueba_id=prueba_id,
        seq=seq,
        t_ms=t_ms,
        celdas_crudo={c: celdas[c] for c in CELDAS},
    )


def _vacio_crudo(valor) -> dict[str, float] | None:
    """Vacío de `tarar`: objeto exacto `C1..C4`, cada valor número finito (no bool) dentro del
    rango de 24 bits. Devuelve `None` si algo no cuadra."""
    if not isinstance(valor, dict) or set(valor) != set(CELDAS):
        return None
    resultado = {}
    for celda in CELDAS:
        v = valor[celda]
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        if not math.isfinite(v) or not CRUDO_MIN <= v <= CRUDO_MAX:
            return None
        resultado[celda] = float(v)
    return resultado


def _lecturas(valor) -> int | None:
    """Número de lecturas del vacío: entero (no bool) >= 1. `None` si es inválido."""
    if type(valor) is int and valor >= 1:
        return valor
    return None


def parsear_respuesta(msg: dict) -> Respuesta | str:
    """Valida una respuesta a un comando. `resultado` se pasa tal cual: el servicio trata
    cualquier valor distinto de los esperados como `rechazado`. `vacio_crudo` y `lecturas`
    solo se leen si `resultado == "terminado"`; si faltan o son inválidos quedan en `None`."""
    motivo_id = _texto_no_vacio(msg, "id")
    if motivo_id:
        return motivo_id
    motivo_resultado = _texto_no_vacio(msg, "resultado")
    if motivo_resultado:
        return motivo_resultado
    motivo = msg.get("motivo")
    if motivo is not None and not isinstance(motivo, str):
        return "campo_invalido:motivo"

    vacio = None
    lecturas = None
    if msg["resultado"] == "terminado":
        vacio = _vacio_crudo(msg.get("vacio_crudo"))
        lecturas = _lecturas(msg.get("lecturas"))
    return Respuesta(
        id=msg["id"],
        resultado=msg["resultado"],
        motivo=motivo,
        vacio_crudo=vacio,
        lecturas=lecturas,
    )


def comando(tipo: str, id: str, prueba_id: str | None = None, lecturas: int | None = None) -> dict:
    """Construye un comando backend -> dispositivo. `prueba_id` solo va en `iniciar`/`detener`;
    `lecturas` (número de lecturas del vacío) solo va en `tarar` cuando se indica."""
    mensaje = {"tipo": tipo, "id": id}
    if prueba_id is not None:
        mensaje["prueba_id"] = prueba_id
    if lecturas is not None:
        mensaje["lecturas"] = lecturas
    return mensaje
