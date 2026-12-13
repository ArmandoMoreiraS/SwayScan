# Enmienda propuesta a la spec 002 — lecturas crudas del HX711

- **Estado:** Aprobada (2026-12-12). Aplicada a `specs/002-adquisicion-control/spec.md`; decisión D-009; constitución v1.1.
- **Fecha:** 2026-12-12
- **Origen:** spec 003 (calibración por software con malla de 9 posiciones), decisión de la persona del 2026-12-12:
  "la spec 002 se ajusta antes para que el contrato use valores crudos".
- **Este documento no modifica** `specs/002-adquisicion-control/*` ni `docs/contratos/esp32-backend-v1.md`: lista los cambios
  exactos aprobados. La §2 ya está aplicada a la spec 002 (2026-12-12); los contratos, `plan.md` y `tasks.md` se ajustan
  en fases posteriores.

> **Aviso:** según `specs/002-adquisicion-control/tasks.md`, las tareas T01–T30 están marcadas `[x]` (código sin commit en
> `develop`) y solo falta T31 (verificación E2E). La enmienda implica **retrabajo de código ya escrito**, no solo de documentos.

## 0. Motivo
La calibración pasa al backend (spec 003): un factor por celda en el firmware no corrige la pérdida de carga dependiente de la
posición, y los datos crudos deben guardarse sin modificar para poder recalcular con otra calibración (Constitución IV).
Por tanto el dispositivo envía **lecturas crudas del HX711** y no aplica ni factor ni tara.

## 1. Cambios en la constitución (prerrequisito)
- Principio II: "El firmware solo adquiere y envía lecturas **calibradas** de cada celda" → "El firmware solo adquiere y envía
  lecturas **crudas** de cada celda (cuentas del HX711, sin factor ni tara); la calibración y el cero se aplican en el backend".
- Requiere nueva entrada en `docs/contexto/decisiones.md` (p. ej. D-009) y subir la constitución a **v1.1**.
- La D-009 debe además **reemplazar el punto 4 de D-008** (`celdas_kg {C1..C4}` → `celdas_crudo {C1..C4}`).

## 2. Cambios en `specs/002-adquisicion-control/spec.md`

