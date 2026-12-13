"""Evaluación de capturas: resumen, dispersión, deriva y celdas sin respuesta (spec 003, plan §3.1 y §3.4).

Puro: sin I/O. Reutiliza `saturadas` de `conversion` para la detección de saturación (RF-08).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from app.analysis.conversion import saturadas
from app.analysis.geometria import CELDAS, Umbrales


@dataclass(frozen=True)
class ResumenCaptura:
    """Estadísticos por celda de una captura (cuentas crudas)."""

    n: int
    media: dict[str, float]
    desviacion: dict[str, float]  # muestral (ddof = 1)
    saturada: bool
    celdas_saturadas: tuple[str, ...]


def _desviacion_muestral(valores: Sequence[float]) -> float:
    """Desviación estándar muestral (ddof = 1). Con menos de 2 valores vale 0.0."""
    if len(valores) < 2:
        return 0.0
    return float(np.std(valores, ddof=1))


def resumir_captura(lecturas: Sequence[Mapping[str, int]]) -> ResumenCaptura:
    """Media, desviación y saturación por celda. Una captura vacía da n = 0 y ceros."""
    n = len(lecturas)
    media = {c: float(np.mean([lec[c] for lec in lecturas])) if n else 0.0 for c in CELDAS}
    desviacion = {c: _desviacion_muestral([lec[c] for lec in lecturas]) for c in CELDAS}
    vistas: set[str] = set()
    for lec in lecturas:
        vistas.update(saturadas(lec))
    celdas = tuple(c for c in CELDAS if c in vistas)
    return ResumenCaptura(n, media, desviacion, bool(celdas), celdas)


def kg_equivalentes(valores: Mapping[str, float], sensibilidad: Mapping[str, float]) -> dict[str, float]:
    """Cuentas a kg equivalentes por celda: v_i / s_i (conserva el signo de s_i)."""
    return {c: valores[c] / sensibilidad[c] for c in CELDAS}


def dispersion_total_kg(lecturas: Sequence[Mapping[str, int]], sensibilidad: Mapping[str, float]) -> float:
    """Desviación muestral de la serie del total en kg equivalentes T_t = Σ_i c_it / s_i."""
    totales = [sum(lec[c] / sensibilidad[c] for c in CELDAS) for lec in lecturas]
    return _desviacion_muestral(totales)


def motivos_captura(
    resumen: ResumenCaptura,
    dispersion_kg: float,
    umbrales: Umbrales,
    dispersion_max_kg: float | None = None,
) -> list[str]:
    """Motivos de rechazo de una captura, en el orden: saturación, lecturas insuficientes, dispersión.

    `dispersion_max_kg` sustituye a `umbrales.dispersion_kg` (p. ej. en la captura de la persona, D-010).
    """
    motivos = []
    if resumen.saturada:
        motivos.append("saturacion")
    if resumen.n < umbrales.lecturas_minimas:
        motivos.append("lecturas_insuficientes")
    limite = umbrales.dispersion_kg if dispersion_max_kg is None else dispersion_max_kg
    if dispersion_kg > limite:
        motivos.append("dispersion_excesiva")
    return motivos


def deriva_kg(
    vacio_ant: Mapping[str, float], vacio_post: Mapping[str, float], sensibilidad: Mapping[str, float]
) -> float:
    """Deriva del vacío en kg equivalentes, con signo: Σ_i (post_i − ant_i) / s_i."""
    return sum((vacio_post[c] - vacio_ant[c]) / sensibilidad[c] for c in CELDAS)


def celdas_sin_respuesta(
    deltas: Sequence[Mapping[str, float]], sens_aprox: Mapping[str, float], umbral_kg: float
) -> list[str]:
    """Celdas cuyo máximo |Δ_ip / s_i| sobre las posiciones es menor que `umbral_kg` (RF, spec §7)."""
    if not deltas:
        return []
    return [
        c for c in CELDAS if max(abs(d[c] / sens_aprox[c]) for d in deltas) < umbral_kg
    ]
