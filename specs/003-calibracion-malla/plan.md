# Plan 003 — Calibración por software con malla de 9 posiciones

- **Spec:** [spec.md](spec.md) (aprobada 2026-12-12)
- **Fecha:** 2026-12-12
- **Estado:** propuesto, pendiente de aprobación de la persona (las decisiones de §6 requieren su visto bueno)

## 1. Enfoque
- **Todo el cálculo vive en un paquete de funciones puras `backend/app/analysis/`** (constitución V): geometría y umbrales, cero, conversión
  crudos → (kg, COP), evaluación de capturas, ajuste, métricas y criterios. Solo usa `numpy` (ya en `requirements.txt`, licencia BSD-3) y la
  biblioteca estándar; **sin dependencias nuevas** (RNF-08). Se prueba con `pytest` sin Docker ni hardware y es lo que usarán después el
  cálculo del COP y el entrenamiento.
- **Modelo de calibración (decisión D-010.1):** `polinomio_posicion_v1`, un modelo en tres etapas, todas por mínimos cuadrados lineales (`numpy.linalg.lstsq`):
  1. una **sensibilidad por celda** (con signo) ajustada con la estática ideal de una placa rígida sobre 4 apoyos;
  2. una **corrección polinómica (grado 2) del peso total** en función de la posición estimada del COP;
  3. una **corrección afín del COP** (x e y) en función de la posición estimada.
  Con 9 puntos de ajuste quedan 6 + 3 + 3 parámetros libres de corrección más las 4 sensibilidades. Es el mínimo que corrige la pérdida de carga
  que depende de la posición (RF-18) sin pasar a modelos no lineales; el tipo y la versión del ajuste quedan en la ficha, de modo que otro tipo es una
  calibración nueva y no un cambio de esquema. Un factor fijo por celda (etapa 1 sola) es la **línea base** que las pruebas usan para demostrar RF-18.
  Se comprobó la viabilidad con un experimento desechable (fuera del repositorio) con una mecánica inventada: con pérdida de centro +15 % y +21 %, el modelo
  deja error de peso < 1 % y de COP < 0.2 mm en los 5 puntos de validación, mientras que el factor por celda da 7 – 15 %. **No se ha probado con datos reales**
  (riesgo R1 y R2).
- **Kg equivalentes (decisión D-010.2):** antes de que exista el ajuste, las reglas de RF-12 y el chequeo de "celda que no responde" usan una
  **sensibilidad aproximada por celda** (cuentas/kg, con signo) que se entrega **al iniciar la calibración** (cuerpo de `POST /calibraciones`) y **se guarda en la
  calibración**. El backend no trae valores propios para el origen `real`: la persona los obtiene de sus propias calibraciones (los factores del firmware están en
  el orden de 10⁴ cuentas/kg con signos mixtos; no se copian cifras al código). Para el simulador, el script usa las constantes SIMULADAS del simulador.
  La validación rápida usa la sensibilidad **ajustada** de la calibración vigente.
- **Un solo servicio nuevo `ServicioCalibracion`** (`backend/app/acquisition/calibracion.py`), con el mismo estilo que `ServicioPruebas`: lógica + `asyncio`,
  repositorio `RepoCalibraciones` inyectado (síncrono, vía `asyncio.to_thread`, `psycopg 3` sin ORM como D-008), sin Docker en las pruebas. Conduce los
  procedimientos (calibración y validación rápida) con una máquina de estados pura (`domain/procedimiento.py`) y pide cada captura a `ServicioPruebas`.
- **Capturas = adquisiciones (spec §6):** `ServicioPruebas` gana `capturar(duracion_s) -> Captura`: manda `iniciar` con un UUID, junta las muestras válidas
  durante `duracion_s` (4 s), manda `detener` y devuelve las lecturas **crudas individuales**. Reutiliza `_ocupado`, `_enviar_comando` y `SeguimientoPrueba` (conteo de
  secuencia). Mientras haya prueba, captura o procedimiento en curso no se inicia otra cosa (spec §7): `ServicioPruebas._procedimiento` bloquea `iniciar`/`tarar`/vacío.
- **Persistencia:** migraciones SQL `0002` (tablas `ceros`, `calibraciones`, `validaciones_rapidas`) y `0003` (columnas nuevas en `pruebas`, sin tocar la 0001).
  Calibración y validación rápida **crean su fila al empezar** (estado `en_curso`; el id lo da PostgreSQL), conservan capturas en memoria y las escriben **una sola vez**
  al terminar o abandonar (una transacción; las capturas crudas van en `jsonb`, ~100 KB por calibración). Al arrancar, las filas `en_curso` pasan a `incompleta` (RF-15 y spec §7).
  Si PostgreSQL falla al terminar, el resultado queda en memoria y un reintento periódico lo guarda (spec §7). Inmutabilidad: el repositorio solo actualiza `vigente`, `en_duda`,
  `reemplazada_en`, `retirada_*` después de terminada.
- **Fuente de verdad en PostgreSQL, sin caché:** `iniciar` de una prueba y `GET /estado` consultan el contexto (vigente, última validación, último cero) con una sola consulta
  (`RepoCalibraciones.contexto()`); si PostgreSQL no responde, `iniciar` da `503 postgres_no_disponible` y `GET /estado` devuelve `calibracion.disponible = false` (tope de 1 s). Así la
  verificación puede borrar filas con SQL sin dejar una caché obsoleta.
- **Script de laboratorio** `scripts/calibrar_plataforma.py`: cliente REST con `urllib` (stdlib), pasos interactivos (espera Enter), y una función `ejecutar_procedimiento(...)`
  con "callbacks" que reutiliza la verificación E2E. Con `--simulado` arranca el simulador en el mismo proceso y mueve su pesa virtual en cada paso.
- **Simulador ampliado** (SIMULADO): `Mecanica` (cero, sensibilidad con signos, pérdida de centro, deriva, ruido, factor de celda) y pesa virtual (`colocar_pesa`, `colocar_persona`,
  `quitar_pesa`, `cambiar_mecanica`). El **comportamiento por defecto no cambia** (senoidal de la 002), para no tocar las 51 filas actuales.
- **Verificación E2E:** grupo nuevo `scripts/verificacion/grupo_calibracion.py` con filas `C01..C15`; se ejecuta después de los grupos de la 002 y borra al final lo que creó, restaurando la
  vigente previa. Cambios en lo existente: F09 acepta la etiqueta nueva de calibración (ver §4.1) y el orquestador amplía la limpieza y la duración máxima (decisión D-010.6).
- **No se tocan:** `firmware/`, `frontend/`, el contrato ESP32↔backend (sigue 1.0), `/ws/stream`, `/health`, la migración 0001, `.env*`.

