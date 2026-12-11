from pydantic import BaseModel, Field


class Muestra(BaseModel):
    """Una lectura del ESP32: tiempo_ms,celda1..4_kg,total_kg."""

    tiempo_ms: int
    celdas: list[float] = Field(min_length=4, max_length=4)
    total_kg: float
