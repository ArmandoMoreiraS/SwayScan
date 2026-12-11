---
name: spec
description: Fase 1 de SDD en SwayScan. Convierte la descripción de una feature en specs/NNN-slug/spec.md usando el agente spec-writer (Opus).
argument-hint: <descripción de lo que se quiere implementar>
disable-model-invocation: true
---

# /spec — Especificar una feature

Descripción de la persona:

$ARGUMENTS

## Pasos
1. Lee `docs/contexto/estado.md`. Si hay una feature en curso sin cerrar, avisa antes de abrir otra.
2. Calcula el siguiente número: mayor `NNN` en `specs/` + 1 (empieza en `001`). Elige un `slug` corto en kebab-case.
3. Crea `specs/NNN-slug/` y guarda la descripción literal en `specs/NNN-slug/solicitud.md`.
4. Invoca el agente **spec-writer** (Agent tool, `subagent_type: spec-writer`) pasándole la ruta de la carpeta,
   la descripción y cualquier aclaración dada en la conversación.
5. Muestra a la persona el resumen y **todas** las preguntas `[ACLARAR]`. Resuélvelas con ella; con sus
   respuestas, actualiza la spec (puedes volver a invocar spec-writer).
6. Cuando no queden `[ACLARAR]` y la persona apruebe, cambia el estado de la spec a `Aprobada`.
7. Actualiza `docs/contexto/estado.md` (feature activa, fase `spec`, siguiente paso `/planificar NNN`).

No escribas código en esta fase.
