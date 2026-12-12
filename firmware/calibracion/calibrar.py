"""
SwayScan - Calibración de las 4 celdas de carga con un peso conocido.

Requiere el sketch de calibración cargado en el ESP32 (firmware/calibracion/src/main.cpp),
que envía:  R,crudo1,crudo2,crudo3,crudo4

Uso (desde la raíz del repo, con el Monitor Serie CERRADO):
    backend\\.venv\\Scripts\\python.exe firmware\\calibracion\\calibrar.py
    backend\\.venv\\Scripts\\python.exe firmware\\calibracion\\calibrar.py --puerto COM3 --peso-lb 10

Procedimiento:
  Para cada celda: se mide la plataforma vacía (cero) y luego con la pesa sobre esa celda.
  Con las 4 capturas se resuelve el sistema  sum_j(delta_ij / factor_j) = peso_kg
  (no supone que la pesa cargue solo una celda; si lo hace, equivale a factor = delta / peso).
  Al final, una captura de validación con la pesa en el CENTRO.

Montaje (vista superior):   C3   C2
                            C4   C1
"""

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import serial

LB_A_KG = 0.45359237
FACTORES_ACTUALES = [-16030.0, 17845.0, 20305.0, -16495.0]  # de firmware/esp32code/esp32code.ino
SEGUNDOS_CAPTURA = 3.0
SEGUNDOS_ASENTAR = 1.5
CARPETA_RESULTADOS = Path(__file__).parent / "resultados"


# ---------------------------------------------------------------- cálculo (puro)
def calcular_factores(deltas: np.ndarray, peso_kg: float) -> np.ndarray:
    """deltas[i, j] = lectura cruda (con pesa - cero) de la celda j en la captura i.
    Devuelve el factor de cada celda (cuentas por kg), con el signo que usa HX711.set_scale()."""
    inversos = np.linalg.solve(deltas, np.full(deltas.shape[0], peso_kg))
    return 1.0 / inversos


def a_kg(deltas: np.ndarray, factores: np.ndarray) -> np.ndarray:
    return deltas / factores


# ---------------------------------------------------------------- serial
class Plataforma:
    def __init__(self, puerto: str):
        self.ser = serial.Serial(puerto, 115200, timeout=1)
        time.sleep(2)  # el ESP32 se reinicia al abrir el puerto
        self.ser.reset_input_buffer()

    def leer_linea(self):
        linea = self.ser.readline().decode("utf-8", errors="ignore").strip()
        if not linea.startswith("R,"):
            return None
        campos = linea.split(",")[1:]
        if len(campos) != 4:
            return None
        try:
            return [int(c) for c in campos]
        except ValueError:
            return None

    def capturar(self, segundos: float) -> np.ndarray:
        """Promedio de lecturas crudas durante `segundos`. Devuelve (media[4], desv[4])."""
        self.ser.reset_input_buffer()
        filas = []
        fin = time.time() + segundos
        while time.time() < fin:
            fila = self.leer_linea()
            if fila is not None:
                filas.append(fila)
        if len(filas) < 5:
            sys.exit("ERROR: no llegan datos del ESP32. ¿Está cargado el sketch de calibración y el monitor cerrado?")
        datos = np.array(filas, dtype=float)
        return datos.mean(axis=0), datos.std(axis=0)

    def cerrar(self):
        self.ser.close()


def esperar(mensaje: str):
    input(f"\n>>> {mensaje}\n    Pulsa ENTER cuando esté listo...")


def capturar_con_aviso(plat: Plataforma, etiqueta: str):
    time.sleep(SEGUNDOS_ASENTAR)
    print(f"    Midiendo {etiqueta} ({SEGUNDOS_CAPTURA:.0f} s), no toques la plataforma...", end="", flush=True)
    media, desv = plat.capturar(SEGUNDOS_CAPTURA)
    print(" ok")
    return media, desv


