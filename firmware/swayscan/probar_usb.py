"""Prueba de la etapa 1 (variante usb) sin backend: habla el contrato por Serial.

Hace: presentar -> tarar -> iniciar -> N segundos de muestras -> detener,
y verifica formato, frecuencia y continuidad de seq. Requiere: pip install pyserial

    python probar_usb.py --puerto COM3 --segundos 3
"""
import argparse
import json
import time
import uuid

import serial

CELDAS = ("C1", "C2", "C3", "C4")
MIN_24, MAX_24 = -8_388_608, 8_388_607


def leer_mensaje(puerto, espera_s):
    """Devuelve el siguiente mensaje JSON (dict) o None; imprime las líneas '#'."""
    limite = time.monotonic() + espera_s
    while time.monotonic() < limite:
        linea = puerto.readline().decode("utf-8", errors="replace").strip()
        if not linea:
            continue
        if linea.startswith("#"):
            print("   ", linea)
            continue
        try:
            return json.loads(linea)
        except json.JSONDecodeError:
            print("   linea no JSON:", linea)
    return None


def enviar(puerto, mensaje):
    puerto.write((json.dumps(mensaje) + "\n").encode())


def esperar_tipo(puerto, tipo, espera_s):
    limite = time.monotonic() + espera_s
    while time.monotonic() < limite:
        m = leer_mensaje(puerto, limite - time.monotonic())
        if m and m.get("tipo") == tipo:
            return m
    return None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--puerto", default="COM3")
    p.add_argument("--segundos", type=float, default=3.0)
    args = p.parse_args()

    with serial.Serial(args.puerto, 115200, timeout=0.2) as puerto:
        time.sleep(2.0)  # el CP2102 reinicia el ESP32 al abrir el puerto
        puerto.reset_input_buffer()

        enviar(puerto, {"tipo": "presentar"})
        pres = esperar_tipo(puerto, "presentacion", 3)
        print("presentacion:", pres)
        assert pres and pres.get("contrato") == "1.0" and pres.get("origen") == "real", "presentacion invalida"

        enviar(puerto, {"tipo": "tarar", "id": "c1", "lecturas": 30})
        t0 = time.monotonic()
        tara = esperar_tipo(puerto, "respuesta", 5)
        print(f"tara ({time.monotonic() - t0:.1f} s):", tara)

        prueba_id = str(uuid.uuid4())
        enviar(puerto, {"tipo": "iniciar", "id": "c2", "prueba_id": prueba_id})
        print("iniciar:", esperar_tipo(puerto, "respuesta", 2))

        muestras = []
        fin = time.monotonic() + args.segundos
        while time.monotonic() < fin:
            m = leer_mensaje(puerto, fin - time.monotonic())
            if m and m.get("tipo") == "muestra":
                muestras.append((time.monotonic(), m))

        enviar(puerto, {"tipo": "detener", "id": "c3", "prueba_id": prueba_id})
        resp = None
        while True:  # pueden quedar muestras en tránsito antes de la respuesta
            m = leer_mensaje(puerto, 2)
            if m is None or m.get("tipo") == "respuesta":
                resp = m
                break
        print("detener:", resp)

    # --- verificación ---
    print(f"\nmuestras recibidas: {len(muestras)}")
    errores = []
    for i, (_, m) in enumerate(muestras):
        if m.get("seq") != i:
            errores.append(f"seq {m.get('seq')} esperado {i}")
        if m.get("prueba_id") != prueba_id:
            errores.append(f"prueba_id distinto en seq {m.get('seq')}")
        crudo = m.get("celdas_crudo", {})
        if set(crudo) != set(CELDAS) or not all(
            isinstance(crudo[c], int) and MIN_24 <= crudo[c] <= MAX_24 for c in CELDAS
        ):
            errores.append(f"celdas_crudo invalido en seq {m.get('seq')}: {crudo}")
    if len(muestras) >= 2:
        hz = (len(muestras) - 1) / (muestras[-1][0] - muestras[0][0])
        print(f"frecuencia medida en la PC: {hz:.2f} Hz")
        print("primera:", muestras[0][1]["celdas_crudo"])
        print("ultima: ", muestras[-1][1]["celdas_crudo"])
    print("errores:", errores[:10] if errores else "ninguno")


if __name__ == "__main__":
    main()
