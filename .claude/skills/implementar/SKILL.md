---
name: implementar
description: Fase 3 de SDD en SwayScan. Ejecuta las tareas de tasks.md delegando el código al agente implementer (Haiku) y verificando cada una.
argument-hint: <NNN de la spec> [ids de tareas, p. ej. T03 T04]
disable-model-invocation: true
---

# /implementar — Implementar tareas

Argumentos: `$ARGUMENTS` (spec NNN y, opcionalmente, ids de tareas; sin ids = siguientes tareas pendientes).

## Pasos
1. Verifica que estás en la rama `develop` (o una rama `feature/NNN-slug` creada desde ella). Nunca en `main`.
2. Lee `specs/NNN-*/tasks.md` y toma las tareas pendientes en orden, respetando dependencias.
3. Para cada tarea (o grupo marcado `[P]`, que pueden ir en paralelo), invoca el agente **implementer**
   (Agent tool, `subagent_type: implementer`) pasándole: ruta de tasks.md, id(s) de la tarea y ruta del plan.
4. Al volver, **verifica tú** (no te fíes solo del reporte): revisa el diff, corre el criterio de "hecho".
   Si falla, devuelve la tarea al implementer con el error concreto (máx. 2 reintentos; luego escala a la persona).
5. Marca la tarea `[x]` en tasks.md y actualiza `docs/contexto/estado.md`.
6. Al terminar el lote: resume lo hecho, qué debe probarse en hardware real (si aplica) y propone un mensaje de
   commit. **No hagas commit ni push sin que la persona lo pida.**
7. Si todas las tareas están hechas, comprueba los criterios de aceptación de la spec, marca la spec como
   `Implementada` y añade una línea a la bitácora de `GOBERNANZA_IA.md`.
