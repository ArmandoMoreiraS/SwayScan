"""
SwayScan - Monitor en vivo del estado de las 4 celdas (diagnóstico de hardware).

Requiere el sketch de calibración (firmware/calibracion/src/main.cpp) cargado en el ESP32.
Cada segundo muestra, por celda: OK / FALLA, lecturas por segundo y valor crudo.
Sirve para revisar la PCB con el equipo encendido: el estado cambia en cuanto aparece o se corrige un fallo.

Uso (con el Monitor Serie cerrado), desde la raíz del repo:
    backend\\.venv\\Scripts\\python.exe firmware\\calibracion\\monitor.py [COM3]
Ctrl+C para salir.
"""

import re
import sys
import time

import serial

PUERTO = sys.argv[1] if len(sys.argv) > 1 else "COM3"
PATRON_DIAG = re.compile(r"lecturas/s=(\d+),(\d+),(\d+),(\d+)")


def main():
    ser = serial.Serial(PUERTO, 115200, timeout=1)
    time.sleep(2)  # el ESP32 se reinicia al abrir el puerto
    ser.reset_input_buffer()
    crudo = [0, 0, 0, 0]
    print("Monitor de celdas (Ctrl+C para salir). OK = ~10 lecturas/s; FALLA = el HX711 no entrega datos.\n")
    try:
        while True:
            linea = ser.readline().decode("utf-8", errors="ignore").strip()
            if linea.startswith("R,"):
                try:
                    crudo = [int(x) for x in linea.split(",")[1:5]]
                except ValueError:
                    pass
                continue
            m = PATRON_DIAG.search(linea)
            if not m:
                continue
            lps = [int(x) for x in m.groups()]
            columnas = []
            for i in range(4):
                ok = 5 <= lps[i] <= 20
                columnas.append(f"C{i + 1}: {'OK   ' if ok else 'FALLA'} {lps[i]:>5}/s {crudo[i]:>9}")
            print(time.strftime("%H:%M:%S"), " | ".join(columnas), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        ser.close()


if __name__ == "__main__":
    main()