## 2. Componentes afectados
| Capa | Archivo / módulo | Cambio |
|---|---|---|
| docs | `docs/contratos/rest-v1.md` | modificar: v1.2 (recursos, coordenadas, ficha, errores, "Cambios") |
| backend | `backend/migrations/0002_calibraciones.sql` | crear |
| backend | `backend/migrations/0003_pruebas_calibracion.sql` | crear |
| backend | `backend/app/analysis/__init__.py`, `geometria.py`, `cero.py`, `conversion.py`, `capturas.py`, `ajuste.py`, `evaluacion.py` | crear (puro) |
| backend | `backend/app/domain/procedimiento.py` | crear (máquina de pasos, pura) |
| backend | `backend/app/domain/prueba.py` | modificar: `SeguimientoPrueba` con `calibracion_id`, `cero_id`, `cero_usado` |
| backend | `backend/app/acquisition/servicio.py` | modificar: `capturar`, bloqueo por procedimiento, contexto de calibración en `iniciar`, `tarar` registra cero, vacío posterior |
| backend | `backend/app/acquisition/calibracion.py` | crear (`ServicioCalibracion`) |
| backend | `backend/app/infra/pruebas_repo.py` | modificar: `crear` con ids, `obtener`, `asociar_vacio_posterior` |
| backend | `backend/app/infra/calibraciones_repo.py` | crear (`RepoCalibracionesPostgres`) |
| backend | `backend/app/api/calibraciones.py` | crear (REST de calibración y validación rápida) |
| backend | `backend/app/api/pruebas.py` | modificar: `POST /pruebas/{id}/vacio`, `GET /estado` ampliado |
| backend | `backend/app/main.py` | modificar: servicio de calibración en `app.state`, reintento, huérfanas, router |
| backend | `backend/tests/*` | crear `test_geometria.py`, `test_conversion.py`, `test_capturas.py`, `test_ajuste.py`, `test_evaluacion.py`, `test_procedimiento.py`, `test_servicio_captura.py`, `test_servicio_contexto.py`, `test_servicio_calibracion.py`, `test_servicio_validacion_rapida.py`, `test_api_calibraciones.py`, `test_mecanica_simulada.py`, `mecanica_simulada.py`; modificar `falsos.py`, `conftest.py`, `test_api_pruebas.py`, `test_prueba.py` |
| scripts | `scripts/simulador_esp32.py` | modificar: mecánica SIMULADA y pesa virtual |
| scripts | `scripts/calibrar_plataforma.py` | crear |
| scripts | `scripts/verificacion/grupo_calibracion.py` | crear |
| scripts | `scripts/verificar_entorno.py`, `scripts/verificacion/grupo_flujo_a.py` | modificar: grupo nuevo, limpieza, duración, F09 |
| raíz | `README.md` | modificar: calibración, script y filas nuevas |
| firmware / frontend / contrato ESP32 | — | no se tocan |

## 3. Contratos

### 3.1 Geometría, formulas y modelo (todo puro, `backend/app/analysis/`)
**Coordenadas (RF-06):** origen en el centro de los 4 apoyos; apoyos a ±`SEMILADO_MM = 250` mm: C1 (+250, −250), C2 (+250, +250), C3 (−250, +250), C4 (−250, −250). +x hacia C1/C2, +y hacia C2/C3. AP = y, ML = x.
Con `u = x/250`, `v = y/250`, los **pesos estáticos** de una carga unitaria en (x, y) son:
```
φ1 = (1+u)(1−v)/4   φ2 = (1+u)(1+v)/4   φ3 = (1−u)(1+v)/4   φ4 = (1−u)(1−v)/4      (suman 1)
```
**Posiciones (RF-09, mm):** ajuste con la pesa `20lb`: `A1 (−200, 200)`, `A2 (0, 200)`, `A3 (200, 200)`, `A4 (200, 0)`, `A5 (0, 0)`, `A6 (−200, 0)`, `A7 (−200, −200)`, `A8 (0, −200)`, `A9 (200, −200)` (recorrido en serpentina).
Validación: `V1 (−100, 100)`, `V2 (100, 100)`, `V3 (100, −100)`, `V4 (−100, −100)` con `20lb`; `V5 (0, 0)` con `10lb`. Validación rápida (decisión D-010.3): `A5` (centro) y la diagonal C2–C4 `A3 (200, 200)` y `A7 (−200, −200)`, con `20lb`.
Pesas nominales (solo para el simulador y los ejemplos; la masa **verificada** la entrega la persona al crear la calibración): `20lb` = 9.072 kg, `10lb` = 4.536 kg.

**Umbrales (`Umbrales`, dataclass congelada, todos se guardan con cada calibración, RF-21):**
| Campo | Valor | Origen |
|---|---|---|
| `peso_pct` | 2.0 | RF-20 |
| `cop_mm` | 8.0 | RF-20 (D-010) |
| `persona_pct` | 2.0 | RF-20 |
| `dispersion_kg` | 0.05 | RF-12 |
| `deriva_kg` | 0.1 | RF-12 |
| `peso_minimo_cop_kg` | 2.0 | RF-07 |
| `celda_sin_respuesta_kg` | 1.0 | propuesta (D-010.3) |
| `lecturas_minimas` | 32 | propuesta (80 % de ≈ 40); sin ella la dispersión de una captura casi vacía no significa nada |
| `captura_s` | 4.0 | RF-11 |
| `tolerancia_colocacion_mm` | 5.0 | RF-09 |
| `antiguedad_cero_max_s` | 300 | RF-03 |
| `validez_validacion_h` | 12 | RF-31 |
| `repetibilidad_referencia_pct` | 0.5 | RNF-06 (solo documentación) |

**Cero (RF-02, RF-04):** `cero_desde_lecturas(lecturas)` = media por celda. `cero_efectivo(anterior, posterior=None)` → `(cero, "anterior"|"promedio")`; promedio = media aritmética celda a celda.
**Crudo → kg equivalentes:** `q_i = (c_i − z_i) / s_i` (con el signo de `s_i`); `Q = Σ q_i`.
**Posición estimada:** `x̂ = 250·(q1+q2−q3−q4)/Q`, `ŷ = 250·(q2+q3−q1−q4)/Q` (se cumple `x̂ = x` si `q_i ∝ φ_i`).
**Modelo `polinomio_posicion_v1`** (`Modelo`: `tipo`, `sensibilidad` {C1..C4}, `coef_peso` [6], `coef_x` [3], `coef_y` [3]). Con `u = clamp(x̂/250, −1.2, 1.2)`, `v = clamp(ŷ/250, −1.2, 1.2)` (el recorte evita que el polinomio se dispare con cargas casi nulas):
```
peso_kg = Q · (cw0 + cw1·u + cw2·v + cw3·u² + cw4·v² + cw5·u·v)
cop_x   = cx0 + cx1·u + cx2·v        cop_y = cy0 + cy1·u + cy2·v          (mm)
kg_celda_i = peso_kg · q_i / Q       (suman peso_kg)
```
Si `Q ≤ 0`: `peso_kg = Q`, `kg_celda_i = q_i`, COP no definido. Si `peso_kg < peso_minimo_cop_kg` (2 kg): COP **no definido** (`None`, sin error; RF-07). **Saturación (RF-08):** una celda con crudo `≤ −8 388 608` o `≥ 8 388 607` marca `saturada = True` y se lista en `celdas_saturadas`. Redondeo de salida (RNF-03): peso y kg por celda a 3 decimales, COP a 1 decimal; las métricas internas usan los valores **sin redondear**.
**Ajuste (RF-17, solo con las 9 posiciones `A1..A9`):** por cada posición `p`, `Δ_ip = media_carga_ip − cero_efectivo_ip` y `F_ip = masa_p·φ_i(x_p, y_p)`.
1. `s_i = Σ_p Δ_ip·F_ip / Σ_p F_ip²` (línea base "factor por celda": `coef_peso = [1,0,0,0,0,0]`, `coef_x = [0,250,0]`, `coef_y = [0,0,250]`, es decir `cop = x̂, ŷ`; es `modelo_por_celda`).
2. Con `q_ip = Δ_ip/s_i`: `x̂_p, ŷ_p`; `coef_peso = lstsq(M6, masa_p/Q_p)` con `M6 = [1,u,v,u²,v²,uv]` evaluado en `(x̂_p, ŷ_p)`.
3. `coef_x = lstsq([1,u,v], x_p)`, `coef_y = lstsq([1,u,v], y_p)`.
Rechazos del ajuste (`ErrorAjuste`): alguna `s_i` no finita o 0; matriz sin rango completo. **Celda que no responde (spec §7):** si para una celda `max_p |Δ_ip / s_aprox_i| < celda_sin_respuesta_kg` (1.0 kg) en las 9 posiciones, la calibración se rechaza con el criterio `celda_no_responde` (celda `Ci`) y no se ajusta.
**Captura válida (RF-12):** dispersión = desviación estándar muestral (ddof = 1) de la serie del **total en kg equivalentes** `T_t = Σ_i c_it / s_i`; motivos posibles: `saturacion`, `dispersion_excesiva` (> 0.05), `lecturas_insuficientes` (< 32 muestras válidas), y en el vacío posterior `deriva_excesiva`: `|Σ_i (media_vacio_post_i − media_vacio_ant_i) / s_i| > 0.1`. Una captura rechazada **no avanza** el paso; si la rechazada es `vacio_post` por deriva, la posición se repite desde su `vacio_ant` (se descartan sus 3 capturas). Las capturas rechazadas se anotan en la ficha (`rechazos`).
**Métricas (RF-19):** por posición de ajuste y de validación: `peso_kg`, `error_kg = peso − masa`, `error_pct = 100·error_kg/masa`, `cop_x_mm`, `cop_y_mm`, `error_cop_mm = hypot(cop − (x, y))` (se convierte la **media** de la captura con el cero efectivo de esa posición). Persona: `peso_referencia_kg`, `incertidumbre_kg` (0.1), `peso_kg`, `error_kg`, `error_pct`, `desplazamiento_cero` = `(vacio_post − vacio_ant)` por celda en cuentas y en kg equivalentes (con la sensibilidad ajustada) y su suma. Resumen por grupo: máximo y media de `|error_pct|` y de `error_cop_mm`.
**Criterios (RF-20):** `aceptada` si en **todas** las `V1..V5`: `|error_pct| ≤ peso_pct` y `error_cop_mm ≤ cop_mm`, y en la persona `|error_pct| ≤ persona_pct`. Cada fallo se lista como `{"criterio": "peso_validacion"|"cop_validacion"|"peso_persona"|"celda_no_responde", "posicion": "V2"|"P"|null, "celda": "C3"|null, "valor": 2.4, "umbral": 2.0, "exceso": 0.4}`. No hay más criterios.