# ---------------------------------------------------------------- flujo
def main():
    ap = argparse.ArgumentParser(description="Calibración de SwayScan con peso conocido")
    ap.add_argument("--puerto", default="COM3")
    ap.add_argument("--peso-lb", type=float, default=10.0, help="peso conocido en libras (por defecto 10)")
    args = ap.parse_args()

    peso_kg = args.peso_lb * LB_A_KG
    print("=" * 64)
    print(" SwayScan - Calibración de celdas")
    print(f" Peso conocido: {args.peso_lb:g} lb = {peso_kg:.4f} kg")
    print(" Montaje (vista superior):  C3  C2 / C4  C1")
    print("=" * 64)

    plat = Plataforma(args.puerto)
    deltas, ruido, capturas = [], [], []
    try:
        for celda in range(1, 5):
            esperar(f"[Celda {celda}] Retira TODO de la plataforma.")
            cero, desv0 = capturar_con_aviso(plat, "cero")
            esperar(f"[Celda {celda}] Coloca la pesa de {args.peso_lb:g} lb justo encima de la celda C{celda}.")
            carga, desv1 = capturar_con_aviso(plat, f"pesa sobre C{celda}")
            delta = carga - cero
            deltas.append(delta)
            ruido.append(desv0)
            capturas.append({"celda": celda, "cero": cero.tolist(), "carga": carga.tolist(),
                             "desv_cero": desv0.tolist(), "desv_carga": desv1.tolist()})
            print(f"    Δ crudo por celda: " + "  ".join(f"C{j+1}={d:+.0f}" for j, d in enumerate(delta)))

        deltas = np.array(deltas)
        factores = calcular_factores(deltas, peso_kg)

        # Validación con la pesa en el centro
        esperar("[Validación] Retira TODO de la plataforma.")
        cero_v, _ = capturar_con_aviso(plat, "cero")
        esperar(f"[Validación] Coloca la pesa de {args.peso_lb:g} lb en el CENTRO de la plataforma.")
        carga_v, _ = capturar_con_aviso(plat, "pesa en el centro")
    finally:
        plat.cerrar()

    kg_centro = a_kg(carga_v - cero_v, factores)
    kg_actual = a_kg(carga_v - cero_v, np.array(FACTORES_ACTUALES))
    total = kg_centro.sum()
    error = total - peso_kg
    ruido_kg = np.abs(np.mean(ruido, axis=0) / factores)

    # ------------------------------------------------------------ resultados
    print("\n" + "=" * 64)
    print(" RESULTADOS")
    print("=" * 64)
    print(f"{'Celda':<7}{'Factor nuevo':>14}{'Factor actual':>15}{'Ruido (kg)':>13}{'Centro (kg)':>13}")
    for j in range(4):
        print(f"C{j+1:<6}{factores[j]:>14.1f}{FACTORES_ACTUALES[j]:>15.1f}{ruido_kg[j]:>13.4f}{kg_centro[j]:>13.3f}")
    print("-" * 64)
    print(f"Validación (pesa en el centro), esperado {peso_kg:.3f} kg:")
    print(f"   con factores NUEVOS : {total:.3f} kg   (error {error:+.3f} kg, {100*error/peso_kg:+.2f} %)")
    print(f"   con factores ACTUALES: {kg_actual.sum():.3f} kg   "
          f"(error {kg_actual.sum()-peso_kg:+.3f} kg, {100*(kg_actual.sum()-peso_kg)/peso_kg:+.2f} %)")
    print("\nPara firmware/esp32code/esp32code.ino:")
    for j in range(4):
        print(f"float factorCal{j+1} = {factores[j]:.1f};")

    # ------------------------------------------------------------ reporte
    CARPETA_RESULTADOS.mkdir(exist_ok=True)
    nombre = CARPETA_RESULTADOS / datetime.now().strftime("calibracion_%Y%m%d_%H%M%S.json")
    reporte = {
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "peso_lb": args.peso_lb, "peso_kg": peso_kg,
        "factores_nuevos": factores.tolist(), "factores_anteriores": FACTORES_ACTUALES,
        "capturas": capturas,
        "validacion_centro": {"kg_por_celda": kg_centro.tolist(), "total_kg": total,
                              "error_kg": error, "error_pct": 100 * error / peso_kg,
                              "total_kg_factores_anteriores": kg_actual.sum()},
        "ruido_kg": ruido_kg.tolist(),
    }
    nombre.write_text(json.dumps(reporte, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nReporte guardado en: {nombre}")


if __name__ == "__main__":
    main()
