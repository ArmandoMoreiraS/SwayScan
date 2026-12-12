# Solicitud — Spec 001 infra-base

- **Fecha:** 2026-12-12

## Descripción literal

001 infra-base: docker compose con backend FastAPI, frontend Angular, MongoDB y PostgreSQL; un comando levanta todo; configuración en .env con .env.example; bases de datos no expuestas; proxy TLS queda para una spec posterior. Contexto acordado: roadmap de specs 001 infra-base → 002 adquisicion-control (WS ESP32, REST iniciar/detener, simulador SIMULADO) → 003 calculo-cop → 004 plotter-cop (trayectoria X-Y y X/Y vs tiempo) → 005 persistencia-series (Mongo) → 006 firmware-wifi-ws. Decisión (a): PostgreSQL crea solo el registro mínimo de la prueba (UUID) al pulsar Iniciar; el login queda como excepción temporal registrada en decisiones.md hasta una spec posterior de login/roles.

## Pedido inicial de la persona (contexto)

> armemos un front y un back para enviar una señal a la esp32 de empezar a mandar datos, recibir los datos,
> guardarlos en mongodb, visualizarlos en el front como plotter. Empecemos a separar las specs de cada funcionalidad.

## Aclaraciones dadas en la conversación
- Plotter: trayectoria COP (X-Y) y COP X / Y vs tiempo (afecta a specs 003 y 004, no a esta).
- Orden de specs: infra → backend + simulador → COP → front → Mongo → firmware.
- Login/IDs: opción (a) — Postgres registra solo la prueba mínima con UUID; login como excepción temporal.