### 3.2 REST v1.2 (aditivo sobre v1.1; públicos mientras rija D-006)
Fechas ISO 8601 UTC. Errores de dominio: `{"error":{"codigo","mensaje","prueba_id"?}}` (igual que v1.1). **Ejemplos con valores SIMULADOS.**

**Cambios en recursos existentes**
- `POST /dispositivo/tarar` → además de `resultado`, `ultima_tara`, `vacio_crudo`, `lecturas`: `cero_id` (UUID del cero registrado en PostgreSQL). Si PostgreSQL no puede guardar el cero: `503 postgres_no_disponible` (la tara no se da por válida).
- `GET /estado` añade dos claves de primer nivel (las existentes no cambian):
```json
"calibracion": {"disponible": true,
  "vigente": {"real": null,
              "simulado": {"id":"<uuid>","version":3,"origen":"simulado","creada_en":"<iso>","en_duda":false,
                           "validacion_rapida":{"id":"<uuid>","resultado":"pasa","fecha":"<iso>","valida_hasta":"<iso>","vigente":true}}},
  "en_curso": null,
  "pendientes_de_guardar": []},
"cero": {"real": null, "simulado": {"id":"<uuid>","creado_en":"<iso>","antiguedad_s":42.1,"fuente":"tara"}}
```
  `en_curso` = `{"tipo":"calibracion"|"validacion_rapida","id":"<uuid>","siguiente_paso":"A3:carga"}` o `null`. `validacion_rapida` es `null` si no hay ninguna para esa calibración; `vigente` = pasó hace menos de 12 h. Si PostgreSQL no responde en 1 s: `"calibracion": {"disponible": false}` y `"cero": null`.
- Objeto **prueba** (aditivo): `calibracion` pasa a ser una etiqueta (`"SIMULADO"`, `"sin_calibracion"` o `"cal-<versión>"`), y se añaden `calibracion_id` (UUID|null), `cero_id` (UUID|null), `cero_usado` (`"anterior"|"promedio"`|null).
- `POST /pruebas`: nuevos `409`: `sin_calibracion_vigente`, `calibracion_en_duda`, `validacion_rapida_requerida`, `cero_desactualizado` (solo origen `real`, orden de comprobación: el de esta lista) y `409 procedimiento_en_curso`.
- `POST /dispositivo/tarar`: añade `409 procedimiento_en_curso`.
- **Nuevo** `POST /pruebas/{id}/vacio` (RF-04, sin cuerpo): mide el vacío con el comando `tarar` del dispositivo (30 lecturas), lo registra como cero con `fuente = "posterior_prueba"` y lo asocia a la prueba (`cero_usado = "promedio"`). `200 {"prueba": {…}, "cero_id": "<uuid>", "vacio_crudo": {…}, "lecturas": 30}`. Errores: `404 prueba_no_encontrada`, `409 prueba_activa` (la prueba sigue activa o hay otra), `409 prueba_sin_cero` (la prueba no tiene cero asociado), `409 vacio_ya_registrado`, y los de tarar (`dispositivo_no_conectado`, `procedimiento_en_curso`, `operacion_en_curso`, `502`, `504`, `503`).

**Calibración**
| Recurso | Cuerpo / éxito | Errores |
|---|---|---|
| `GET /calibraciones/procedimiento` | `200` `{"coordenadas":{…texto y apoyos…},"captura_s":4.0,"posiciones":{"ajuste":[{"id":"A1","x_mm":-200,"y_mm":200,"pesa":"20lb"},…],"validacion":[…],"rapida":["A5","A3","A7"]},"pesas":["20lb","10lb"],"umbrales":{…},"modelo":"polinomio_posicion_v1"}` | — |
| `POST /calibraciones` body `{"sensibilidad_aprox":{"C1":21000,"C2":-19500,"C3":22500,"C4":-20500},"pesas":{"20lb":9.072,"10lb":4.536}}` (4 números finitos distintos de 0; masas finitas > 0 verificadas; SIMULADOS en el ejemplo) | `201 {"procedimiento": {…}}` (objeto procedimiento, abajo) | `422`; `409 dispositivo_no_conectado`; `409 prueba_activa`; `409 procedimiento_en_curso`; `409 operacion_en_curso`; `503 postgres_no_disponible` |
| `POST /calibraciones/{id}/capturas` body `{"paso":"A1:carga","peso_referencia_kg":70.0?,"incertidumbre_kg":0.1?}` (los dos últimos solo en el paso `P:carga`; la incertidumbre por defecto es 0.1) | `200 {"captura":{…},"procedimiento":{…},"resultado":null|{…calibración…}}` (dura ≈ 4 s; cuando es la última captura el servidor ajusta y `resultado` trae la calibración terminada) | `404 procedimiento_no_encontrado`; `409 procedimiento_no_activo` (incompleta o terminada; **no se reanuda**); `409 paso_inesperado` (con el `esperado`); `422 peso_referencia_requerido`; `409 dispositivo_no_conectado`; `502/504` (el paso queda pendiente); `503 calibracion_no_guardada` (terminó pero PostgreSQL falló: se reintenta; `GET /estado` lista el id en `pendientes_de_guardar`) |
| `POST /calibraciones/{id}/abandonar` body `{"motivo":"texto"?}` | `200 {"calibracion": {…estado "incompleta"…}}` | `404 calibracion_no_encontrada`; `409 procedimiento_no_activo` |
| `GET /calibraciones` | `200 {"calibraciones":[{"id","version","creada_en","origen","estado","vigente","en_duda","reemplazada","metricas_resumen"}…]}` (más reciente primero) | `503` |
| `GET /calibraciones/{id}?incluir_crudos=false` | `200 {"calibracion":{…ficha completa…}}` (`incluir_crudos=true` añade las lecturas individuales de cada captura) | `404 calibracion_no_encontrada` |
| `POST /calibraciones/{id}/retirar` body `{"motivo":"texto no vacío"}` | `200 {"calibracion":{…vigente false, retirada_en, motivo_retirada…}}` | `404`; `409 calibracion_no_vigente`; `422` |

