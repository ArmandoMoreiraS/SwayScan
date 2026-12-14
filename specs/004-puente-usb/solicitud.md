# Solicitud (2026-12-13)

> "si, dale y deja todo armado para recibir la data, hacer los calculos y mostrar en el front el plot
> ya conoces el flujo y autorizo que lo completes automaticamente por esta vez por favor"

Contexto: el firmware `firmware/swayscan/` (variante `usb`, `swayscan-fw-0.2-usb`) ya está subido a la ESP32 y pasó
`probar_usb.py` (2026-12-13: presentación 1.0, tara en 3.0 s, 31 muestras a 10.05 Hz, sin errores). Falta el puente de
la PC que reenvía el JSON por Serial (COM3, 115200, una línea por mensaje) al WebSocket `/ws/dispositivo` del backend,
según el protocolo descrito en `firmware/swayscan/README.md` (etapa 1).
