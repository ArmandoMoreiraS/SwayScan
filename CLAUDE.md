# CLAUDE.md — Instrucciones para Claude en este repositorio

> Este archivo lo lee Claude Code al iniciar cada sesión. La política completa
> para personas está en [GOBERNANZA_IA.md](GOBERNANZA_IA.md).

## Contexto persistente (leer siempre)

@docs/contexto/constitucion.md
@docs/contexto/estado.md

- Decisiones técnicas: `docs/contexto/decisiones.md` · Specs: `specs/NNN-slug/` · Contratos: `docs/contratos/`.
- **Flujo de trabajo (Spec Driven Development):** `/spec` → `/planificar` → `/implementar`. `/contexto` para retomar.
  No se implementan features sin spec aprobada (ver Constitución, principio I).

## Contexto del proyecto

Proyecto de tesis: plataforma de 4 celdas de carga (HX711) con ESP32 para medir
peso y validar el **centro de presión (COP)**.

| Archivo | Qué es |
|---|---|
| `firmware/esp32code/esp32code.ino` | Firmware ESP32: lee 4 celdas y envía CSV por Serial (115200 baudios) |
| `firmware/esp32code/apwifieeprommode.h` | Modo punto de acceso WiFi + guardado de credenciales en EEPROM |
| `backend/plotter de señal.py` | Prototipo: lee el Serial, grafica el COP con matplotlib, calibra y guarda capturas (referencia, no es la app) |
| `backend/app/` | API FastAPI + WebSocket, adquisición, ML (ONNX) |
| `frontend/` | App Angular |

El sketch de Arduino debe vivir en una carpeta con su mismo nombre (`firmware/esp32code/`); no moverlo fuera de ella.

Formato Serial (contrato entre firmware y script, **no cambiarlo sin actualizar ambos lados**):
`tiempo_ms,celda1_kg,celda2_kg,celda3_kg,celda4_kg,total_kg`. Las líneas que empiezan con `#` son comentarios.

Montaje (vista superior): `C3 C2 / C4 C1`.

## Reglas para Claude

1. **Idioma:** responder, comentar código y nombrar variables en español, como el código existente.
2. **Constantes de calibración intocables:** no modificar `factorCal1..4`, pines `DOUT_*`/`SCK_*`
   ni `POSICIONES` salvo petición explícita. Son valores medidos físicamente.
3. **Cambios mínimos y explicados:** antes de editar, decir qué se va a cambiar y por qué.
   No reescribir ni reformatear archivos completos.
4. **No inventar resultados:** nunca generar datos de medición, gráficas o cifras como si fueran
   experimentales. Si se necesitan datos de ejemplo, marcarlos claramente como *SIMULADOS*.
5. **Texto de la tesis:** Claude puede revisar, sugerir y explicar, pero no redactar capítulos
   completos para entregarlos como propios (ver sección de integridad académica en `GOBERNANZA_IA.md`).
6. **Secretos:** no leer, imprimir ni copiar contraseñas WiFi u otras credenciales. No subir
   código ni datos del proyecto a servicios externos.
7. **Hardware:** Claude no puede probar en la placa. Indicar siempre qué debe verificar la persona
   en el hardware real después de un cambio en el firmware.
8. **Registro:** al terminar un cambio relevante, proponer la línea para la bitácora de uso de IA
   en `GOBERNANZA_IA.md`.

## Flujo de git

- `main`: solo versiones estables. No hacer commits directos en `main`.
- `develop`: rama de trabajo. Los cambios se integran aquí.
- Claude no hace `push` ni `merge` a `main` sin pedirlo explícitamente.

## Comandos útiles

```bash
python -m pip install pyserial matplotlib numpy
python "backend/plotter de señal.py" --puerto COM3 --peso-prueba 9.07
python -m py_compile "backend/plotter de señal.py"   # verificación de sintaxis sin hardware
```

El firmware se compila y sube desde Arduino IDE (placa: ESP32 DevKit 38 pines, librería HX711).
Cerrar el Monitor Serie antes de ejecutar el script de Python.