Objeto **procedimiento**: `{"id","tipo":"calibracion"|"validacion_rapida","estado":"en_curso"|"incompleta"|"terminado","completados":3,"total":45,"siguiente_paso":{"id":"A2:vacio_ant","tipo":"vacio_ant","posicion":{"id":"A2","x_mm":0,"y_mm":200}|null,"pesa":"20lb"|null,"indicacion":"texto en español"}|null}`.
Objeto **captura**: `{"paso":"A1:carga","valida":true,"motivos":[],"lecturas":40,"media":{"C1":…},"desviacion":{"C1":…},"dispersion_kg":0.003,"deriva_kg":null}`; `valida:false` con `motivos` (≠ `[]`) cuando se rechaza (la respuesta es `200`: no es un error, se repite el paso).
**Ficha de la calibración** (detalle): `id`, `version`, `creada_en`, `terminada_en`, `origen` (`real`|`simulado`; **SIMULADA permanente**, RF-16), `firmware`, `estado` (`en_curso`|`incompleta`|`aceptada`|`rechazada`), `motivo`, `vigente`, `en_duda`, `reemplazada`, `retirada_en`, `motivo_retirada`, `coordenadas` (texto de RF-06 + apoyos), `posiciones` (ajuste y validación con pesa), `pesas` (`{"20lb":{"masa_verificada_kg":…}}`), `tolerancia_colocacion_mm`, `sensibilidad_aprox`, `modelo` (`tipo`, `parametros`, `software_ajuste`), `umbrales`, `metricas`, `criterios_fallidos`, `persona` (`peso_referencia_kg`, `incertidumbre_kg`; sin identidad), `rechazos`, `repetibilidad_referencia_pct`, `capturas` (por captura: `paso`, `posicion`, `pesa`, `masa_verificada_kg`, `media`, `desviacion`, `lecturas`; con `incluir_crudos`: `muestras` por celda), `duracion_ajuste_s`.

**Validación rápida (RF-29..RF-31)**
| Recurso | Cuerpo / éxito | Errores |
|---|---|---|
| `POST /validaciones-rapidas` (sin cuerpo; usa la vigente del origen del dispositivo y su masa verificada de `20lb`) | `201 {"procedimiento":{…tipo "validacion_rapida", total 9…}}` | `409 sin_calibracion_vigente`; los mismos de `POST /calibraciones` |
| `POST /validaciones-rapidas/{id}/capturas` body `{"paso":"A5:vacio_ant"}` | `200 {"captura":{…},"procedimiento":{…},"resultado":null|{…validación…}}` | los de calibración |
| `POST /validaciones-rapidas/{id}/abandonar` | `200 {"validacion":{…estado "incompleta"…}}` | `404 validacion_no_encontrada`, `409 procedimiento_no_activo` |
| `GET /validaciones-rapidas` / `GET /validaciones-rapidas/{id}` | `200 {"validaciones":[…]}` / `200 {"validacion":{…}}` | `404 validacion_no_encontrada` |
**Validación** (objeto): `id`, `creada_en`, `terminada_en`, `calibracion_id`, `origen`, `estado` (`en_curso`|`incompleta`|`terminada`), `resultado` (`pasa`|`falla`|null), `posiciones` (ids y coordenadas usadas), `capturas`, `errores` (por posición: `error_kg`, `error_pct`, `error_cop_mm`), `umbrales` (`peso_pct`, `cop_mm`), `valida_hasta` (si pasa: terminada_en + 12 h). Efecto: `falla` → `calibraciones.en_duda = true`; `pasa` → `en_duda = false`.

**Códigos nuevos (resumen):** `409`: `sin_calibracion_vigente`, `calibracion_en_duda`, `validacion_rapida_requerida`, `cero_desactualizado`, `procedimiento_en_curso`, `procedimiento_no_activo`, `paso_inesperado`, `calibracion_no_vigente`, `calibracion_no_aceptada` (solo servicio, RF-22), `prueba_sin_cero`, `vacio_ya_registrado`; `404`: `procedimiento_no_encontrado`, `calibracion_no_encontrada`, `validacion_no_encontrada`, `prueba_no_encontrada`; `422`: `peso_referencia_requerido`; `503`: `calibracion_no_guardada`. Los existentes no cambian.

### 3.3 PostgreSQL
`0002_calibraciones.sql` (comentario inicial `-- 0002: ceros, calibraciones y validaciones rápidas (spec 003)`):
```sql
CREATE TABLE ceros (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  creado_en timestamptz NOT NULL DEFAULT now(),
  origen text NOT NULL CHECK (origen IN ('real','simulado')),
  fuente text NOT NULL CHECK (fuente IN ('tara','posterior_prueba')),
  valores jsonb NOT NULL,                 -- {"C1":120000.4,...} cuentas
  lecturas integer NOT NULL CHECK (lecturas >= 1),
  dispersion jsonb                        -- null cuando viene de tarar (el contrato no la devuelve)
);
CREATE INDEX ceros_origen_fecha_idx ON ceros (origen, creado_en DESC);

CREATE TABLE calibraciones (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  version bigint GENERATED ALWAYS AS IDENTITY UNIQUE,   -- correlativa; puede haber saltos si un insert falla
  creada_en timestamptz NOT NULL DEFAULT now(),
  terminada_en timestamptz,
  origen text NOT NULL CHECK (origen IN ('real','simulado')),
  firmware_version text NOT NULL,
  estado text NOT NULL DEFAULT 'en_curso' CHECK (estado IN ('en_curso','incompleta','aceptada','rechazada')),
  motivo text,
  vigente boolean NOT NULL DEFAULT false,
  en_duda boolean NOT NULL DEFAULT false,
  reemplazada_en timestamptz,
  retirada_en timestamptz,
  motivo_retirada text,
  ficha jsonb NOT NULL,        -- posiciones, pesas, sensibilidad_aprox, modelo, umbrales, metricas, criterios_fallidos, persona, rechazos, duracion_ajuste_s
  capturas jsonb NOT NULL DEFAULT '[]'::jsonb,
  CHECK (NOT vigente OR estado = 'aceptada')
);
CREATE UNIQUE INDEX calibraciones_vigente_uk ON calibraciones (origen) WHERE vigente;

CREATE TABLE validaciones_rapidas (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  creada_en timestamptz NOT NULL DEFAULT now(),
  terminada_en timestamptz,
  calibracion_id uuid NOT NULL REFERENCES calibraciones(id),
  origen text NOT NULL CHECK (origen IN ('real','simulado')),
  estado text NOT NULL DEFAULT 'en_curso' CHECK (estado IN ('en_curso','incompleta','terminada')),
  resultado text CHECK (resultado IN ('pasa','falla')),
  ficha jsonb NOT NULL,        -- posiciones, umbrales, errores
  capturas jsonb NOT NULL DEFAULT '[]'::jsonb
);
CREATE INDEX validaciones_calibracion_idx ON validaciones_rapidas (calibracion_id, terminada_en DESC);
```
`0003_pruebas_calibracion.sql` (`-- 0003: referencias de la prueba a calibración y cero (spec 003)`):
```sql
ALTER TABLE pruebas
  ADD COLUMN calibracion_id uuid REFERENCES calibraciones(id),
  ADD COLUMN cero_id uuid REFERENCES ceros(id),
  ADD COLUMN cero_usado text CHECK (cero_usado IN ('anterior','promedio')),
  ADD COLUMN vacio_posterior_id uuid REFERENCES ceros(id);
```
`pruebas.calibracion` (texto, NOT NULL) **se conserva**: etiqueta `SIMULADO` / `sin_calibracion` / `cal-<versión>`. Las filas previas siguen válidas (columnas nuevas `NULL`).
Una sola vigente por origen la garantiza el índice único parcial; `vigente = true` solo con `estado = 'aceptada'` (RF-22) lo garantiza el `CHECK`.

