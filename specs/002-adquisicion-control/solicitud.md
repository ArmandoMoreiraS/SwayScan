# Solicitud — Spec 002 adquisicion-control

- **Fecha:** 2026-12-12

## Descripción literal

002 adquisicion-control: WebSocket del backend al que se conecta el ESP32 (contrato ESP32↔backend v1: muestras de 4 canales a 10 Hz y comandos iniciar/detener/tarar); REST para que el frontend inicie y detenga una prueba; estado de prueba activa y descarte de muestras sin prueba; PostgreSQL crea el registro mínimo de la prueba con UUID (D-006) y se fijan las migraciones; simulador del ESP32 con datos SIMULADOS; script de verificación automática de extremo a extremo con Docker que Claude pueda ejecutar.

## Aclaraciones dadas en la conversación
- Hoja de ruta: 001 infra-base (implementada) → **002** → 003 calculo-cop → 004 plotter-cop → 005 persistencia-series → 006 firmware-wifi-ws.
- D-006: sin login todavía; Postgres solo crea el registro mínimo de la prueba (UUID) al pulsar Iniciar.
- La spec 001 dejó pendiente para esta spec la herramienta y convención de migraciones de PostgreSQL.
- La persona quiere que las verificaciones con Docker (como T16 de la 001) las pueda ejecutar Claude automáticamente.
  Los permisos de Claude bloquean `curl`; la idea es un script único que la persona autorice explícitamente
  (p. ej. `Bash(python scripts/verificar_entorno.py:*)`).
