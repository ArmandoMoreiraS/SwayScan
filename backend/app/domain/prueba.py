"""Seguimiento de una prueba en curso (plan 002 §3.1, §3.2 y §3.4).

Puro: no hay I/O ni relojes. Los tiempos de recepción entran por parámetro.
Las muestras no se guardan aquí: solo se cuentan y se mide la frecuencia.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

CALIBRACION_SIMULADA = "SIMULADO"
CALIBRACION_AUSENTE = "sin_calibracion"


def calibracion_para(origen: str) -> str:
    """Calibración que se registra para una prueba según el origen del dispositivo.

    La 003 la sustituirá por la calibración vigente; en la 002 solo distingue simulado y real.
    """
    if origen == "simulado":
        return CALIBRACION_SIMULADA
    return CALIBRACION_AUSENTE


class EstadoPrueba(StrEnum):
    ACTIVA = "activa"
    COMPLETADA = "completada"
    DETENIDA = "detenida"
    INTERRUMPIDA = "interrumpida"
    FALLIDA = "fallida"


@dataclass
class Contadores:
    """Contadores de recepción de una prueba (objeto `contadores` de §3.2)."""

    recibidas: int = 0
    validas: int = 0
    invalidas: int = 0
    fuera_de_orden: int = 0
    duplicadas: int = 0
    perdidas: int = 0

    @property
    def descartadas(self) -> int:
        return self.invalidas + self.fuera_de_orden + self.duplicadas

    def a_dict(self, frecuencia_hz: float | None) -> dict:
        return {
            "recibidas": self.recibidas,
            "validas": self.validas,
            "descartadas": self.descartadas,
            "invalidas": self.invalidas,
            "fuera_de_orden": self.fuera_de_orden,
            "duplicadas": self.duplicadas,
            "perdidas": self.perdidas,
            "frecuencia_hz": None if frecuencia_hz is None else round(frecuencia_hz, 2),
        }


class SeguimientoPrueba:
    """Lleva la secuencia y los contadores de una prueba mientras está activa."""

    def __init__(
        self,
        id: str,
        condicion: int,
        duracion_s: float,
        inicio: datetime,
        origen: str,
        calibracion: str,
        firmware: str,
        contrato: str,
        calibracion_id: str | None = None,
        cero_id: str | None = None,
        cero_usado: str | None = None,
    ):
        self.id = id
        self.condicion = condicion
        self.duracion_s = duracion_s
        self.inicio = inicio
        self.origen = origen
        self.calibracion = calibracion
        self.firmware = firmware
        self.contrato = contrato
        # Ids de la calibración y del cero usados (plan 003 §3.4); `None` en la 002 o sin contexto
        self.calibracion_id = calibracion_id
        self.cero_id = cero_id
        self.cero_usado = cero_usado
        self.contadores = Contadores()
        self._ultimo_seq: int | None = None
        self._t_primera: float | None = None
        self._t_ultima: float | None = None

    def registrar_valida(self, seq: int, t_recepcion: float) -> str:
        """Registra una muestra estructuralmente válida según su `seq`.

        Devuelve `"valida"`, `"duplicada"` o `"fuera_de_orden"`. Solo las aceptadas
        cuentan como `validas` y fijan la frecuencia medida.
        """
        self.contadores.recibidas += 1

        if self._ultimo_seq is None:
            # Primera aceptada: si no empieza en 0, las muestras anteriores se dan por perdidas.
            if seq > 0:
                self.contadores.perdidas += seq
        elif seq == self._ultimo_seq:
            self.contadores.duplicadas += 1
            return "duplicada"
        elif seq < self._ultimo_seq:
            self.contadores.fuera_de_orden += 1
            return "fuera_de_orden"
        elif seq > self._ultimo_seq + 1:
            self.contadores.perdidas += seq - self._ultimo_seq - 1

        self._ultimo_seq = seq
        self.contadores.validas += 1
        if self._t_primera is None:
            self._t_primera = t_recepcion
        self._t_ultima = t_recepcion
        return "valida"

    def registrar_invalida(self) -> None:
        self.contadores.recibidas += 1
        self.contadores.invalidas += 1

    def frecuencia_hz(self) -> float | None:
        """`(validas-1) / (t_ultima - t_primera)`; `None` con menos de 2 válidas o sin intervalo."""
        if self.contadores.validas < 2:
            return None
        intervalo = self._t_ultima - self._t_primera
        if intervalo <= 0:
            return None
        return (self.contadores.validas - 1) / intervalo

    def a_dict(self, estado: EstadoPrueba, fin: datetime | None) -> dict:
        """Objeto `prueba` de §3.2 con los contadores en vivo."""
        return {
            "id": self.id,
            "condicion": self.condicion,
            "duracion_s": self.duracion_s,
            "estado": estado.value,
            "inicio": self.inicio.isoformat(),
            "fin": fin.isoformat() if fin is not None else None,
            "origen": self.origen,
            "calibracion": self.calibracion,
            "firmware": self.firmware,
            "contrato_dispositivo": self.contrato,
            "contadores": self.contadores.a_dict(self.frecuencia_hz()),
            "calibracion_id": self.calibracion_id,
            "cero_id": self.cero_id,
            "cero_usado": self.cero_usado,
        }