### 3.4 Firmas internas
```python
# app/analysis/geometria.py
SEMILADO_MM = 250.0; CELDAS = ("C1","C2","C3","C4"); APOYOS: dict[str, tuple[float, float]]
TIPO_MODELO = "polinomio_posicion_v1"; SOFTWARE_AJUSTE = "ajuste-1.0"
@dataclass(frozen=True) class Posicion: id: str; x_mm: float; y_mm: float; pesa: str; grupo: str   # grupo: "ajuste"|"validacion"
POSICIONES_AJUSTE: tuple[Posicion, ...]; POSICIONES_VALIDACION: tuple[Posicion, ...]; POSICIONES_RAPIDA: tuple[str, ...]
PESAS_NOMINALES_KG: dict[str, float]
@dataclass(frozen=True) class Umbrales: ...   # campos de §3.1; def a_dict(self) -> dict
def pesos_estaticos(x_mm: float, y_mm: float) -> dict[str, float]          # φ_i
def posicion_por_id(id: str) -> Posicion

# app/analysis/cero.py
def cero_desde_lecturas(lecturas: Sequence[Mapping[str, float]]) -> dict[str, float]
def cero_efectivo(anterior: Mapping[str, float], posterior: Mapping[str, float] | None = None) -> tuple[dict[str, float], str]

# app/analysis/conversion.py
CRUDO_MIN = -8_388_608; CRUDO_MAX = 8_388_607
@dataclass(frozen=True) class Modelo: tipo: str; sensibilidad: dict[str, float]; coef_peso: tuple[float, ...]; coef_x: tuple[float, ...]; coef_y: tuple[float, ...]
    def a_dict(self) -> dict;  @staticmethod def desde_dict(d: dict) -> "Modelo"
@dataclass(frozen=True) class Resultado: peso_kg: float; kg_celdas: dict[str, float]; cop_x_mm: float | None; cop_y_mm: float | None
    saturada: bool; celdas_saturadas: tuple[str, ...]; def a_dict(self) -> dict
def saturadas(crudo: Mapping[str, float]) -> tuple[str, ...]
def convertir_exacto(crudo, cero, modelo, peso_minimo_cop_kg=2.0) -> Resultado     # sin redondear
def convertir_muestra(crudo, cero, modelo, peso_minimo_cop_kg=2.0) -> Resultado    # redondeado (RNF-03)
def convertir_serie(muestras: Sequence[Mapping], cero, modelo) -> list[Resultado]

# app/analysis/capturas.py
@dataclass(frozen=True) class ResumenCaptura: n: int; media: dict[str, float]; desviacion: dict[str, float]; saturada: bool; celdas_saturadas: tuple[str, ...]
def resumir_captura(lecturas: Sequence[Mapping[str, int]]) -> ResumenCaptura
def kg_equivalentes(valores: Mapping[str, float], sensibilidad: Mapping[str, float]) -> dict[str, float]
def dispersion_total_kg(lecturas, sensibilidad) -> float
def motivos_captura(resumen: ResumenCaptura, dispersion_kg: float, umbrales: Umbrales) -> list[str]
def deriva_kg(vacio_ant: Mapping, vacio_post: Mapping, sensibilidad) -> float          # con signo
def celdas_sin_respuesta(deltas: Sequence[Mapping[str, float]], sens_aprox, umbral_kg: float) -> list[str]

# app/analysis/ajuste.py
class ErrorAjuste(Exception): ...
@dataclass(frozen=True) class PuntoAjuste: posicion: str; x_mm: float; y_mm: float; masa_kg: float; delta: dict[str, float]
def modelo_por_celda(puntos: Sequence[PuntoAjuste]) -> Modelo            # línea base (etapa 1)
def ajustar(puntos: Sequence[PuntoAjuste]) -> Modelo                     # exige 9 puntos; lanza ErrorAjuste

# app/analysis/evaluacion.py
@dataclass(frozen=True) class PuntoMedida: posicion: str; x_mm: float; y_mm: float; masa_kg: float; crudo: dict[str, float]; cero: dict[str, float]
def metricas_posicion(p: PuntoMedida, modelo: Modelo, umbrales: Umbrales) -> dict
def metricas_persona(crudo, cero, vacio_ant, vacio_post, peso_referencia_kg, incertidumbre_kg, modelo, umbrales) -> dict
def resumen_grupo(filas: Sequence[dict]) -> dict
def evaluar_criterios(validacion: Sequence[dict], persona: dict | None, umbrales: Umbrales) -> list[dict]    # criterios fallidos; [] = aceptada

# app/domain/procedimiento.py
@dataclass(frozen=True) class Paso: id: str; tipo: str; grupo: str; posicion: str | None; pesa: str | None     # id "A1:carga"; tipo vacio_ant|carga|vacio_post; grupo ajuste|validacion|persona
def pasos_calibracion() -> list[Paso]          # 45
def pasos_validacion_rapida() -> list[Paso]    # 9
class Procedimiento:
    def __init__(self, tipo: str, pasos: list[Paso]): ...
    def siguiente(self) -> Paso | None
    def registrar(self, paso_id: str, captura: dict) -> None        # exige paso_id == siguiente().id
    def reiniciar_posicion(self, posicion: str | None) -> None      # borra las capturas de esa posición (None = persona)
    completo: bool (property); capturas: dict[str, dict]; completados / total (properties)

# app/acquisition/servicio.py (ampliaciones)
CAPTURA_S = 4.0
@dataclass class Captura: id: str; muestras: list[dict[str, int]]; t_ms: list[int]; contadores: dict
class ContextoCalibracion(Protocol):   # lo que ServicioPruebas necesita para iniciar una prueba
    def contexto(self, origen: str) -> dict          # síncrono; se llama con to_thread
class ServicioPruebas:
    def __init__(self, repo, reloj=time.monotonic, ahora=..., contexto: ContextoCalibracion | None = None): ...   # None = comportamiento de la 002
    async def capturar(self, duracion_s: float = CAPTURA_S) -> Captura
    def bloquear(self, procedimiento) -> None; def liberar(self, procedimiento) -> None      # procedimiento: objeto con async interrumpir(motivo)
    async def vacio_posterior(self, prueba_id: str) -> dict
```
`RepoPruebas.crear` gana `calibracion_id: str | None = None, cero_id: str | None = None, cero_usado: str | None = None` (con valor por defecto, para no romper llamadas ni dobles existentes); nuevos `obtener(prueba_id) -> dict | None` y `asociar_vacio_posterior(prueba_id, cero_id) -> None`.
```python
# app/acquisition/calibracion.py
class RepoCalibraciones(Protocol):     # síncrono; ServicioCalibracion lo llama con asyncio.to_thread
    def contexto(self, origen: str) -> dict
        # {"vigente": {"id","version","en_duda","creada_en"}|None, "validacion": {"id","resultado","terminada_en"}|None  (última de la vigente),
        #  "cero": {"id","creado_en","valores","lecturas"}|None  (último de fuente 'tara')}
    def crear_cero(self, origen: str, fuente: str, valores: dict, lecturas: int, dispersion: dict | None) -> tuple[str, datetime]
    def crear_calibracion(self, origen: str, firmware: str, ficha: dict) -> tuple[str, int, datetime]       # (id, version, creada_en)
    def guardar_calibracion(self, id: str, estado: str, motivo: str | None, ficha: dict, capturas: list[dict]) -> dict
        # una transacción; si estado == 'aceptada': la vigente anterior del origen pasa a vigente=false, reemplazada_en=now(); esta pasa a vigente=true; devuelve la fila
    def crear_validacion(self, calibracion_id: str, origen: str, ficha: dict) -> tuple[str, datetime]
    def guardar_validacion(self, id: str, estado: str, resultado: str | None, ficha: dict, capturas: list[dict]) -> dict   # si resultado: marca en_duda de la calibración
    def obtener_calibracion(self, id: str, incluir_crudos: bool) -> dict | None
    def listar_calibraciones(self) -> list[dict]
    def retirar_calibracion(self, id: str, motivo: str) -> dict | None            # None si no existe; ErrorDominio no lo lanza el repo (lo valida el servicio)
    def obtener_validacion(self, id: str) -> dict | None
    def listar_validaciones(self) -> list[dict]
    def cerrar_huerfanas(self) -> tuple[int, int]                                  # calibraciones y validaciones 'en_curso' -> 'incompleta'
class ServicioCalibracion:
    def __init__(self, servicio: ServicioPruebas, repo: RepoCalibraciones, reloj=..., ahora=...): ...
    def procedimiento_descripcion(self) -> dict                                     # GET /calibraciones/procedimiento
    async def iniciar_calibracion(self, sensibilidad_aprox: dict, pesas: dict) -> dict
    async def iniciar_validacion_rapida(self) -> dict
    async def capturar(self, procedimiento_id: str, paso_id: str, peso_referencia_kg: float | None = None, incertidumbre_kg: float = 0.1) -> dict
    async def abandonar(self, procedimiento_id: str, motivo: str | None = None) -> dict
    async def interrumpir(self, motivo: str) -> None                                # desconexión del dispositivo
    async def retirar(self, calibracion_id: str, motivo: str) -> dict
    async def listar(self) -> dict; async def detalle(self, id: str, incluir_crudos: bool) -> dict
    async def listar_validaciones(self) -> dict; async def detalle_validacion(self, id: str) -> dict
    async def estado(self) -> dict                                                  # claves "calibracion" y "cero" de GET /estado
    async def reintentar_pendientes(self) -> int                                    # guarda lo pendiente; devuelve cuántos guardó
    async def arrancar(self) -> None                                                # repo.cerrar_huerfanas()
    def hacer_vigente(...)  # interno: solo estado 'aceptada' (RF-22); lanza ErrorDominio("calibracion_no_aceptada", ..., 409)
```
`ServicioPruebas.iniciar` con `contexto` (origen `real`): comprueba en este orden `sin_calibracion_vigente` → `calibracion_en_duda` → `validacion_rapida_requerida` (no hay validación `pasa` de la vigente con `terminada_en` dentro de 12 h) → `cero_desactualizado` (no hay cero o tiene > 300 s). Origen `simulado`: si hay vigente **y** cero, los asocia (`calibracion = "cal-<versión>"`, `cero_usado = "anterior"`); si no, `SIMULADO`/`sin_calibracion` como en la 002, sin 409 (RF-03, RF-28: el contexto se pide **con el origen del dispositivo**, nunca el otro).

