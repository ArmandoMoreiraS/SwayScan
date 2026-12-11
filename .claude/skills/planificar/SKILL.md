---
name: planificar
description: Fase 2 de SDD en SwayScan. A partir de una spec aprobada, sondea el proyecto y genera plan.md y tasks.md con el agente planner (Sonnet).
argument-hint: <NNN de la spec>
disable-model-invocation: true
---

# /planificar — Planificar una spec

Spec: `$ARGUMENTS` (si está vacío, usa la feature activa de `docs/contexto/estado.md`).

## Pasos
1. Localiza `specs/NNN-*/spec.md`. Verifica que su estado sea `Aprobada` y que no tenga `[ACLARAR]`.
   Si no, detente y dilo.
2. Invoca el agente **planner** (Agent tool, `subagent_type: planner`) con la ruta de la carpeta de la spec.
3. Revisa el resultado: cada `RF-xx` debe estar cubierto por al menos una tarea, y el plan no debe violar
   la constitución. Si falla algo, pide al planner que lo corrija.
4. Presenta a la persona: enfoque, tareas (ids + título) y decisiones propuestas. Espera su aprobación.
5. Al aprobarse: registra las decisiones aceptadas en `docs/contexto/decisiones.md`, y actualiza
   `docs/contexto/estado.md` (fase `plan`, siguiente paso `/implementar NNN`).

No escribas código en esta fase.
