# Solicitud — Spec 003

**Fecha:** 2026-12-12

## Descripción literal de la persona

> calibración por software con malla de 9 puntos

## Contexto acordado en la conversación (2026-12-12)

- La persona preguntó: "¿y si pasamos únicamente tratando de igualar? y tener la data por código validar
  y hacer ajustes de ser necesarios??" → corregir por software lo que la mecánica no deja perfecto.
- Propuesta aceptada (resumen):
  1. El ESP32 envía las lecturas **crudas** del HX711; la conversión a kg y la corrección ocurren en el backend.
  2. Calibración con la pesa en una **malla de 9 posiciones** (3×3) + **posiciones extra solo para validar**.
  3. Corrección dependiente de la posición (no basta un factor por celda).
  4. Criterios de aceptación definidos de antemano; si no se cumplen, la calibración se rechaza.
  5. Validación con una persona de peso conocido (carga grande).
  6. Recalibrar si se mueve la plataforma; validación rápida antes de cada sesión.
- Decisiones de la persona:
  - La spec 002 (plan aprobado, sin implementar) se **ajusta antes** para que el contrato use valores crudos.
  - Esta spec va como **003, antes del cálculo de COP**; las demás se renumeran.
