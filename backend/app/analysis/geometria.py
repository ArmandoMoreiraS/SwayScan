"""Geometría de la plataforma, posiciones de la malla y umbrales de la calibración (spec 003, plan §3.1).

Puro: solo `dataclasses`. Sin I/O ni relojes.
Coordenadas: origen en el centro de los 4 apoyos; +x hacia C1/C2, +y hacia C2/C3 (AP = y, ML = x).
"""

from dataclasses import asdict, dataclass

# Semilado de la placa: distancia de cada apoyo al centro, en mm.
SEMILADO_MM = 250.0
CELDAS = ("C1", "C2", "C3", "C4")
# Coordenadas (x, y) en mm de cada celda (montaje C3 C2 / C4 C1, vista superior).
APOYOS: dict[str, tuple[float, float]] = {
    "C1": (SEMILADO_MM, -SEMILADO_MM),
    "C2": (SEMILADO_MM, SEMILADO_MM),
    "C3": (-SEMILADO_MM, SEMILADO_MM),
    "C4": (-SEMILADO_MM, -SEMILADO_MM),
}
TIPO_MODELO = "polinomio_posicion_v1"
SOFTWARE_AJUSTE = "ajuste-1.0"


@dataclass(frozen=True)
class Posicion:
    """Punto de la malla donde se coloca la pesa (grupo: 'ajuste' o 'validacion')."""

    id: str
    x_mm: float
    y_mm: float
    pesa: str
    grupo: str


# Malla de ajuste (9 posiciones, recorrido en serpentina), pesa de 20 lb.
POSICIONES_AJUSTE: tuple[Posicion, ...] = (
    Posicion("A1", -200, 200, "20lb", "ajuste"),
    Posicion("A2", 0, 200, "20lb", "ajuste"),
    Posicion("A3", 200, 200, "20lb", "ajuste"),
    Posicion("A4", 200, 0, "20lb", "ajuste"),
    Posicion("A5", 0, 0, "20lb", "ajuste"),
    Posicion("A6", -200, 0, "20lb", "ajuste"),
    Posicion("A7", -200, -200, "20lb", "ajuste"),
    Posicion("A8", 0, -200, "20lb", "ajuste"),
    Posicion("A9", 200, -200, "20lb", "ajuste"),
)

# Posiciones de validación: V1..V4 con 20 lb y V5 (centro) con 10 lb.
POSICIONES_VALIDACION: tuple[Posicion, ...] = (
    Posicion("V1", -100, 100, "20lb", "validacion"),
    Posicion("V2", 100, 100, "20lb", "validacion"),
    Posicion("V3", 100, -100, "20lb", "validacion"),
    Posicion("V4", -100, -100, "20lb", "validacion"),
    Posicion("V5", 0, 0, "10lb", "validacion"),
)

# Validación rápida (D-010.3): centro y diagonal C2–C4.
POSICIONES_RAPIDA: tuple[str, ...] = ("A5", "A3", "A7")

# Masas nominales de las pesas (solo simulador y ejemplos; la masa verificada la da la persona).
PESAS_NOMINALES_KG: dict[str, float] = {"20lb": 9.072, "10lb": 4.536}


@dataclass(frozen=True)
class Umbrales:
    """Umbrales de aceptación de la calibración. Se guardan con cada calibración (RF-21)."""

    peso_pct: float = 2.0
    cop_mm: float = 8.0  # D-010: umbral de COP de 8 mm
    persona_pct: float = 2.0
    dispersion_kg: float = 0.05
    persona_dispersion_pct: float = 0.5  # D-010: la persona se balancea; umbral relativo a su peso
    deriva_kg: float = 0.3  # D-015 (antes 0.1): celdas de medio puente sensibles a la temperatura
    peso_minimo_cop_kg: float = 2.0
    celda_sin_respuesta_kg: float = 1.0
    lecturas_minimas: int = 32
    captura_s: float = 4.0
    tolerancia_colocacion_mm: float = 5.0
    antiguedad_cero_max_s: int = 300
    validez_validacion_h: int = 12
    repetibilidad_referencia_pct: float = 0.5

    def a_dict(self) -> dict:
        """Umbrales como diccionario (para la ficha de la calibración)."""
        return asdict(self)


def pesos_estaticos(x_mm: float, y_mm: float) -> dict[str, float]:
    """Pesos estáticos φ_i de una carga unitaria en (x, y). Suman 1 en cualquier punto."""
    u = x_mm / SEMILADO_MM
    v = y_mm / SEMILADO_MM
    return {
        "C1": (1 + u) * (1 - v) / 4,
        "C2": (1 + u) * (1 + v) / 4,
        "C3": (1 - u) * (1 + v) / 4,
        "C4": (1 - u) * (1 - v) / 4,
    }


def posicion_por_id(id: str) -> Posicion:
    """Devuelve la posición de la malla con ese id (de ajuste o de validación).

    Lanza `KeyError` si el id no existe.
    """
    for p in POSICIONES_AJUSTE + POSICIONES_VALIDACION:
        if p.id == id:
            return p
    raise KeyError(id)
