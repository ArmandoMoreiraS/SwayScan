"""Cero de las celdas: media de lecturas y cero efectivo (spec 003, plan §3.1 y §3.4).

Puro: sin I/O. Los valores son cuentas crudas del HX711 (float por ser medias).
"""

from collections.abc import Mapping, Sequence

from app.analysis.geometria import CELDAS


def cero_desde_lecturas(lecturas: Sequence[Mapping[str, float]]) -> dict[str, float]:
    """Cero por celda = media aritmética de las lecturas de tara. Lanza `ValueError` si no hay lecturas."""
    if not lecturas:
        raise ValueError("sin_lecturas_de_cero")
    n = len(lecturas)
    return {c: sum(lectura[c] for lectura in lecturas) / n for c in CELDAS}


def cero_efectivo(
    anterior: Mapping[str, float], posterior: Mapping[str, float] | None = None
) -> tuple[dict[str, float], str]:
    """Cero a usar en una prueba y su fuente: ("anterior", solo el cero previo) o ("promedio", media de ambos)."""
    if posterior is None:
        return {c: anterior[c] for c in CELDAS}, "anterior"
    return {c: (anterior[c] + posterior[c]) / 2 for c in CELDAS}, "promedio"