### 3.5 Simulador (SIMULADO; `scripts/simulador_esp32.py`)
Se añaden (el comportamiento por defecto, `senal = "senoidal"`, no cambia):
```python
@dataclass class Mecanica:    # TODO SIMULADO: valores inventados, no son de la plataforma
    cero: dict = CERO_SIM; sensibilidad: dict = SENS_SIM
    perdida_centro: float = 0.15          # g(x,y) = 1 + A·(1 − (x²+y²)/(2·200²)): centro +15 % respecto de las esquinas de la malla
    factor_celda: dict = {"C1":1.0,"C2":1.0,"C3":1.0,"C4":1.0}
    deriva_cuentas_por_s: dict = {todas 0.0}; ruido_cuentas: float = 15.0 (σ, gaussiano con semilla fija)
    def crudo(self, t_s: float, carga: tuple[float, float, float] | None) -> dict[str, int]   # carga = (masa_kg, x_mm, y_mm)
        # c_i = round(cero_i + deriva_i·t + sens_i·factor_i·masa·φ_i(x,y)·g(x,y) + ruido), recortado al rango de 24 bits
class Simulador:
    def quitar_pesa(self) -> None; def colocar_pesa(self, masa_kg, x_mm, y_mm) -> None
    def colocar_persona(self, masa_kg: float) -> None     # COP que oscila ±15 mm alrededor de (10, −5) mm a 0.3 Hz
    def cambiar_mecanica(self, **cambios) -> None          # p. ej. factor_celda["C1"] = 1.25
    def configurar(self, **kw) -> None                     # deriva_cuentas_por_s, ruido_cuentas, perdida_centro
```
Con `quitar_pesa()`/`colocar_*()` la señal pasa a `senal = "mecanica"`: `tarar` devuelve `cero + deriva·t` con 1 decimal y `lecturas` del comando. φ y g se implementan en el simulador (**no** importan `app.analysis`: el simulador no está en la imagen y así el ajuste se prueba contra una implementación independiente). `tests/mecanica_simulada.py` repite las mismas fórmulas para las pruebas del backend y `test_mecanica_simulada.py` comprueba que ambas dan los mismos crudos.
Escenarios SIMULADOS de la verificación: deriva excesiva = `deriva_cuentas_por_s["C1"] = 400` (≈ 0.15 kg equivalentes entre vacíos); ruido excesivo = `ruido_cuentas = 2000`; cambio de mecánica = `factor_celda["C1"] = 1.25` (con ella el error de peso en el centro es ≈ 6 %).

### 3.6 Script de laboratorio (`scripts/calibrar_plataforma.py`)
```
python scripts/calibrar_plataforma.py calibrar        --url http://127.0.0.1:8000 --sensibilidades sens.json --pesas 20lb=<kg> 10lb=<kg> [--peso-persona 86.0]
python scripts/calibrar_plataforma.py validar-rapida  --url http://127.0.0.1:8000
python scripts/calibrar_plataforma.py estado | listar | retirar --id <uuid> --motivo "estructura movida"
python scripts/calibrar_plataforma.py calibrar --simulado     # arranca el simulador en el mismo proceso (datos SIMULADOS) y no pide Enter
```
`sens.json` = `{"C1": <cuentas/kg>, "C2": …, "C3": …, "C4": …}` (la crea la persona; no está en el repositorio). Para cada paso imprime la indicación en español ("Coloque la pesa 20lb en A3 (x=200, y=200 mm) y pulse Enter"), espera Enter, llama a `POST …/capturas`, imprime motivos si se rechaza y repite. Al terminar imprime estado, criterios fallidos, errores máximos y el id. API reutilizable: `ejecutar_procedimiento(cliente, tipo, preparar, confirmar, **cuerpo) -> dict`, donde `preparar(paso)` (mueve la pesa virtual del simulador) y `confirmar(paso)` (Enter o nada) son *callbacks*. Códigos de salida: 0 aceptada/pasa, 1 rechazada/falla, 2 error de uso o de comunicación.