| Lugar | Texto actual (resumen) | Texto nuevo propuesto |
|---|---|---|
| §1 Objetivo | "muestras de los 4 canales a 10 Hz" | "muestras con las **lecturas crudas** de los 4 canales a 10 Hz (la conversión a kg es de la 003)" |
| §2 No incluye | "Calibración física y gestión de calibraciones; no se modifica ningún factor de calibración." | "Calibración, conversión de crudos a kg y gestión de calibraciones (spec 003); el dispositivo no aplica factores ni tara." |
| RF-02 | Presentación con `calibracion` (identificador; el simulador envía `SIMULADO`). | "**Presentación:** al conectarse, el primer mensaje del dispositivo informa: versión del contrato, versión del firmware (o del simulador) y **origen de los datos** (`real`/`simulado`). **No** informa calibración: el dispositivo no calibra. El backend no considera conectado a un dispositivo hasta recibirla." Criterio: se elimina "y calibración `SIMULADO`". |
| RF-04 | "las **4 lecturas calibradas en kg con 3 decimales**" | "las **4 lecturas crudas del HX711** identificadas por celda (C1..C4, montaje `C3 C2 / C4 C1`), como **enteros con signo de 24 bits** (−8 388 608 … 8 388 607), **sin tara ni factor aplicados**". Criterio: "…cada una los incluye como enteros". |
| RF-06 | Para `tarar`, la respuesta indica cuándo ha terminado. | Añadir: "Para `tarar`, la respuesta `terminado` incluye el **vacío medido**: la media de las lecturas crudas de cada celda y el número de lecturas promediadas (ver RF-15)." (Alternativa A aprobada, ver §5) |
| RF-14 (a) | dispositivo: "…origen, **calibración usada**, desde cuándo y hora de la última tara" | "…origen, desde cuándo, hora de la última tara y **vacío de la última tara** (cuentas por celda)". La calibración vigente se añade al estado en la 003. |
| RF-15 | "para dejar las celdas en cero"; el backend registra la hora de la última tara. | "**Tarar por REST:** el backend pide al dispositivo medir el **vacío** (la plataforma descargada) y recibe las medias crudas por celda; el dispositivo **no** guarda ni resta ese valor. El backend registra la hora y el vacío de la última tara (en memoria en la 002; persistido como *cero* en la 003) y los devuelve en la respuesta REST." Resto del requisito (no con prueba activa, no sin dispositivo) igual. |
| RF-18 | Inválida: campos ausentes, no numéricos o no finitos, nº de canales ≠ 4, origen distinto. "No se validan rangos físicos." | Añadir: "o valores que **no sean enteros** o estén **fuera del rango de 24 bits con signo** (es el tipo de dato del HX711, no un rango físico)". Criterio: "una muestra con valor decimal (p. ej. `1.5`) o 8 388 608 se cuenta como inválida; un entero negativo dentro del rango es válido". La marca de saturación es de la 003. |
| RF-26 | Registro con "**calibración usada** (identificador de la presentación)". | "**calibración usada**: la asigna el **backend** (no viene del dispositivo). En la 002: `SIMULADO` si el origen es `simulado` y `sin_calibracion` si es `real`. La 003 la sustituye por la referencia a la calibración vigente y añade la referencia al cero." (Aprobado, ver §5) |
| RF-29 | Simulador se presenta con "calibración `SIMULADO`". | "se presenta con origen `simulado` y una versión de firmware que lo identifica como simulador; envía crudos enteros y responde a `tarar` con un vacío SIMULADO". |
| RF-30 | Forma de la señal configurable, SIMULADA. | Añadir: "la señal se genera en kg SIMULADOS y se transforma a cuentas con un cero y una sensibilidad por celda SIMULADOS (con signos distintos), documentados; la 003 amplía esta mecánica (pérdida dependiente de la posición, pesa virtual)". |
| RF-35 | Iniciar → registro con "calibración" y marca SIMULADO; F07 comprueba `calibracion "SIMULADO"` en el estado. | El registro tiene `calibracion = SIMULADO` asignada por el backend; el estado ya no tiene `dispositivo.calibracion`; se añade comprobación de muestra con decimal / fuera de rango → inválida y de tarar → vacío devuelto. |
| RNF-13 | "kg con 3 decimales en las 4 celdas, como el Serial v1." | "Lecturas crudas: enteros con signo de 24 bits por celda. La conversión a kg (3 decimales) es de la 003. El Serial v1 (depuración) no cambia." |
| §6 | Nota: el firmware envía kg y total a 5 Hz. | "el firmware actual envía kg y total a 5 Hz; la 006 debe enviar crudos a 10 Hz según el contrato". Añadir: "**ESP32↔backend v1.0 redefinido antes de su integración** (enmienda 003)". |
| §9 decisiones 10 y 13 | 10: 3 decimales en kg. 13: calibración como identificador en la presentación. | Añadir fila 22: "Enmienda 003 (2026-12-12): lecturas crudas enteras de 24 bits; la presentación no lleva calibración; `tarar` devuelve el vacío; el backend asigna la calibración del registro. Reemplaza las decisiones 10 y 13." |

## 3. Cambios en `docs/contratos/esp32-backend-v1.md`

