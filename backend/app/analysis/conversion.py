"""Conversión de cuentas crudas a kg y COP (spec 003, plan §3.1 y §3.4).

Modelo `polinomio_posicion_v1`: q_i = (c_i − z_i)/s_i; Q = Σ q_i; posición estimada a partir de los q_i;
peso y kg por celda con el polinomio de corrección. Puro: sin I/O ni relojes.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.analysis.geometria import CELDAS, SEMILADO_MM

# Rango del HX711 (24 bits con signo). Mismos valores que `mensajes_dispositivo`; dominio independiente.
CRUDO_MIN = -8_388_608
CRUDO_MAX = 8_388_607

# Límite del recorte de u y v: evita que el polinomio se dispare con cargas casi nulas.
LIMITE_UV = 1.2


@dataclass(frozen=True)
class Modelo:
    """Coeficientes del modelo: sensibilidad por celda (cuentas/kg, con signo) y polinomios."""

    tipo: str
    sensibilidad: dict[str, float]
    coef_peso: tuple[float, ...]  # 6 términos: [1, u, v, u², v², uv]
    coef_x: tuple[float, ...]  # 3 términos: [1, u, v]
    coef_y: tuple[float, ...]  # 3 términos: [1, u, v]

    def a_dict(self) -> dict:
        """Modelo como diccionario JSON-compatible (listas en vez de tuplas)."""
        return {
            "tipo": self.tipo,
            "sensibilidad": dict(self.sensibilidad),
            "coef_peso": list(self.coef_peso),
            "coef_x": list(self.coef_x),
            "coef_y": list(self.coef_y),
        }

    @staticmethod
    def desde_dict(d: dict) -> "Modelo":
        """Reconstruye el modelo desde `a_dict` (convierte las listas en tuplas)."""
        return Modelo(
            tipo=d["tipo"],
            sensibilidad=dict(d["sensibilidad"]),
            coef_peso=tuple(d["coef_peso"]),
            coef_x=tuple(d["coef_x"]),
            coef_y=tuple(d["coef_y"]),
        )


@dataclass(frozen=True)
class Resultado:
    """Conversión de una muestra o de una media. `cop_*_mm` es None si no hay COP definido."""

    peso_kg: float
    kg_celdas: dict[str, float]
    cop_x_mm: float | None
    cop_y_mm: float | None
    saturada: bool
    celdas_saturadas: tuple[str, ...]

    def a_dict(self) -> dict:
        """Resultado como diccionario JSON-compatible."""
        return {
            "peso_kg": self.peso_kg,
            "kg_celdas": dict(self.kg_celdas),
            "cop_x_mm": self.cop_x_mm,
            "cop_y_mm": self.cop_y_mm,
            "saturada": self.saturada,
            "celdas_saturadas": list(self.celdas_saturadas),
        }


def saturadas(crudo: Mapping[str, float]) -> tuple[str, ...]:
    """Celdas cuyo crudo está en el extremo del rango del HX711 (RF-08), en orden C1..C4."""
    return tuple(
        c for c in CELDAS if c in crudo and (crudo[c] <= CRUDO_MIN or crudo[c] >= CRUDO_MAX)
    )


def _convertir(
    crudo: Mapping[str, float],
    cero: Mapping[str, float],
    modelo: Modelo,
    peso_minimo_cop_kg: float,
) -> Resultado:
    """Núcleo de la conversión, sin redondear."""
    s = modelo.sensibilidad
    q = {c: (crudo[c] - cero[c]) / s[c] for c in CELDAS}
    Q = sum(q.values())
    sat = saturadas(crudo)
    if Q <= 0:
        # Vacío con ruido: el peso es Q y no hay COP.
        return Resultado(Q, dict(q), None, None, bool(sat), sat)

    # Posición estimada en mm (x̂ = 250·(q1+q2−q3−q4)/Q, ŷ = 250·(q2+q3−q1−q4)/Q).
    x_est = SEMILADO_MM * (q["C1"] + q["C2"] - q["C3"] - q["C4"]) / Q
    y_est = SEMILADO_MM * (q["C2"] + q["C3"] - q["C1"] - q["C4"]) / Q
    u = min(max(x_est / SEMILADO_MM, -LIMITE_UV), LIMITE_UV)
    v = min(max(y_est / SEMILADO_MM, -LIMITE_UV), LIMITE_UV)

    cw = modelo.coef_peso
    peso = Q * (cw[0] + cw[1] * u + cw[2] * v + cw[3] * u * u + cw[4] * v * v + cw[5] * u * v)
    kg_celdas = {c: peso * q[c] / Q for c in CELDAS}

    if peso < peso_minimo_cop_kg:
        return Resultado(peso, kg_celdas, None, None, bool(sat), sat)
    cx, cy = modelo.coef_x, modelo.coef_y
    cop_x = cx[0] + cx[1] * u + cx[2] * v
    cop_y = cy[0] + cy[1] * u + cy[2] * v
    return Resultado(peso, kg_celdas, cop_x, cop_y, bool(sat), sat)


def convertir_exacto(
    crudo: Mapping[str, float],
    cero: Mapping[str, float],
    modelo: Modelo,
    peso_minimo_cop_kg: float = 2.0,
) -> Resultado:
    """Convierte sin redondear (para métricas internas)."""
    return _convertir(crudo, cero, modelo, peso_minimo_cop_kg)


def convertir_muestra(
    crudo: Mapping[str, float],
    cero: Mapping[str, float],
    modelo: Modelo,
    peso_minimo_cop_kg: float = 2.0,
) -> Resultado:
    """Convierte y redondea la salida (RNF-03): peso y kg por celda a 3 decimales, COP a 1."""
    r = _convertir(crudo, cero, modelo, peso_minimo_cop_kg)
    return Resultado(
        peso_kg=round(r.peso_kg, 3),
        kg_celdas={c: round(kg, 3) for c, kg in r.kg_celdas.items()},
        cop_x_mm=None if r.cop_x_mm is None else round(r.cop_x_mm, 1),
        cop_y_mm=None if r.cop_y_mm is None else round(r.cop_y_mm, 1),
        saturada=r.saturada,
        celdas_saturadas=r.celdas_saturadas,
    )


def convertir_serie(
    muestras: Sequence[Mapping[str, float]], cero: Mapping[str, float], modelo: Modelo
) -> list[Resultado]:
    """Convierte una serie de muestras con `convertir_muestra` (salida redondeada)."""
    return [convertir_muestra(m, cero, modelo) for m in muestras]