## 4. Estrategia de pruebas
- **Unitarias (`pytest`, sin Docker ni hardware; RNF-04), escritas antes de implementar, datos SIMULADOS:**
  - `test_geometria.py`: φ suma 1 y vale 1 en cada apoyo; listas de posiciones (9 + 5, ningún par posición-pesa de validación coincide con uno de ajuste, RF-09); `Umbrales`; signos de RF-06.
  - `test_conversion.py`: COP con carga conocida en **centro, cuatro esquinas y cuatro puntos medios** con un modelo ideal (x = x̂, y = ŷ), cuadrantes del RF-06, suma de kg por celda = total, `< 2 kg` → COP `None`, saturación en `−8 388 608` y `8 388 607`, determinismo (dos llamadas iguales), redondeo (3 y 1 decimales), signos negativos de sensibilidad, rendimiento (1000 conversiones < 1 s; ninguna > 10 ms; RNF-01), cero (`cero_desde_lecturas`, `cero_efectivo`).
  - `test_capturas.py`: resumen, saturación, dispersión por total, `lecturas_insuficientes`, deriva con signo, celda que no responde.
  - `test_ajuste.py`: con la mecánica SIMULADA (`mecanica_simulada.py`): sin perturbaciones el modelo cumple 2 %/8 mm en `V1..V5` y la **línea base** (`modelo_por_celda`) no (RF-18); alterar una captura de validación o de persona no cambia los parámetros (RF-17); exige 9 puntos; celda muerta → `ErrorAjuste`/`celdas_sin_respuesta`; tiempo del ajuste < 10 s (RNF-02); `Modelo.a_dict/desde_dict` ida y vuelta exacta; dos modelos distintos dan resultados distintos sobre los mismos crudos sin modificarlos (RF-27).
  - `test_evaluacion.py`: métricas por posición y de persona; `evaluar_criterios` con aceptada, fallo de peso, de COP y de persona (valor, umbral, exceso); umbrales distintos no cambian una evaluación ya hecha (RF-21: la función recibe los umbrales usados); resumen por grupo.
  - `test_procedimiento.py`: 45 y 9 pasos con ids y orden; `registrar` fuera de orden → error; `reiniciar_posicion`; `completo`.
  - `test_servicio_captura.py`: `capturar` (≈ N lecturas con `CAPTURA_S` reducido por `monkeypatch`), sin dispositivo, con prueba activa, desconexión a media captura, bloqueo por procedimiento (`iniciar`/`tarar`/`vacio` → `procedimiento_en_curso`).
  - `test_servicio_contexto.py`: `iniciar` con contexto: real sin vigente / en duda / sin validación (o de > 12 h) / cero de > 5 min / todo bien; simulado con y sin vigente; origen coherente (RF-28); `tarar` registra el cero; vacío posterior (`cero_usado = "promedio"`, 404/409); PostgreSQL caído.
  - `test_servicio_calibracion.py` y `test_servicio_validacion_rapida.py`: procedimiento completo `aceptada` y vigente; `rechazada` por cambio de mecánica; capturas rechazadas (deriva, ruido, saturación) sin avanzar; abandono y desconexión → `incompleta` y la vigente no cambia, continuar → `procedimiento_no_activo`; una sola vigente (reemplazo); `calibracion_no_aceptada`; retirar con motivo; PostgreSQL caído al terminar → no vigente hasta guardar, `reintentar_pendientes`; validación rápida `pasa`/`falla` (en duda, repetir con éxito la limpia, caducidad a 12 h con reloj inyectado); `estado()`.
  - `test_api_calibraciones.py`, `test_api_pruebas.py` (claves nuevas de `/estado`), `test_prueba.py`: formas de §3.2 con `with TestClient(app)` y `ServicioCalibracion` en memoria.
- **E2E (`python scripts/verificar_entorno.py`, Docker real):** las 51 filas actuales (I01..I12, F01..F39, F36, F37, P, L, T = las que ya pasan) y las filas nuevas de §4.1.
- **Estáticas:** `python -m pytest -q`, `ruff check app tests` (desde `backend/`), `ruff check --config backend/pyproject.toml scripts`, `python -m py_compile` de los scripts. Los agentes no ejecutan `curl` ni `docker compose config` sin `-q`.
- **Hardware / persona (fuera de lo que hace Claude):** ejecutar `calibrar_plataforma.py calibrar` con la plataforma real (marcar las 14 posiciones sobre la placa; pesas con masa verificada; báscula de 0.1 kg; sensibilidades aproximadas en `sens.json`).

### 4.1 Filas nuevas de `verificar_entorno.py` (grupo `grupo_calibracion`, todo SIMULADO)
| Id | Qué comprueba | Cubre |
|---|---|---|
| C01 | tablas `ceros`, `calibraciones`, `validaciones_rapidas` y columnas nuevas de `pruebas` existen; la 0001 no cambió (F01 sigue pasando) | RF-23 |
| C02 | `tarar` → 200 con `cero_id`; en PostgreSQL el cero tiene 4 valores, `lecturas`, origen `simulado`, fuente `tara`; `/estado.cero.simulado` muestra id y fecha | RF-02 |
| C03 | sin calibración simulada vigente (se retira antes la previa, quedando guardada para restaurarla) la prueba simulada se inicia con `calibracion = SIMULADO`, `calibracion_id` nulo | RF-03 |
| C04 | calibración completa con simulador sin perturbaciones: `aceptada`, `vigente`, versión mayor que la anterior, métricas y criterios presentes; ajuste < 10 s; la anterior deja de ser vigente (nunca dos) | RF-05, RF-09..RF-14, RF-16..RF-20, RF-24, RNF-02, RNF-05 |
| C05 | ficha: origen `simulado`, tipo de modelo y `software_ajuste`, umbrales, `sensibilidad_aprox`, ~40 lecturas por captura con `incluir_crudos`, masa verificada por captura de carga, `persona` solo con peso e incertidumbre | RF-11, RF-13, RF-14, RF-21, RF-23, RNF-07 |
| C06 | inmutabilidad: el detalle antes y después de `GET /calibraciones` y `GET /estado` es idéntico; los crudos del detalle no cambian | RF-01, RF-23 |
| C07 | `tarar` + prueba: el registro en PostgreSQL lleva `calibracion_id` = vigente, `cero_id` = el último y `cero_usado = anterior`; `POST /pruebas/{id}/vacio` → `promedio` y `vacio_posterior_id`; el objeto REST lo muestra | RF-03, RF-04, RF-28 |
| C08 | captura rechazada: con deriva SIMULADA la captura devuelve `valida:false`, `deriva_excesiva`, y repetir el paso con el simulador corregido funciona; con ruido excesivo `dispersion_excesiva` | RF-12, RF-34 |
| C09 | abandono por desconexión del simulador: la calibración queda `incompleta`, la vigente no cambia, continuar → 409 `procedimiento_no_activo` | RF-15, RF-22, RNF-05 |
| C10 | calibración con cambio de mecánica entre malla y validación: `rechazada`, `criterios_fallidos` no vacío, no vigente; la vigente anterior sigue | RF-20, RF-22, RF-34 |
| C11 | validación rápida con la mecánica correcta: `pasa`, `valida_hasta` ≈ +12 h, `/estado` la muestra vigente y duración ≤ 5 min | RF-29..RF-31, RNF-05 |
| C12 | tras `cambiar_mecanica`, validación rápida: `falla`, la calibración queda `en_duda`; una validación que pasa tras restaurar la mecánica la limpia | RF-30, RF-31 |
| C13 | retirar la vigente con motivo: `/estado` sin vigente simulada y el motivo y la fecha en el detalle | RF-25, RF-26 |
| C14 | con una calibración en curso, `POST /pruebas`, `POST /dispositivo/tarar` y `POST /validaciones-rapidas` → 409 `procedimiento_en_curso` | spec §7 |
| C15 | al final: nº de calibraciones, validaciones y ceros iguales a los iniciales; la vigente simulada previa restaurada; sin secretos en las respuestas | RF-34 |
Duración estimada: cada calibración completa ≈ 3 min (45 capturas de 4 s) → el grupo ≈ 9 – 10 min.
**Modificaciones a filas existentes (únicas):** F09 acepta `calibracion` = `SIMULADO` **o** `cal-<n>` (si quedó una calibración simulada vigente en la base, la prueba la asocia); `T` pasa de 10 a 20 min cuando se ejecuta el grupo de calibración (10 si se usa `--solo infra` o `--solo flujo`); el orquestador añade `--solo calibracion`. F01..F39 y las demás no cambian.

