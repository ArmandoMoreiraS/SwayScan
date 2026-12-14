"""Mensajes del stream `/ws/stream` hacia el frontend (spec 005, plan §3.1 y §3.2).

Puro: sin I/O, sin relojes y sin importar FastAPI ni `app.acquisition`. Solo usa la conversión
de la spec 003 (`app.analysis.conversion`) y la geometría de celdas. No modifica los diccionarios
que recibe. Contrato: `docs/contratos/ws-stream-v1.md`.
"""

from collections.abc import Mapping

from app.analysis.conversion import Modelo, convertir_muestra, saturadas
from app.analysis.geometria import CELDAS

# Versión del contrato `ws-stream` (MAYOR.MENOR, ver docs/contratos/ws-stream-v1.md, sección 7).
CONTRATO_STREAM = "1.0"


def mensaje_dispositivo(conectado: bool, origen: str | None, firmware: str | None) -> dict:
    """Mensaje `dispositivo`: estado de la conexión con el ESP32."""
    return {
        "tipo": "dispositivo",
        "conectado": conectado,
        "origen": origen,
        "firmware": firmware,
    }


def mensaje_prueba_iniciada(prueba: dict, conversion: str) -> dict:
    """Mensaje `prueba_iniciada`. `prueba` es `SeguimientoPrueba.a_dict` de la prueba activa."""
    return {
        "tipo": "prueba_iniciada",
        "prueba_id": prueba["id"],
        "condicion": prueba["condicion"],
        "duracion_s": prueba["duracion_s"],
        "inicio": prueba["inicio"],
        "origen": prueba["origen"],
        "calibracion": prueba["calibracion"],
        "conversion": conversion,
    }


def mensaje_prueba_terminada(prueba: dict) -> dict:
    """Mensaje `prueba_terminada`. `prueba` es `a_dict` de la prueba ya cerrada."""
    return {
        "tipo": "prueba_terminada",
        "prueba_id": prueba["id"],
        "estado": prueba["estado"],
        "fin": prueba["fin"],
        "contadores": prueba["contadores"],
    }


def mensaje_estado(dispositivo: dict, prueba_iniciada: dict | None) -> dict:
    """Mensaje `estado` que recibe cada cliente nuevo, como primer mensaje.

    `prueba_iniciada` es el mensaje ya construido; en `estado` se le quita el campo `tipo`.
    """
    prueba = None
    if prueba_iniciada is not None:
        prueba = {clave: valor for clave, valor in prueba_iniciada.items() if clave != "tipo"}
    return {
        "tipo": "estado",
        "contrato": CONTRATO_STREAM,
        "dispositivo": dispositivo,
        "prueba": prueba,
    }


class ConversionPrueba:
    """Convierte las muestras crudas de una prueba en mensajes `muestra`.

    Si hay modelo y cero, la conversión es `calibrada` (kg y COP). Si no, es `sin_calibracion`:
    no se inventa peso ni COP, solo se informan los crudos y, si hubo tara, el neto respecto al
    último vacío conocido.
    """

    def __init__(
        self,
        prueba_id: str,
        origen: str,
        modelo: Modelo | None,
        cero: dict[str, float] | None,
        ultimo_vacio: dict[str, float] | None,
    ):
        self.prueba_id = prueba_id
        self.origen = origen
        self._modelo = modelo
        self._cero = cero
        self._ultimo_vacio = ultimo_vacio
        self._t0: int | None = None

    @property
    def tipo(self) -> str:
        """`calibrada` si hay modelo y cero; si no, `sin_calibracion`."""
        if self._modelo is not None and self._cero is not None:
            return "calibrada"
        return "sin_calibracion"

    def muestra(self, seq: int, t_ms: int, celdas: Mapping[str, int]) -> dict:
        """Mensaje `muestra`. La primera llamada fija el instante `t0` de la prueba."""
        if self._t0 is None:
            self._t0 = t_ms
        t_s = round((t_ms - self._t0) / 1000, 3)
        base = {
            "tipo": "muestra",
            "prueba_id": self.prueba_id,
            "seq": seq,
            "t_ms": t_ms,
            "t_s": t_s,
            "origen": self.origen,
            "conversion": self.tipo,
        }

        if self.tipo == "calibrada":
            r = convertir_muestra(celdas, self._cero, self._modelo)
            cop_estado = "ok" if r.cop_x_mm is not None else "carga_insuficiente"
            return {
                **base,
                "peso_kg": r.peso_kg,
                "cop_x_mm": r.cop_x_mm,
                "cop_y_mm": r.cop_y_mm,
                "cop_estado": cop_estado,
                "saturada": r.saturada,
                "celdas_saturadas": list(r.celdas_saturadas),
                "crudo": None,
                "neto": None,
            }

        sat = saturadas(celdas)
        crudo = {c: int(celdas[c]) for c in CELDAS}
        neto = None
        if self._ultimo_vacio is not None:
            neto = {c: round(celdas[c] - self._ultimo_vacio[c], 1) for c in CELDAS}
        return {
            **base,
            "peso_kg": None,
            "cop_x_mm": None,
            "cop_y_mm": None,
            "cop_estado": "sin_calibracion",
            "saturada": bool(sat),
            "celdas_saturadas": list(sat),
            "crudo": crudo,
            "neto": neto,
        }
