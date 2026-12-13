"""Mecánica SIMULADA de la plataforma para los tests de ajuste y evaluación (spec 003, plan §3.1 y §3.5).

**SIMULADO:** todos los valores (cero, sensibilidades, pérdida en el centro, factores por celda) son
inventados para probar el código; NO son medidas de la plataforma real. No copiar cifras de
`firmware/calibracion/resultados/`.

Las fórmulas se repiten aquí a propósito y no se importan de `app.analysis`: así el ajuste se prueba
contra una implementación independiente de la mecánica (mismo criterio que el simulador del backend).
"""

# SIMULADO: cero de cada celda (cuentas crudas).
CERO = {"C1": 120000, "C2": -85000, "C3": 40000, "C4": -15000}
# SIMULADO: sensibilidad de cada celda (cuentas por kg, con signo).
SENS = {"C1": 21000, "C2": -19500, "C3": 22500, "C4": -20500}

SEMILADO_MM = 250.0
# Radio de referencia de la pérdida de carga en el centro (g(x,y) del plan §3.5).
RADIO_PERDIDA_MM = 200.0


def phi(x_mm: float, y_mm: float) -> dict[str, float]:
    """Pesos estáticos de una carga unitaria en (x, y) (plan §3.1). Suman 1."""
    u = x_mm / SEMILADO_MM
    v = y_mm / SEMILADO_MM
    return {
        "C1": (1 + u) * (1 - v) / 4,
        "C2": (1 + u) * (1 + v) / 4,
        "C3": (1 - u) * (1 + v) / 4,
        "C4": (1 - u) * (1 - v) / 4,
    }


def ganancia(x_mm: float, y_mm: float, perdida_centro: float) -> float:
    """g(x,y) = 1 + A·(1 − (x²+y²)/(2·200²)): el centro responde más que las esquinas (SIMULADO)."""
    return 1 + perdida_centro * (1 - (x_mm * x_mm + y_mm * y_mm) / (2 * RADIO_PERDIDA_MM**2))


def crudo(
    masa_kg: float,
    x_mm: float,
    y_mm: float,
    perdida_centro: float = 0.15,
    factor_celda: dict[str, float] | None = None,
) -> dict[str, int]:
    """Crudos enteros que produce una carga `masa_kg` en (x, y) (SIMULADO, sin ruido).

    c_i = round(cero_i + sens_i·factor_i·masa·φ_i·g). `factor_celda` por defecto es 1 en todas.
    """
    factores = factor_celda or {"C1": 1.0, "C2": 1.0, "C3": 1.0, "C4": 1.0}
    pesos = phi(x_mm, y_mm)
    g = ganancia(x_mm, y_mm, perdida_centro)
    return {
        c: round(CERO[c] + SENS[c] * factores[c] * masa_kg * pesos[c] * g)
        for c in ("C1", "C2", "C3", "C4")
    }