## 5. Riesgos y mitigaciones
- **R1 — El modelo puede no cumplir 2 % / 8 mm con la plataforma real.** El experimento previo usa una mecánica inventada; la real puede tener efectos por celda que el polinomio no captura (en el mismo experimento, con una inclinación de ±5 % por celda el error de COP llegó a 5.4 mm). Mitigación: el tipo de modelo es un campo de la ficha; si la calibración real se rechaza, la persona decide (más puntos o términos) con una spec nueva; todos los crudos quedan guardados para recalcular (RF-27).
- **R2 — El umbral de COP (5 mm) es igual a la tolerancia de colocación de la pesa (±5 mm).** Un error de colocación de 5 mm ya consume el umbral completo, de modo que una calibración correcta puede rechazarse por la pesa mal puesta (la spec lo asume en §7). Se sugiere a la persona usar plantillas/marcas precisas o reconsiderar el umbral (p. ej. 8 mm) antes de la primera calibración real. No se cambia nada aquí.
- **R3 — Duración del E2E:** 2 calibraciones completas × 3 min + validaciones ≈ 10 min extra (D-010.6). Mitigación: `--solo calibracion` y `--solo flujo|infra` por separado; límite de `T` ampliado.
- **R4 — Peticiones de 4 s:** `POST …/capturas` bloquea ≈ 4 s; el script usa un tiempo de espera de 15 s y el cliente de verificación igual. No bloquea el bucle de eventos del backend (`asyncio.sleep`).
- **R5 — Calibración creada al empezar:** PostgreSQL debe estar disponible para empezar (503 si no). Si el backend se reinicia a la mitad, la calibración queda `incompleta` **sin capturas** (estaban en memoria; spec §7: hay que repetir). Si PostgreSQL cae en el último paso, el resultado vive en memoria hasta que vuelva (se pierde si el backend se reinicia; spec §7).
- **R6 — Datos huérfanos de la verificación:** la limpieza borra por SQL en orden `pruebas` → `validaciones_rapidas` → `calibraciones` → `ceros` (por las claves foráneas) y restaura `vigente = true` de la calibración previa; si se interrumpe a medias, `L` lo reintenta en la siguiente ejecución. La tara de F16 y F39 también crea ceros simulados: se borran igual.
- **R7 — `/estado` más lento:** ahora consulta PostgreSQL (≤ 1 s de tope). F12 exige < 1 s; la consulta es una sola y local, pero se vigila en la verificación (si falla, se añade una caché de 1 s).
- **R8 — Orden de migraciones y `docker compose up`:** `migraciones` aplica 0002 y 0003 al reconstruir; los volúmenes existentes siguen valiendo. No hace falta `down -v`.
- **R9 — Sensibilidad aproximada mala (p. ej. un factor 3 errónea):** solo afecta a los umbrales de RF-12 y a "celda que no responde" (margen de 1 kg frente a ≈ 7 kg de respuesta de la celda más cercana); el ajuste no depende de ella. Se registra en la ficha.
- **R10 — Carga muy grande (persona ≈ 10× la pesa):** el modelo es lineal en la carga; si hay no linealidad la persona la detecta como rechazo (RF-13/RF-20). La comprobación con 10 lb en el centro (V5) la anticipa.
- **R11 — Disco C justo:** esta spec no añade imágenes ni dependencias; las capturas crudas pesan ≈ 100 KB por calibración.

## 6. Decisiones propuestas (para `docs/contexto/decisiones.md`; las apruebas tú)
**D-010 — Decisiones técnicas del plan de la spec 003 (calibracion-malla)  (propuesta):**
1. **Modelo de calibración:** `polinomio_posicion_v1` = sensibilidad por celda (estática de placa rígida) + corrección polinómica de grado 2 del peso total y corrección afín del COP en función de la posición estimada; ajuste por mínimos cuadrados con `numpy.linalg.lstsq` (9 puntos). Alternativas descartadas: un factor por celda (no corrige la posición, es la línea base); un modelo lineal general `peso = Σ aᵢ·Δᵢ` (no depende de la posición); polinomios de mayor grado o ajuste no lineal (sin datos para justificarlos; 9 puntos). Licencias: numpy BSD-3, sin dependencias nuevas.
2. **Kg equivalentes antes del ajuste:** sensibilidad aproximada por celda (cuentas/kg, con signo) entregada al crear la calibración y guardada en ella; la dispersión de captura es la desviación estándar del **total** en kg equivalentes y la deriva es la diferencia del total entre vacíos. Alternativa: usar el máximo por celda (más estricta); queda a tu elección.
3. **Umbrales y nombres propuestos:** celda que no responde = respuesta máxima < **1.0 kg equivalente** en las 9 posiciones; mínimo de **32 lecturas** por captura; códigos `409`: `sin_calibracion_vigente`, `calibracion_en_duda`, `validacion_rapida_requerida`, `cero_desactualizado`, `procedimiento_en_curso`; validación rápida en `A5` (centro) + diagonal C2–C4 (`A3` y `A7`), que incluye la celda C4 (la de la incidencia de repetibilidad); ids de posición `A1..A9`, `V1..V5`.
4. **Identificadores y persistencia:** las capturas llevan un UUID generado por el backend (`uuid4`; la spec §6 dice "creado en PostgreSQL": se interpreta que el UUID de **calibración o validación** lo da PostgreSQL al crearla, y el de cada captura interna lo da el backend; el dispositivo no distingue). La calibración se crea `en_curso` al empezar y se guarda **de una vez** al terminar; `calibraciones.version` es una columna `IDENTITY` (con saltos posibles).
5. **REST v1.2:** recursos `/calibraciones` y `/validaciones-rapidas` con capturas por paso (≈ 4 s por petición, sin `terminar`: la última captura cierra el procedimiento); `POST /pruebas/{id}/vacio`; `GET /estado` con `calibracion` y `cero`; etiqueta de calibración de la prueba `cal-<versión>` conservando `pruebas.calibracion`. Sin endpoint para "hacer vigente" a mano (RF-24 es automático).
6. **Verificación:** grupo `calibracion` con 15 filas (`C01..C15`), duración máxima de la verificación completa 20 min (10 min si se ejecuta `--solo infra|flujo`), F09 tolerante a la etiqueta `cal-<n>`.
7. **Simulador:** mecánica SIMULADA y pesa virtual dentro del mismo `simulador_esp32.py`; el script de laboratorio lo arranca en proceso con `--simulado`; sin canal de control remoto del simulador (YAGNI).
