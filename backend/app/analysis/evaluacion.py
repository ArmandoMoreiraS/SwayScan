"""Métricas de validación y criterios de aceptación de la calibración (spec 003, plan §3.1 "Métricas" y "Criterios").

Puro: sin I/O ni relojes. Convierte con `convertir_exacto` (sin redondear) y redondea a 6 decimales
solo los números que se guardan; la presentación a 3/1 decimales es responsabilidad del REST.
Los criterios se evalúan sobre esos valores guardados, para que lo que se muestra y lo que se decide coincidan.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.analysis.capturas import kg_equivalentes
from app.analysis.conversion import Modelo, convertir_exacto
from app.analysis.geometria import CELDAS, Umbrales

# Decimales con los que se guardan las métricas (no es la presentación).
DECIMALES = 6


@dataclass(frozen=True)
class PuntoMedida:
    """Una posición de validación: masa verificada, crudo medio de la captura y cero efectivo de esa posición."""

    posicion: str
    x_mm: float
    y_mm: float
    masa_kg: float
    crudo: dict[str, float]
    cero: dict[str, float]


def _r(valor: float) -> float:
    """Redondeo de los números que se guardan en las métricas."""
    return round(valor, DECIMALES)


def metricas_posicion(p: PuntoMedida, modelo: Modelo, umbrales: Umbrales) -> dict:
    """Peso, error de peso (kg y %) y error de COP (mm) de una posición de ajuste o validación (RF-19).

    Si el peso queda por debajo de `umbrales.peso_minimo_cop_kg`, el COP no está definido y
    `error_cop_mm` es None.
    """
    r = convertir_exacto(p.crudo, p.cero, modelo, umbrales.peso_minimo_cop_kg)
    error_kg = r.peso_kg - p.masa_kg
    error_pct = 100 * error_kg / p.masa_kg
    if r.cop_x_mm is None or r.cop_y_mm is None:
        error_cop = None
    else:
        error_cop = math.hypot(r.cop_x_mm - p.x_mm, r.cop_y_mm - p.y_mm)
    return {
        "posicion": p.posicion,
        "x_mm": p.x_mm,
        "y_mm": p.y_mm,
        "masa_kg": p.masa_kg,
        "peso_kg": _r(r.peso_kg),
        "error_kg": _r(error_kg),
        "error_pct": _r(error_pct),
        "cop_x_mm": None if r.cop_x_mm is None else _r(r.cop_x_mm),
        "cop_y_mm": None if r.cop_y_mm is None else _r(r.cop_y_mm),
        "error_cop_mm": None if error_cop is None else _r(error_cop),
    }


def metricas_persona(
    crudo: Mapping[str, float],
    cero: Mapping[str, float],
    vacio_ant: Mapping[str, float],
    vacio_post: Mapping[str, float],
    peso_referencia_kg: float,
    incertidumbre_kg: float,
    modelo: Modelo,
    umbrales: Umbrales,
) -> dict:
    """Error de peso de la persona frente a su referencia y desplazamiento del cero de la prueba (RF-19).

    `desplazamiento_cero` = vacío posterior − vacío anterior, por celda en cuentas y en kg
    equivalentes (con la sensibilidad ajustada), y su suma.
    """
    r = convertir_exacto(crudo, cero, modelo, umbrales.peso_minimo_cop_kg)
    error_kg = r.peso_kg - peso_referencia_kg
    error_pct = 100 * error_kg / peso_referencia_kg
    cuentas = {c: vacio_post[c] - vacio_ant[c] for c in CELDAS}
    kg = kg_equivalentes(cuentas, modelo.sensibilidad)
    return {
        "peso_referencia_kg": peso_referencia_kg,
        "incertidumbre_kg": incertidumbre_kg,
        "peso_kg": _r(r.peso_kg),
        "error_kg": _r(error_kg),
        "error_pct": _r(error_pct),
        "desplazamiento_cero": {
            "por_celda_cuentas": {c: _r(cuentas[c]) for c in CELDAS},
            "por_celda_kg": {c: _r(kg[c]) for c in CELDAS},
            "total_kg": _r(sum(kg.values())),
        },
    }


def _media(valores: list[float]) -> float | None:
    """Media aritmética, o None si la lista está vacía."""
    return sum(valores) / len(valores) if valores else None


def resumen_grupo(filas: Sequence[dict]) -> dict:
    """Máximo y media de |error_pct| y de error_cop_mm de un grupo. Los COP indefinidos (None) no cuentan."""
    abs_pct = [abs(f["error_pct"]) for f in filas]
    cops = [f["error_cop_mm"] for f in filas if f["error_cop_mm"] is not None]
    return {
        "max_abs_error_pct": _r(max(abs_pct)) if abs_pct else None,
        "media_abs_error_pct": _r(_media(abs_pct)) if abs_pct else None,
        "max_error_cop_mm": _r(max(cops)) if cops else None,
        "media_error_cop_mm": _r(_media(cops)) if cops else None,
    }


def _criterio(nombre: str, posicion: str, valor, umbral: float) -> dict:
    """Entrada de fallo. Si `valor` es None (COP indefinido) el exceso también es None."""
    exceso = None if valor is None else valor - umbral
    return {
        "criterio": nombre,
        "posicion": posicion,
        "celda": None,
        "valor": valor,
        "umbral": umbral,
        "exceso": exceso,
    }


def evaluar_criterios(
    validacion: Sequence[dict], persona: dict | None, umbrales: Umbrales
) -> list[dict]:
    """Lista de criterios fallidos (RF-20). Lista vacía = calibración aceptada.

    Peso de cada validación: |error_pct| > peso_pct. COP: error_cop_mm > cop_mm (None cuenta como fallo).
    Persona: |error_pct| > persona_pct. Los residuos del ajuste y el desplazamiento del cero no se evalúan.
    Función pura: usa solo los umbrales que recibe.
    """
    fallos: list[dict] = []
    for f in validacion:
        valor_pct = abs(f["error_pct"])
        if valor_pct > umbrales.peso_pct:
            fallos.append(_criterio("peso_validacion", f["posicion"], valor_pct, umbrales.peso_pct))
        cop = f["error_cop_mm"]
        if cop is None or cop > umbrales.cop_mm:
            fallos.append(_criterio("cop_validacion", f["posicion"], cop, umbrales.cop_mm))
    if persona is not None:
        valor_persona = abs(persona["error_pct"])
        if valor_persona > umbrales.persona_pct:
            fallos.append(_criterio("peso_persona", "P", valor_persona, umbrales.persona_pct))
    return fallos
