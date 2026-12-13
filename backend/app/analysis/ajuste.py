"""Ajuste de la calibración: sensibilidades por celda y polinomios del modelo (spec 003, plan §3.1 "Ajuste" y §3.4).

Modelo `polinomio_posicion_v1`. Puro: sin I/O ni relojes. No modifica sus entradas.
Entrada: las 9 posiciones de ajuste (A1..A9) con la masa verificada y Δ = media de carga − cero efectivo.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from app.analysis.conversion import LIMITE_UV, Modelo
from app.analysis.geometria import CELDAS, SEMILADO_MM, TIPO_MODELO, pesos_estaticos


class ErrorAjuste(Exception):
    """La calibración no se puede ajustar con los datos recibidos (celda muerta, rango insuficiente, etc.)."""


@dataclass(frozen=True)
class PuntoAjuste:
    """Una posición de la malla de ajuste: masa verificada y Δ_i = media de carga − cero, en cuentas."""

    posicion: str
    x_mm: float
    y_mm: float
    masa_kg: float
    delta: dict[str, float]


def _sensibilidades(puntos: Sequence[PuntoAjuste]) -> dict[str, float]:
    """Etapa 1: s_i = Σ_p Δ_ip·F_ip / Σ_p F_ip², con F_ip = masa_p·φ_i(x_p, y_p).

    Lanza `ErrorAjuste` si alguna s_i no es finita o es 0 (celda que no responde).
    """
    sens: dict[str, float] = {}
    for c in CELDAS:
        num = 0.0
        den = 0.0
        for p in puntos:
            f = p.masa_kg * pesos_estaticos(p.x_mm, p.y_mm)[c]
            num += p.delta[c] * f
            den += f * f
        s = num / den if den != 0 else float("nan")
        if not np.isfinite(s) or s == 0:
            raise ErrorAjuste(f"sensibilidad_invalida:{c}")
        sens[c] = float(s)
    return sens


def _posicion_estimada(delta: dict[str, float], sens: dict[str, float]) -> tuple[float, float, float]:
    """Posición estimada (x̂, ŷ) y Q_p = Σ q_i para una posición, con q_i = Δ_i / s_i.

    Usa las mismas fórmulas que `conversion` (sin recorte, el recorte se aplica al construir u y v).
    """
    q = {c: delta[c] / sens[c] for c in CELDAS}
    total = sum(q.values())
    if total <= 0 or not np.isfinite(total):
        raise ErrorAjuste("posicion_sin_peso")
    x_est = SEMILADO_MM * (q["C1"] + q["C2"] - q["C3"] - q["C4"]) / total
    y_est = SEMILADO_MM * (q["C2"] + q["C3"] - q["C1"] - q["C4"]) / total
    return x_est, y_est, total


def _uv_recortados(x_est: float, y_est: float) -> tuple[float, float]:
    """u = x̂/250 y v = ŷ/250 recortados a ±LIMITE_UV, igual que en la conversión."""
    u = min(max(x_est / SEMILADO_MM, -LIMITE_UV), LIMITE_UV)
    v = min(max(y_est / SEMILADO_MM, -LIMITE_UV), LIMITE_UV)
    return u, v


def modelo_por_celda(puntos: Sequence[PuntoAjuste]) -> Modelo:
    """Línea base "factor por celda" (etapa 1): cop = (x̂, ŷ) y peso = Q. Sirve para comparar con `ajustar`."""
    if not puntos:
        raise ErrorAjuste("sin_puntos")
    sens = _sensibilidades(puntos)
    return Modelo(
        tipo=TIPO_MODELO,
        sensibilidad=sens,
        coef_peso=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0),
        coef_x=(0.0, 250.0, 0.0),
        coef_y=(0.0, 0.0, 250.0),
    )


def ajustar(puntos: Sequence[PuntoAjuste]) -> Modelo:
    """Ajusta el modelo completo con exactamente las 9 posiciones A1..A9 (RF-17).

    Etapa 1: sensibilidades. Etapa 2: polinomio de peso sobre [1,u,v,u²,v²,uv] con masa/Q.
    Etapa 3: polinomios del COP sobre [1,u,v]. Lanza `ErrorAjuste` si los datos no permiten el ajuste.
    """
    ids_esperados = {f"A{i}" for i in range(1, 10)}
    ids = [p.posicion for p in puntos]
    if len(puntos) != 9 or set(ids) != ids_esperados:
        raise ErrorAjuste("se_requieren_las_9_posiciones_A1_A9")

    sens = _sensibilidades(puntos)

    # Etapa 2 y 3: por posición, posición estimada con las sensibilidades del ajuste.
    filas_peso = []
    objetivo_peso = []
    filas_pos = []
    objetivo_x = []
    objetivo_y = []
    for p in puntos:
        x_est, y_est, total = _posicion_estimada(p.delta, sens)
        u, v = _uv_recortados(x_est, y_est)
        filas_peso.append([1.0, u, v, u * u, v * v, u * v])
        objetivo_peso.append(p.masa_kg / total)
        filas_pos.append([1.0, u, v])
        objetivo_x.append(p.x_mm)
        objetivo_y.append(p.y_mm)

    m6 = np.array(filas_peso)
    if np.linalg.matrix_rank(m6) < 6:
        raise ErrorAjuste("rango_insuficiente")

    coef_peso = np.linalg.lstsq(m6, np.array(objetivo_peso), rcond=None)[0]
    m3 = np.array(filas_pos)
    coef_x = np.linalg.lstsq(m3, np.array(objetivo_x), rcond=None)[0]
    coef_y = np.linalg.lstsq(m3, np.array(objetivo_y), rcond=None)[0]

    todos = np.concatenate([coef_peso, coef_x, coef_y])
    if not np.all(np.isfinite(todos)):
        raise ErrorAjuste("coeficientes_no_finitos")

    return Modelo(
        tipo=TIPO_MODELO,
        sensibilidad=sens,
        coef_peso=tuple(float(c) for c in coef_peso),
        coef_x=tuple(float(c) for c in coef_x),
        coef_y=tuple(float(c) for c in coef_y),
    )