| Sección | Cambio |
|---|---|
| Cabecera / versión | **Se mantiene 1.0** (aprobado, §5): el contrato no se ha integrado ni lo usa ningún firmware; se anota en "Cambios" que se redefinió antes de su integración. |
| §3.1 `presentacion` | Eliminar la fila `calibracion` y quitarla del ejemplo. Texto: "El dispositivo no calibra ni conoce la calibración; la asigna el backend." Si un dispositivo antiguo la envía, se ignora (campos desconocidos). |
| §3.2 `muestra` | `celdas_kg` → **`celdas_crudo`**: "Exactamente las claves `C1`, `C2`, `C3`, `C4` (montaje `C3 C2 / C4 C1`). Valores **enteros** con signo de 24 bits del HX711, en el rango **−8 388 608 … 8 388 607**, tal como los entrega el conversor: **sin tara, sin factor, sin promediar**: una conversión del HX711 por muestra (aprobado, §5). El signo depende del cableado de cada celda. El backend no valida rangos físicos." Ejemplo SIMULADO con enteros, p. ej. `"celdas_crudo":{"C1":812345,"C2":-402210,"C3":1203456,"C4":-95321}`. Mantener: sin campo `total`. |
| §3.3 `respuesta` | Para `tarar` con `resultado = "terminado"`, añadir campos obligatorios: `vacio_crudo` (objeto `C1..C4`, media de las lecturas en cuentas, número con decimales) y `lecturas` (int ≥ 1, cuántas lecturas se promediaron por celda). El número de lecturas / duración del vacío no lo fijó la aprobación: queda para el plan de la enmienda (propuesta: lo fija el backend en el comando, dentro de la espera de `tarar` de RNF-04). Una respuesta `terminado` sin esos campos se trata como `rechazado`. |
| §4 comandos | `tarar`: "pide al dispositivo medir el vacío y devolver sus medias crudas. El dispositivo **no** guarda ni aplica la tara." Opcional: campo `lecturas` en el comando. Revisar la espera de 5 s según el número de lecturas (a 10 SPS, 41 lecturas ≈ 4 s). |
| §6 reglas | Estructura inválida: añadir "valor no entero o fuera de −8 388 608 … 8 388 607". |
| §8 Cambios | Entrada: "1.0 (2026-12-12, redefinida antes de su integración por la enmienda de la spec 003): `celdas_kg` → `celdas_crudo` (enteros de 24 bits), se elimina `presentacion.calibracion`, `tarar` devuelve `vacio_crudo` y `lecturas`." |

Contrato **REST v1.1** (`docs/contratos/rest-v1.md`, también sin integrar): `POST /dispositivo/tarar` devuelve además
`vacio_crudo` y `lecturas`; `GET /estado` elimina `dispositivo.calibracion` y añade `dispositivo.ultimo_vacio`; el objeto
prueba mantiene `calibracion` (asignada por el backend).

## 4. Impacto en `plan.md` y `tasks.md` de la 002 (general)
- **plan.md:** §3.1 (mensajes y ejemplos: `celdas_crudo`, sin `calibracion` en la presentación, respuesta de `tarar` con vacío),
  §3.2 (REST: estado y tarar), §3.3 (la columna `calibracion` la rellena el backend; si la migración 0001 ya se aplicó en algún
  volumen local, decidir entre recrear el volumen —solo hay datos SIMULADOS— o añadir una migración nueva, nunca editar en
  silencio una ya aplicada), dataclasses `Presentacion` (sin `calibracion`) y `MuestraDisp` (`celdas_crudo: dict[str, int]`),
  reglas de validación (enteros, rango 24 bits), señal SIMULADA del simulador (kg SIMULADOS → cuentas con cero y sensibilidad
  SIMULADOS), tabla de comprobaciones F07/F09 y nuevas filas (inválidas por decimal/rango, vacío de la tara), §6 decisión 4 → D-009.
- **tasks.md:** como T01–T30 están hechas, se recomienda **añadir tareas de enmienda** (T32+) en lugar de desmarcar las
  existentes, que afectan a: contrato ESP32↔backend (T01) y REST (T02); tests e implementación de mensajes del dispositivo
  (T04/T05); servicio de pruebas: presentación, estado, tarar con vacío, calibración asignada por el backend (T08–T11);
  repositorio/migración si cambia la columna (T03/T14); API REST (T15/T16); WebSocket del dispositivo (T17/T18); simulador
  (T22/T23); verificación (T26–T28) y README (T30). Después, T31 (verificación E2E) se ejecuta sobre la versión enmendada.
- **Firmware:** sin cambios en la 002 (la 006 implementará los crudos). La persona debe tener en cuenta que, con este contrato,
  los `factorCal1..4` del sketch dejarán de usarse en el canal WebSocket (siguen valiendo para el Serial de depuración);
  no se modifican.

## 5. Respuestas de la persona (2026-12-12)
1. **Versión del contrato ESP32↔backend:** se mantiene en **1.0**, redefinido antes de su integración (se anota en "Cambios").
2. **Vacío para la tara:** **alternativa A**. `tarar` devuelve `vacio_crudo` (media cruda por celda C1..C4) y `lecturas`;
   el dispositivo no guarda ni aplica la tara.
3. **Muestra:** **una conversión del HX711 por muestra**, sin promediar en el firmware.
4. **Calibración del registro en la 002:** la asigna el backend: `SIMULADO` si el origen es `simulado` y `sin_calibracion`
   si es `real`, hasta que la 003 la sustituya por la calibración vigente.
