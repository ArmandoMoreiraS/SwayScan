"""
Validación del centro de presión (COP) con 4 celdas de carga.

Requiere el sketch bascula_serial.ino en el ESP32 (envía por Serial:
    tiempo_ms,celda1_kg,celda2_kg,celda3_kg,celda4_kg,total_kg)

Instalación (una sola vez):
    python -m pip install pyserial matplotlib numpy

Uso:
    python cop_validacion.py --puerto COM3 --peso-prueba 9.07
    python cop_validacion.py --peso-persona 58      (para comparar contigo encima)

Montaje (vista desde arriba):       C3   C2
                                    C4   C1

TECLAS (clic primero sobre la ventana):
    1 2 3 4  -> prueba con la pesa sobre la esquina de esa celda
    5        -> prueba con la pesa en el CENTRO
    0        -> modo PERSONA (sin objetivo)
    g        -> guardar captura de la prueba actual (promedio de ~1-2 s)
    k        -> calcular calibración con las 4 capturas de esquina
    u        -> activar/desactivar la calibración
    r        -> activar/desactivar recorte de negativos a 0
    t        -> tarar (plataforma VACÍA)
    c        -> borrar trayectoria
    q        -> salir
Cierra el Monitor Serie del Arduino IDE antes de ejecutar.
"""

import argparse
import csv
import json
import os
import queue
import sys
import threading
from collections import deque
from datetime import datetime

import matplotlib.pyplot as plt
import numpy as np
import serial
from matplotlib.animation import FuncAnimation
from matplotlib.gridspec import GridSpec
from matplotlib.patches import Rectangle
from serial.tools import list_ports

# Posición de cada celda (signo x, signo y). +x derecha, +y arriba.
POSICIONES = {
    1: (+1, -1),
    2: (+1, +1),
    3: (-1, +1),
    4: (-1, -1),
}
CELDAS = (1, 2, 3, 4)

# Desactivar atajos por defecto de matplotlib (g, k, r, c, l... chocan con los nuestros)
for _k in list(plt.rcParams):
    if _k.startswith("keymap."):
        plt.rcParams[_k] = []


