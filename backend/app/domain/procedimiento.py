"""Máquina de pasos del procedimiento de calibración y de la validación rápida (spec 003, plan §3.4).

Puro: sin I/O ni relojes. Los pasos se construyen desde la geometría de `app.analysis.geometria`.
Cada posición de la malla da tres pasos: `vacio_ant`, `carga` y `vacio_post` (RF-10).
Los pasos de persona (RF-13) usan la posición interna `"P"` y pesa `None`.
"""

from dataclasses import dataclass

from app.analysis.geometria import (
    POSICIONES_AJUSTE,
    POSICIONES_RAPIDA,
    POSICIONES_VALIDACION,
    Posicion,
)

# Posición interna de los pasos de persona (`reiniciar_posicion(None)` equivale a esta).
POSICION_PERSONA = "P"
TIPOS_PASO = ("vacio_ant", "carga", "vacio_post")


@dataclass(frozen=True)
class Paso:
    """Paso del procedimiento: una indicación a la persona y la captura que la completa."""

    id: str  # p. ej. "A1:carga"
    tipo: str  # vacio_ant | carga | vacio_post
    grupo: str  # ajuste | validacion | persona
    posicion: str | None  # id de la posición de la malla; "P" para la persona
    pesa: str | None  # "20lb" | "10lb" en las cargas; None en vacíos y persona


def _pasos_de_posicion(pos: Posicion) -> list[Paso]:
    """Los tres pasos (vacío, carga, vacío) de una posición de la malla."""
    return [
        Paso(
            id=f"{pos.id}:{tipo}",
            tipo=tipo,
            grupo=pos.grupo,
            posicion=pos.id,
            pesa=pos.pesa if tipo == "carga" else None,
        )
        for tipo in TIPOS_PASO
    ]


def _pasos_persona() -> list[Paso]:
    """Los tres pasos de la validación con persona (vacío, persona de pie, vacío)."""
    return [
        Paso(id=f"P:{tipo}", tipo=tipo, grupo="persona", posicion=POSICION_PERSONA, pesa=None)
        for tipo in TIPOS_PASO
    ]


def pasos_calibracion() -> list[Paso]:
    """Los 45 pasos de la calibración: malla de ajuste A1..A9, validación V1..V5 y persona."""
    pasos: list[Paso] = []
    for pos in POSICIONES_AJUSTE:
        pasos += _pasos_de_posicion(pos)
    for pos in POSICIONES_VALIDACION:
        pasos += _pasos_de_posicion(pos)
    pasos += _pasos_persona()
    return pasos


def pasos_validacion_rapida() -> list[Paso]:
    """Los 9 pasos de la validación rápida: centro y diagonal C2–C4 (D-010), con pesa de 20 lb."""
    por_id = {pos.id: pos for pos in POSICIONES_AJUSTE}
    pasos: list[Paso] = []
    for id_pos in POSICIONES_RAPIDA:
        pos = por_id[id_pos]
        # Las posiciones son de la malla de ajuste, pero el procedimiento es de validación.
        pasos += [
            Paso(
                id=f"{pos.id}:{tipo}",
                tipo=tipo,
                grupo="validacion",
                posicion=pos.id,
                pesa=pos.pesa if tipo == "carga" else None,
            )
            for tipo in TIPOS_PASO
        ]
    return pasos


class Procedimiento:
    """Estado de un procedimiento: pasos en orden, capturas registradas y el paso siguiente.

    Solo se puede registrar el paso siguiente. `reiniciar_posicion` borra las capturas de una
    posición y vuelve a su primer paso para repetirla.
    """

    def __init__(self, tipo: str, pasos: list[Paso]):
        self.tipo = tipo
        self.pasos = list(pasos)
        self.capturas: dict[str, dict] = {}
        self._indice = 0

    def siguiente(self) -> Paso | None:
        """Paso que toca ahora, o `None` si el procedimiento está completo."""
        if self._indice >= len(self.pasos):
            return None
        return self.pasos[self._indice]

    def registrar(self, paso_id: str, captura: dict) -> None:
        """Guarda la captura del paso siguiente y avanza. Lanza `ValueError` si no es ese paso."""
        siguiente = self.siguiente()
        if siguiente is None or siguiente.id != paso_id:
            raise ValueError(f"se esperaba el paso {siguiente.id if siguiente else None}, no {paso_id}")
        self.capturas[paso_id] = captura
        self._indice += 1

    def reiniciar_posicion(self, posicion: str | None) -> None:
        """Borra las capturas de los pasos de esa posición (`None` = persona) y retrocede a su primer paso.

        Lanza `ValueError` si ningún paso pertenece a esa posición.
        """
        pos = POSICION_PERSONA if posicion is None else posicion
        indices = [i for i, paso in enumerate(self.pasos) if paso.posicion == pos]
        if not indices:
            raise ValueError(f"posición desconocida: {posicion}")
        for paso in self.pasos:
            if paso.posicion == pos:
                self.capturas.pop(paso.id, None)
        # Si la posición está por delante del índice actual, el índice no avanza.
        self._indice = min(self._indice, indices[0])

    @property
    def completados(self) -> int:
        """Número de pasos ya registrados en orden."""
        return self._indice

    @property
    def total(self) -> int:
        """Número total de pasos del procedimiento."""
        return len(self.pasos)

    @property
    def completo(self) -> bool:
        """`True` solo cuando se han registrado todos los pasos."""
        return self._indice >= len(self.pasos)