def leer_serial(ser, cola, detener):
    while not detener.is_set():
        try:
            linea = ser.readline().decode("utf-8", errors="ignore").strip()
        except serial.SerialException:
            break
        if not linea or linea.startswith("#"):
            continue
        campos = linea.split(",")
        if len(campos) != 6:
            continue
        try:
            cola.put([float(c) for c in campos])
        except ValueError:
            continue


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--puerto", default="COM3")
    ap.add_argument("--baudios", type=int, default=115200)
    ap.add_argument("--largo", type=float, default=50.0, help="distancia entre celdas en x (cm)")
    ap.add_argument("--ancho", type=float, default=50.0, help="distancia entre celdas en y (cm)")
    ap.add_argument("--umbral", type=float, default=3.0, help="peso total mínimo (kg) para calcular COP")
    ap.add_argument("--peso-prueba", type=float, default=9.07, help="peso conocido de la pesa (kg)")
    ap.add_argument("--peso-persona", type=float, default=None, help="tu peso real (kg), para comparar")
    ap.add_argument("--cola", type=int, default=150, help="puntos de trayectoria visibles")
    ap.add_argument("--suavizado", type=int, default=3, help="promedio móvil del COP (1 = sin suavizar)")
    ap.add_argument("--captura-n", type=int, default=12, help="muestras que se promedian al capturar")
    ap.add_argument("--calibracion", default="calibracion.json")
    ap.add_argument("--sin-cal", action="store_true", help="no cargar calibracion.json")
    ap.add_argument("--recortar", action="store_true", help="recortar fuerzas negativas a 0")
    ap.add_argument("--salida", default=None)
    args = ap.parse_args()

    mx, my = args.largo / 2, args.ancho / 2
    xs = np.array([POSICIONES[i][0] * mx for i in CELDAS])
    ys = np.array([POSICIONES[i][1] * my for i in CELDAS])
    W = args.peso_prueba

    try:
        ser = serial.Serial(args.puerto, args.baudios, timeout=1)
    except serial.SerialException as e:
        print(f"No se pudo abrir {args.puerto}: {e}")
        for p in list_ports.comports():
            print(f"  {p.device} - {p.description}")
        print("Cierra el Monitor Serie del Arduino IDE si está abierto.")
        sys.exit(1)

    cola = queue.Queue()
    detener = threading.Event()
    threading.Thread(target=leer_serial, args=(ser, cola, detener), daemon=True).start()

    nombre = args.salida or datetime.now().strftime("cop_%Y%m%d_%H%M%S.csv")
    archivo = open(nombre, "w", newline="", encoding="utf-8")
    escritor = csv.writer(archivo)
    escritor.writerow(["fecha_hora", "tiempo_ms", "c1_raw", "c2_raw", "c3_raw", "c4_raw",
                       "f1", "f2", "f3", "f4", "total_kg", "cop_x_cm", "cop_y_cm", "objetivo"])
    print(f"Guardando datos en: {nombre}")

    # Archivo de capturas (para revisar la matriz de respuesta)
    arch_cap = "capturas_esquinas.csv"
    nuevo = not os.path.exists(arch_cap)
    f_cap = open(arch_cap, "a", newline="", encoding="utf-8")
    esc_cap = csv.writer(f_cap)
    if nuevo:
        esc_cap.writerow(["fecha_hora", "prueba", "peso_kg", "c1", "c2", "c3", "c4",
                          "total", "desv_max"])

    # ---------------- Estado ----------------
    estado = {"obj": None, "recortar": args.recortar}
    cal = {"A": None, "Ainv": None, "activa": False}
    capturas = {}                              # esquina -> columna de A (respuesta / peso)
    ventana_raw = deque(maxlen=max(3, args.captura_n))
    trayectoria = deque(maxlen=args.cola)
    suav = deque(maxlen=max(1, args.suavizado))
    ult = {"f": np.zeros(4), "total": 0.0, "cop": None}

    def cargar_cal(A):
        cal["A"] = A
        cal["Ainv"] = np.linalg.inv(A)
        cal["activa"] = True

    if not args.sin_cal and os.path.exists(args.calibracion):
        try:
            with open(args.calibracion, encoding="utf-8") as fh:
                cargar_cal(np.array(json.load(fh)["A"], dtype=float))
            print(f"Calibración cargada de {args.calibracion} (tecla u para desactivar)")
        except Exception as e:
            print(f"No se pudo cargar la calibración: {e}")

    def corregir(r):
        if cal["activa"] and cal["Ainv"] is not None:
            return cal["Ainv"] @ r
        return r.copy()

    def calcular(f):
        if estado["recortar"]:
            f = np.clip(f, 0, None)
        total = float(f.sum())
        if total < args.umbral:
            return total, None
        return total, (float((f * xs).sum() / total), float((f * ys).sum() / total))

    def objetivo_xy():
        o = estado["obj"]
        if o in CELDAS:
            return POSICIONES[o][0] * mx, POSICIONES[o][1] * my
        if o == 5:
            return 0.0, 0.0
        return None

    def esperado():
        o = estado["obj"]
        if o in CELDAS:
            return np.array([W if i == o else 0.0 for i in CELDAS])
        if o == 5:
            return np.full(4, W / 4)
        return None

    # ---------------- Gráfico ----------------
    fig = plt.figure(figsize=(11.5, 6.8))
    fig.canvas.manager.set_window_title("Validación del centro de presión")
    gs = GridSpec(1, 2, width_ratios=[3, 1.4], left=0.07, right=0.97,
                  top=0.84, bottom=0.12, wspace=0.28)
    ax = fig.add_subplot(gs[0])
    ax2 = fig.add_subplot(gs[1])

    margen = 8
    ax.set_xlim(-mx - margen, mx + margen)
    ax.set_ylim(-my - margen, my + margen)
    ax.set_aspect("equal")
    ax.grid(True, alpha=0.3)
    ax.set_xlabel("x (cm)   izquierda  ←  →  derecha")
    ax.set_ylabel("y (cm)   atrás  ←  →  adelante")
    ax.axhline(0, color="gray", lw=0.6)
    ax.axvline(0, color="gray", lw=0.6)
    ax.add_patch(Rectangle((-mx, -my), args.largo, args.ancho, fill=False, ec="black", lw=2))

    etiquetas = {}
    for i in CELDAS:
        sx, sy = POSICIONES[i]
        ax.plot(sx * mx, sy * my, "s", color="tab:blue", ms=12)
        etiquetas[i] = ax.text(sx * mx, sy * my + (3.5 if sy > 0 else -7.5),
                               f"C{i}", ha="center", fontsize=9)

    linea, = ax.plot([], [], "-", color="tab:orange", lw=1.5, alpha=0.8)
    punto, = ax.plot([], [], "o", color="red", ms=11, zorder=5)
    meta, = ax.plot([], [], "X", color="green", ms=17, zorder=4)
    union, = ax.plot([], [], "--", color="green", lw=1)

    barras = ax2.bar(range(4), [0, 0, 0, 0], color="tab:blue")
    ref, = ax2.plot([], [], "-", color="green", lw=3)
    ax2.axhline(0, color="black", lw=0.8)
    ax2.set_xticks(range(4))
    ax2.set_title("Lectura por celda (kg)", fontsize=10)
    ax2.grid(True, axis="y", alpha=0.3)

    txt1 = fig.text(0.5, 0.975, "", ha="center", va="top", family="monospace", fontsize=9)
    txt2 = fig.text(0.5, 0.925, "", ha="center", va="top", family="monospace", fontsize=10,
                    fontweight="bold")
    txt3 = fig.text(0.5, 0.885, "", ha="center", va="top", family="monospace", fontsize=9)
    fig.text(0.5, 0.012,
             "1-4 pesa en esquina | 5 centro | 0 persona | g capturar | k calibrar | "
             "u cal on/off | r recortar | t tara | c borrar | q salir",
             ha="center", va="bottom", fontsize=8, color="gray")

    def limpiar():
        trayectoria.clear()
        suav.clear()

    # ---------------- Acciones ----------------
    def capturar():
        o = estado["obj"]
        if o is None:
            print(">> Elige primero una prueba (1-4 esquina, 5 centro).")
            return
        if len(ventana_raw) < 3:
            print(">> Aún no hay suficientes muestras.")
            return
        datos = np.array(ventana_raw)
        media, desv = datos.mean(axis=0), datos.std(axis=0)
        nom = f"esquina C{o}" if o in CELDAS else "centro"
        print(f"\n>> Captura {nom} (pesa {W:.2f} kg): "
              f"C1 {media[0]:.2f}  C2 {media[1]:.2f}  C3 {media[2]:.2f}  C4 {media[3]:.2f} | "
              f"total {media.sum():.2f} kg | desv máx {desv.max():.2f}")
        if desv.max() > 0.3:
            print("   Aviso: lectura inestable (desv > 0.3 kg). Espera y repite con 'g'.")
        if o in CELDAS:
            capturas[o] = media / W
        else:
            f = corregir(media)
            t, cop = calcular(f)
            if cop:
                print(f"   Con la calibración actual: COP ({cop[0]:.1f}, {cop[1]:.1f}) cm, "
                      f"total {t:.2f} kg")
        esc_cap.writerow([datetime.now().isoformat(timespec="seconds"), nom, W,
                          *[round(v, 3) for v in media], round(media.sum(), 3),
                          round(desv.max(), 3)])
        f_cap.flush()

    def calibrar():
        faltan = [i for i in CELDAS if i not in capturas]
        if faltan:
            print(f">> Faltan capturas de esquina: {['C%d' % i for i in faltan]}")
            return
        A = np.column_stack([capturas[i] for i in CELDAS])
        cond = np.linalg.cond(A)
        print("\n>> Matriz de respuesta (fila = celda que lee, columna = esquina cargada):")
        print("           carga C1  carga C2  carga C3  carga C4")
        for k, i in enumerate(CELDAS):
            print(f"  lee C{i}  " + "  ".join(f"{A[k, j]:8.2f}" for j in range(4)))
        print(f"   Número de condición: {cond:.1f}")
        if cond > 50:
            print("   NO aplicada: la matriz está muy mal condicionada. Hay un problema "
                  "mecánico/eléctrico (una celda no carga o está invertida). Corrige eso primero.")
            return
        if cond > 8:
            print("   Aviso: el reparto de carga es muy desigual; la corrección amplificará ruido.")
        cargar_cal(A)
        with open(args.calibracion, "w", encoding="utf-8") as fh:
            json.dump({"A": A.tolist(), "peso_prueba": W,
                       "fecha": datetime.now().isoformat(timespec="seconds")}, fh, indent=2)
        limpiar()
        print(f"   Calibración aplicada y guardada en {args.calibracion}. "
              f"Verifica con la pesa en el centro (tecla 5, luego g).")

    def tecla(ev):
        k = ev.key
        if k in ("1", "2", "3", "4"):
            estado["obj"] = int(k); limpiar()
        elif k == "5":
            estado["obj"] = 5; limpiar()
        elif k == "0":
            estado["obj"] = None; limpiar()
        elif k == "g":
            capturar()
        elif k == "k":
            calibrar()
        elif k == "u":
            if cal["A"] is None:
                print(">> No hay calibración todavía (usa g en las 4 esquinas y luego k).")
            else:
                cal["activa"] = not cal["activa"]; limpiar()
        elif k == "r":
            estado["recortar"] = not estado["recortar"]; limpiar()
        elif k == "t":
            ser.write(b"t"); limpiar(); ventana_raw.clear()
            print(">> Tara enviada (plataforma vacía)")
        elif k == "c":
            limpiar()
        elif k == "q":
            plt.close(fig)

    fig.canvas.mpl_connect("key_press_event", tecla)

    def actualizar(_):
        while True:
            try:
                v = cola.get_nowait()
            except queue.Empty:
                break
            r = np.array(v[1:5])
            ventana_raw.append(r)
            f = corregir(r)
            total, cop = calcular(f)
            cx = cy = ""
            if cop is not None:
                suav.append(cop)
                cx = sum(p[0] for p in suav) / len(suav)
                cy = sum(p[1] for p in suav) / len(suav)
                trayectoria.append((cx, cy))
                cop = (cx, cy)
            else:
                suav.clear()
            ult["f"], ult["total"], ult["cop"] = f, total, cop
            escritor.writerow([datetime.now().isoformat(timespec="milliseconds"), int(v[0]),
                               *[round(x, 3) for x in r], *[round(x, 3) for x in f],
                               round(total, 3),
                               "" if cop is None else round(cx, 3),
                               "" if cop is None else round(cy, 3),
                               estado["obj"] if estado["obj"] is not None else "persona"])
        archivo.flush()

        f, total, cop = ult["f"], ult["total"], ult["cop"]
        o = estado["obj"]

        for k, i in enumerate(CELDAS):
            etiquetas[i].set_text(f"C{i}\n{f[k]:.2f} kg")
        for k, b in enumerate(barras):
            b.set_height(f[k])
            b.set_color("tab:red" if f[k] < 0 else "tab:blue")
        ax2.set_xticklabels([f"C{i}\n{f[k]:.2f}" for k, i in enumerate(CELDAS)])

        esp = esperado()
        top = max(3.0, float(f.max()) * 1.25, float(esp.max()) * 1.25 if esp is not None else 0)
        bot = min(-1.0, float(f.min()) * 1.25)
        ax2.set_ylim(bot, top)
        if esp is not None:
            px, py = [], []
            for k in range(4):
                px += [k - 0.4, k + 0.4, np.nan]
                py += [esp[k], esp[k], np.nan]
            ref.set_data(px, py)
        else:
            ref.set_data([], [])

        if trayectoria:
            tx, ty = zip(*trayectoria)
            linea.set_data(tx, ty)
            punto.set_data([tx[-1]], [ty[-1]])
        else:
            linea.set_data([], [])
            punto.set_data([], [])

        obj_xy = objetivo_xy()
        if obj_xy is not None:
            meta.set_data([obj_xy[0]], [obj_xy[1]])
            if cop is not None:
                union.set_data([obj_xy[0], cop[0]], [obj_xy[1], cop[1]])
            else:
                union.set_data([], [])
        else:
            meta.set_data([], [])
            union.set_data([], [])

        # Textos
        if o in CELDAS:
            modo = f"PRUEBA: pesa de {W:.2f} kg sobre la esquina C{o}"
        elif o == 5:
            modo = f"PRUEBA: pesa de {W:.2f} kg en el CENTRO"
        else:
            modo = "MODO PERSONA"
        estcap = " ".join(f"C{i}:{'ok' if i in capturas else '--'}" for i in CELDAS)
        calst = ("ON" if cal["activa"] else "OFF") if cal["A"] is not None else "sin calibración"
        txt1.set_text(f"{modo} | CAL {calst} | recorte {'ON' if estado['recortar'] else 'OFF'}"
                      f" | capturas {estcap}")

        l2 = f"Total {total:.2f} kg"
        ref_peso = W if o is not None else args.peso_persona
        if ref_peso:
            l2 += f" ({100 * total / ref_peso:.0f}% del peso)"
        if cop is not None:
            l2 += f" | COP x {cop[0]:.1f}  y {cop[1]:.1f} cm"
            if obj_xy is not None:
                err = float(np.hypot(cop[0] - obj_xy[0], cop[1] - obj_xy[1]))
                l2 += f" | error {err:.1f} cm"
        else:
            l2 += " | sin carga suficiente"
        txt2.set_text(l2)

        l3 = ""
        if cop is not None and o is None and total > 0:
            fu = np.clip(f, 0, None) if estado["recortar"] else f
            tt = fu.sum()
            der = 100 * fu[xs > 0].sum() / tt
            ade = 100 * fu[ys > 0].sum() / tt
            l3 = (f"Izquierda/Derecha {100 - der:.0f}/{der:.0f} %   "
                  f"Atrás/Adelante {100 - ade:.0f}/{ade:.0f} %")
            if abs(cop[0]) > mx or abs(cop[1]) > my:
                l3 += "   FUERA DE LA PLATAFORMA (hay una celda negativa)"
        txt3.set_text(l3)

    anim = FuncAnimation(fig, actualizar, interval=50, cache_frame_data=False)

    try:
        plt.show()
    finally:
        detener.set()
        archivo.close()
        f_cap.close()
        ser.close()
        print(f"Datos guardados en {nombre}")


if __name__ == "__main__":
    main()