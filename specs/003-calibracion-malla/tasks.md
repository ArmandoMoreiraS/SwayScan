# Tareas 003 — Calibración por software con malla de 9 posiciones

- **Plan:** [plan.md](plan.md) (los apartados "§" se refieren al plan)
- Leyenda: `[ ]` pendiente · `[x]` hecha · `[P]` paralelizable
- Reglas generales (valen para todas): comentarios, docstrings y nombres en español; no tocar `firmware/`, `frontend/`, `.env`, `backend/.env`, `.env.example`, ni
  `backend/migrations/0001_pruebas.sql`; **nunca leer ni imprimir `.env`/`backend/.env`**; no ejecutar `curl`, `docker compose config` (sin `-q`) ni `docker compose down -v`;
  no añadir dependencias (solo stdlib + lo que ya está en `backend/requirements.txt`; `numpy` ya está); cambios mínimos, no reformatear archivos existentes.
  **No copiar cifras medidas de `firmware/calibracion/resultados/` a código ni tests**: todo valor numérico de ejemplo es inventado y se marca *SIMULADO*.
- Comandos desde `backend/` con el venv: `.venv/Scripts/python.exe -m pytest -q` y `.venv/Scripts/python.exe -m ruff check app tests` (Git Bash en Windows). Ruff activa BLE001 y SIM117:
  `except Exception:  # noqa: BLE001 - motivo` donde se capture genérico y `with` anidados en una línea. Tests de API/WS con `with TestClient(app) as cliente:`; tests de dominio con
  `asyncio.run(...)` (no hay pytest-asyncio). Scripts: `ruff check --config backend/pyproject.toml scripts` y `python -m py_compile`.
- Las tareas no ejecutan Docker ni HTTP. La verificación E2E es `scripts/verificar_entorno.py` (T35, la autoriza la persona).
- Orden: contratos y migraciones (T01–T04) → dominio puro con tests primero (T05–T16) → dobles y servicio (T17–T22) → servicio de calibración, repo y API (T23–T29) →
  simulador y script (T30–T31) → verificación (T32–T33) → README y E2E (T34–T35).
- Convenciones de datos comunes (todas las tareas): celdas `C1..C4`; diccionarios `{"C1":…, "C2":…, "C3":…, "C4":…}`; crudos enteros de 24 bits; ceros y medias en `float`.

## T01 — Contrato REST v1.2: recursos  `[ ]` `[P]`
- **Cubre:** RF-02, RF-03, RF-04, RF-23, RF-25, RF-26, RF-29, RF-30, RF-31
- **Depende de:** —
- **Archivos:** `docs/contratos/rest-v1.md` (modificar)
- **Qué hacer:** cambiar el encabezado a "REST v1 — versión 1.2 — 2026-12-13". No tocar `GET /health` ni lo ya documentado de v1.1 salvo lo indicado. Añadir una sección "Calibración y validación rápida (v1.2)"
  con **todo** el contenido de plan §3.2: cambios en `POST /dispositivo/tarar` (`cero_id`), `GET /estado` (claves `calibracion` y `cero`), objeto `prueba` (`calibracion_id`, `cero_id`, `cero_usado`, etiqueta `cal-<versión>`),
  nuevos `409` de `POST /pruebas`, `POST /pruebas/{id}/vacio`, tabla de `/calibraciones` (procedimiento, crear, capturas, abandonar, listar, detalle, retirar), objetos *procedimiento* y *captura*, tabla de
  `/validaciones-rapidas` y objeto *validación*. Cada recurso con cuerpo, éxito y errores (código HTTP + `codigo`) y un ejemplo marcado **SIMULADO**. Mantener "públicos mientras rija D-006".
- **Hecho cuando:** `grep -c "calibraciones\|validaciones-rapidas" docs/contratos/rest-v1.md` ≥ 12; contiene `SIMULADO`, `pendientes_de_guardar` y `POST /pruebas/{id}/vacio`; `git diff` no modifica la sección `GET /health`.

## T02 — Contrato REST v1.2: coordenadas, ficha, errores y cambios  `[ ]`
- **Cubre:** RF-06, RF-09, RF-14, RF-16, RF-18, RF-21, RF-23, RNF-06
- **Depende de:** T01
- **Archivos:** `docs/contratos/rest-v1.md` (modificar)
- **Qué hacer:** añadir: (a) subsección "Sistema de coordenadas del COP" con el texto de RF-06 (cuadrado de 500 mm, origen en el centro, montaje `C3 C2 / C4 C1`, +x hacia C1/C2, +y hacia C2/C3, AP = y, ML = x,
  apoyos C1 (+250,−250), C2 (+250,+250), C3 (−250,+250), C4 (−250,−250)) y las 9 + 5 posiciones de plan §3.1; (b) "Ficha de la calibración" con todos los campos de plan §3.2 y una nota con el modelo `polinomio_posicion_v1`
  (fórmulas de plan §3.1) y `repetibilidad_referencia_pct` (RNF-06); (c) ampliar la tabla de errores con los códigos nuevos de plan §3.2 ("Códigos nuevos"); (d) en "Cambios": entrada
  "1.2 (2026-12-13): aditivo. …" (recursos nuevos, claves nuevas de `/estado`, campos nuevos del objeto prueba, `cero_id` en tarar, nuevos 409; el ESP32↔backend no cambia).
- **Hecho cuando:** el archivo contiene `+x`, `polinomio_posicion_v1`, `repetibilidad_referencia_pct` y los 11 códigos `409` nuevos de plan §3.2 (`grep -c` de cada uno ≥ 1); la entrada "1.2" existe en "Cambios".

## T03 — Migración 0002 (ceros, calibraciones, validaciones rápidas)  `[ ]` `[P]`
- **Cubre:** RF-02, RF-22, RF-23, RF-24, RF-30
- **Depende de:** —
- **Archivos:** `backend/migrations/0002_calibraciones.sql` (nuevo)
- **Qué hacer:** copiar literalmente el SQL de plan §3.3 (tablas `ceros`, `calibraciones`, `validaciones_rapidas`, sus índices y el índice único parcial `calibraciones_vigente_uk`) con el comentario inicial
  `-- 0002: ceros, calibraciones y validaciones rápidas (spec 003)`. Sin `IF NOT EXISTS`, sin `BEGIN/COMMIT`, sin datos.
- **Hecho cuando:** `grep -c "CREATE TABLE" backend/migrations/0002_calibraciones.sql` = 3, contiene `calibraciones_vigente_uk` y `CHECK (NOT vigente OR estado = 'aceptada')`; no contiene `BEGIN`/`COMMIT`.

## T04 — Migración 0003 (referencias en `pruebas`)  `[ ]`
- **Cubre:** RF-03, RF-04, RF-23
- **Depende de:** T03
- **Archivos:** `backend/migrations/0003_pruebas_calibracion.sql` (nuevo)
- **Qué hacer:** copiar el `ALTER TABLE pruebas ADD COLUMN …` de plan §3.3 (`calibracion_id`, `cero_id`, `cero_usado`, `vacio_posterior_id`) con el comentario `-- 0003: referencias de la prueba a calibración y cero (spec 003)`.
  No modificar la 0001. Añadir en `backend/tests/test_migraciones.py` un test que `listar(backend/migrations)` devuelve las versiones `0001_pruebas`, `0002_calibraciones`, `0003_pruebas_calibracion` en ese orden
  (usar la constante `MIGRACIONES_DIR` de `app.infra.migraciones`).
- **Hecho cuando:** `pytest tests/test_migraciones.py -q` pasa; `git diff --stat backend/migrations/0001_pruebas.sql` vacío.

## T05 — Tests de geometría, posiciones y umbrales  `[ ]` `[P]`
- **Cubre:** RF-06, RF-09, RF-14, RF-21, RF-35, RNF-06
- **Depende de:** —
- **Archivos:** `backend/tests/test_geometria.py` (nuevo)
- **Qué hacer:** con `from app.analysis import geometria as g` (T06, plan §3.4): `pesos_estaticos` suma 1.0 (tol 1e-12) en 9 puntos cualesquiera y vale 1 en la celda y 0 en las otras tres en cada apoyo
  (`APOYOS`); cuadrantes de RF-06 (junto a C1 `φ1` es el mayor y x > 0, y < 0; análogo para C2, C3, C4); `POSICIONES_AJUSTE` tiene 9 entradas con ids `A1..A9`, pesa `"20lb"`, coordenadas exactamente las de plan §3.1;
  `POSICIONES_VALIDACION` tiene 5 (`V1..V4` con `20lb`, `V5` en (0,0) con `10lb`); ningún par (x, y, pesa) de validación coincide con uno de ajuste; `POSICIONES_RAPIDA == ("A5","A3","A7")` y todas existen en el ajuste;
  `PESAS_NOMINALES_KG == {"20lb": 9.072, "10lb": 4.536}`; `Umbrales()` tiene los valores por defecto de plan §3.1 y `a_dict()` los contiene todos; es inmutable (`dataclasses.FrozenInstanceError`); `posicion_por_id("V5")` y un id inexistente (`KeyError`).
- **Hecho cuando:** `pytest tests/test_geometria.py --collect-only -q` colecta ≥ 8 tests (fallan hasta T06).

## T06 — Implementar `analysis/geometria.py`  `[ ]`
- **Cubre:** RF-06, RF-09, RF-14, RF-21, RNF-06
- **Depende de:** T05
- **Archivos:** `backend/app/analysis/__init__.py` (vacío), `backend/app/analysis/geometria.py` (nuevos)
- **Qué hacer:** implementar exactamente las firmas de plan §3.4 (`SEMILADO_MM`, `CELDAS`, `APOYOS`, `TIPO_MODELO`, `SOFTWARE_AJUSTE`, `Posicion`, listas de posiciones, `PESAS_NOMINALES_KG`, `Umbrales`, `pesos_estaticos`, `posicion_por_id`)
  con los valores y fórmulas de plan §3.1 (`u = x/250`, `v = y/250`, `φ1 = (1+u)(1−v)/4`, `φ2 = (1+u)(1+v)/4`, `φ3 = (1−u)(1+v)/4`, `φ4 = (1−u)(1−v)/4`). Puro: solo `dataclasses` y `math`.
- **Hecho cuando:** `pytest tests/test_geometria.py -q` pasa y `ruff check app tests` sin errores.

## T07 — Tests de cero y conversión  `[ ]` `[P]`
- **Cubre:** RF-01, RF-02, RF-04, RF-05, RF-06, RF-07, RF-08, RF-35, RNF-01, RNF-03, RNF-04
- **Depende de:** —
- **Archivos:** `backend/tests/test_conversion.py` (nuevo)
- **Qué hacer:** con `from app.analysis.cero import …`, `from app.analysis.conversion import Modelo, convertir_exacto, convertir_muestra, convertir_serie, saturadas, CRUDO_MIN, CRUDO_MAX` y `from app.analysis.geometria import pesos_estaticos` (T06, T08).
  Helper del test (SIMULADO): `modelo_ideal` = `Modelo("polinomio_posicion_v1", sensibilidad={"C1":21000,"C2":-19500,"C3":22500,"C4":-20500}, coef_peso=(1,0,0,0,0,0), coef_x=(0,250,0), coef_y=(0,0,250))` y crudos
  `c_i = cero_i + s_i·masa·φ_i(x,y)` con `cero = {"C1":1000,"C2":-2000,"C3":3000,"C4":-4000}` (inventado). Casos con masa 9.072 kg: **centro (0,0), las 4 esquinas (±200, ±200) y los 4 puntos medios (0, ±200), (±200, 0)**:
  peso = masa (±0.001) y COP = (x, y) (±0.1 mm); cuadrantes de RF-06 (junto a C1 x>0,y<0; C2 x>0,y>0; C3 x<0,y>0; C4 x<0,y<0); `sum(kg_celdas) == peso_kg` (±0.002); carga de 1.9 kg → `cop_x_mm is None` y sin error, de 2.0 kg → numérico;
  sensibilidades negativas funcionan (la prueba ya las tiene); saturación: crudo `CRUDO_MAX` o `CRUDO_MIN` en una celda → `saturada True` y `celdas_saturadas == ("Ci",)`, `CRUDO_MAX-1` no; `saturadas({...})` directo; determinismo: dos llamadas iguales → `==`;
  los crudos de entrada no se modifican (copia del dict antes y después igual); redondeo: `peso_kg` con 3 decimales y COP con 1 decimal en `convertir_muestra`, `convertir_exacto` sin redondear; `Q ≤ 0` (vacío con ruido) → COP `None`, `peso_kg == Q`;
  `convertir_serie` de 5 muestras da 5 resultados; `Modelo.a_dict()`/`desde_dict` ida y vuelta (`==`). Cero: `cero_desde_lecturas` (media por celda de 3 lecturas), `cero_efectivo(ant)` → `(ant, "anterior")`, `cero_efectivo(ant, post)` → promedio y `"promedio"`.
  Rendimiento (RNF-01): 1000 llamadas a `convertir_muestra` en < 1 s y ninguna > 10 ms (medir con `time.perf_counter`); simular 600 muestras a "10 Hz" sin esperar y comprobar el máximo.
- **Hecho cuando:** `pytest tests/test_conversion.py --collect-only -q` colecta ≥ 18 tests (fallan hasta T08).

## T08 — Implementar `analysis/cero.py` y `analysis/conversion.py`  `[ ]`
- **Cubre:** RF-01, RF-02, RF-04, RF-05, RF-06, RF-07, RF-08, RNF-01, RNF-03, RNF-04
- **Depende de:** T06, T07
- **Archivos:** `backend/app/analysis/cero.py`, `backend/app/analysis/conversion.py` (nuevos)
- **Qué hacer:** implementar las firmas de plan §3.4 con las fórmulas de plan §3.1: `q_i = (c_i − z_i)/s_i`, `Q = Σ q_i`, `x̂ = 250·(q1+q2−q3−q4)/Q`, `ŷ = 250·(q2+q3−q1−q4)/Q`, `u,v` recortados a [−1.2, 1.2], polinomios de `Modelo`
  (`coef_peso` 6 términos `[1,u,v,u²,v²,uv]`, `coef_x`/`coef_y` 3 términos `[1,u,v]`), `kg_celda_i = peso·q_i/Q`; `Q ≤ 0` → `peso = Q`, `kg_celda = q_i`, COP `None`; `peso < peso_minimo_cop_kg` → COP `None`.
  `Modelo.a_dict()` devuelve listas (no tuplas) y `desde_dict` las convierte a tuplas. `Resultado.a_dict()` incluye todos los campos. `convertir_exacto` no redondea; `convertir_muestra` redondea peso y kg por celda a 3 decimales y COP a 1. No modificar los diccionarios de entrada.
  Solo `math` y `numpy` si hace falta (puede ser sin numpy). `CRUDO_MIN`/`CRUDO_MAX` iguales a los de `mensajes_dispositivo` (no importar de ahí: dominio independiente).
- **Hecho cuando:** `pytest tests/test_conversion.py -q` pasa y `ruff check app tests` sin errores.

## T09 — Tests de evaluación de capturas  `[ ]` `[P]`
- **Cubre:** RF-08, RF-11, RF-12, RF-35
- **Depende de:** —
- **Archivos:** `backend/tests/test_capturas.py` (nuevo)
- **Qué hacer:** con `from app.analysis.capturas import …` y `Umbrales` (T10, T06). Datos SIMULADOS: 40 lecturas por captura con valores constantes más una secuencia determinista pequeña (sin azar, p. ej. `±(i % 3)` cuentas) y `sens = {"C1":21000,"C2":-19500,"C3":22500,"C4":-20500}` (inventada).
  `resumir_captura`: `n == 40`, media y desviación (ddof = 1) por celda correctas, `saturada False`; con un valor `8388607` → `saturada True` y celda listada; `kg_equivalentes` respeta el signo de la sensibilidad;
  `dispersion_total_kg`: constante → 0.0; con ruido de ±2000 cuentas alternado en las 4 celdas → mayor que 0.05; `motivos_captura`: `[]` si todo bien; contiene `"saturacion"`, `"dispersion_excesiva"` (> 0.05), `"lecturas_insuficientes"` (31 lecturas; 32 pasa);
  `deriva_kg`: vacío posterior = anterior + `(+3000, 0, 0, 0)` en C1 → `3000/21000` (±1e-9) y con signo; `celdas_sin_respuesta`: 9 deltas donde C3 vale 0 en todas → `["C3"]`; si C3 llega a 1.5 kg equivalentes en una posición → `[]`; umbral exacto 1.0 no cuenta como "sin respuesta" si |Δ|/|s| ≥ 1.0.
- **Hecho cuando:** `pytest tests/test_capturas.py --collect-only -q` colecta ≥ 10 tests.

## T10 — Implementar `analysis/capturas.py`  `[ ]`
- **Cubre:** RF-08, RF-11, RF-12
- **Depende de:** T06, T09
- **Archivos:** `backend/app/analysis/capturas.py` (nuevo)
- **Qué hacer:** implementar las firmas de plan §3.4 con las reglas de plan §3.1 ("Captura válida"): dispersión = desviación estándar muestral (`numpy.std(ddof=1)`) de `T_t = Σ_i c_it/s_i`; `motivos_captura` devuelve, en este orden, `saturacion`, `lecturas_insuficientes`, `dispersion_excesiva`
  según `Umbrales`; `deriva_kg(ant, post, sens) = Σ_i (post_i − ant_i)/s_i` (con signo; el llamador compara el valor absoluto con `deriva_kg` del umbral); `celdas_sin_respuesta`: celda `Ci` listada si
  `max_p |Δ_ip/s_i| < umbral_kg`. Reutilizar `saturadas` de `app.analysis.conversion`. Sin I/O.
- **Hecho cuando:** `pytest tests/test_capturas.py -q` pasa y `ruff check app tests` sin errores.

## T11 — Tests del ajuste y del recálculo  `[ ]` `[P]`
- **Cubre:** RF-17, RF-18, RF-27, RF-35, RNF-02, RNF-04
- **Depende de:** —
- **Archivos:** `backend/tests/mecanica_simulada.py` (nuevo, helper), `backend/tests/test_ajuste.py` (nuevo)
- **Qué hacer:** `mecanica_simulada.py` (documentado como **SIMULADA**, valores inventados): `CERO`, `SENS` (las mismas constantes de plan §3.5/§3.1: cero `{"C1":120000,"C2":-85000,"C3":40000,"C4":-15000}`, sensibilidad `{"C1":21000,"C2":-19500,"C3":22500,"C4":-20500}`),
  `crudo(masa_kg, x_mm, y_mm, perdida_centro=0.15, factor_celda=None) -> dict[str,int]` con `c_i = round(cero_i + sens_i·factor_i·masa·φ_i·g)`, `g = 1 + perdida_centro·(1 − (x²+y²)/(2·200²))`, `φ_i` de plan §3.1 (implementada en el helper, no importar de `app`).
  `test_ajuste.py` (con `from app.analysis.ajuste import …`, `conversion`, `geometria`; T12): helper que arma los 9 `PuntoAjuste` (masa 9.072; `delta = crudo − cero`, sin ruido) y evalúa `V1..V5` (masas 9.072 y 4.536 en V5) con `convertir_exacto`.
  Casos: (1) **RF-18:** con `perdida_centro = 0.15` y también `0.21`, `ajustar` cumple en las 5 posiciones error de peso ≤ 2 % y error de COP ≤ 8 mm, y `modelo_por_celda` (mismos puntos) **incumple** el peso en al menos una (`> 2 %`); (2) **RF-17:** cambiar los crudos de V3 o de una "persona" y reajustar → `Modelo.a_dict()` idéntico (el ajuste solo recibe los 9 puntos);
  `ajustar` con 8 o 10 puntos → `ErrorAjuste`; (3) con la mecánica sin pérdida (`perdida_centro = 0`) el modelo acierta; (4) signos: las sensibilidades ajustadas conservan el signo de las simuladas; (5) celda muerta (C3 con `factor_celda = 0`) → `ErrorAjuste` (s_i = 0); (6) RNF-02: `ajustar` < 10 s (en la práctica ms); (7) RNF-04: dos llamadas → `a_dict()` iguales y un modelo recargado con `desde_dict(a_dict())` da resultados idénticos;
  (8) **RF-27:** dos modelos (de `perdida_centro` 0.10 y 0.20) convierten la misma serie de 5 muestras crudas con el mismo cero → resultados distintos, y las muestras (copia previa) no cambian.
- **Hecho cuando:** `pytest tests/test_ajuste.py --collect-only -q` colecta ≥ 8 tests (fallan hasta T12).

## T12 — Implementar `analysis/ajuste.py`  `[ ]`
- **Cubre:** RF-17, RF-18, RF-27, RNF-02, RNF-04
- **Depende de:** T08, T11
- **Archivos:** `backend/app/analysis/ajuste.py` (nuevo)
- **Qué hacer:** implementar `ErrorAjuste`, `PuntoAjuste`, `modelo_por_celda` y `ajustar` según plan §3.1 "Ajuste" y §3.4: etapa 1 `s_i = Σ Δ_ip·F_ip / Σ F_ip²` con `F_ip = masa_p·φ_i(x_p,y_p)`; etapa 2 `lstsq` de `masa_p/Q_p` sobre `[1,u,v,u²,v²,uv]` con `u = x̂_p/250`, `v = ŷ_p/250` (sin recorte en el ajuste: usar los mismos
  `x̂`,`ŷ` que la conversión; usar el recorte a ±1.2 igual que en `conversion`); etapa 3 `lstsq` de `x_p` y `y_p` sobre `[1,u,v]`. Usar `numpy.linalg.lstsq(..., rcond=None)`. `ajustar` exige exactamente 9 puntos con ids `A1..A9`
  (si no, `ErrorAjuste`); lanza `ErrorAjuste` si alguna `s_i` no es finita o es 0, o si el rango de la matriz es < 6. Devuelve `Modelo(TIPO_MODELO, …)` con `float` de Python (`float(x)`). `modelo_por_celda` devuelve la línea base con `coef_peso=(1,0,0,0,0,0)`, `coef_x=(0,250,0)`, `coef_y=(0,0,250)`. No modificar la entrada.
- **Hecho cuando:** `pytest tests/test_ajuste.py -q` pasa y `ruff check app tests` sin errores.

## T13 — Tests de métricas y criterios  `[ ]` `[P]`
- **Cubre:** RF-19, RF-20, RF-21, RNF-06, RF-35
- **Depende de:** —
- **Archivos:** `backend/tests/test_evaluacion.py` (nuevo)
- **Qué hacer:** con `from app.analysis.evaluacion import …`, `Modelo` ideal como en T07 (SIMULADO). `metricas_posicion`: un `PuntoMedida` con crudo generado para masa 9.072 en (100, 100) y modelo ideal → `error_kg ≈ 0`, `error_pct ≈ 0`, `error_cop_mm ≈ 0` (±0.05), campos `posicion, x_mm, y_mm, masa_kg, peso_kg, error_kg, error_pct, cop_x_mm, cop_y_mm, error_cop_mm`;
  con crudos de 2.5 % más carga → `error_pct ≈ 2.5`; `metricas_persona`: peso 70.0 con referencia 70.0 → `error_pct ≈ 0`, incluye `peso_referencia_kg`, `incertidumbre_kg == 0.1`, y `desplazamiento_cero` con `por_celda_cuentas`, `por_celda_kg` y `total_kg` correctos (vacío posterior = anterior + `(+2100, 0, 0, 0)` en C1 con `s1 = 21000` → `por_celda_kg["C1"] == 0.1`);
  `resumen_grupo`: máximo y media de `|error_pct|` y de `error_cop_mm` para 3 filas conocidas; `evaluar_criterios`: `[]` si todo ≤ umbrales (peso 2.0 exacto y COP 5.0 exacto cuentan como aceptados); un fallo de peso en `V2` (2.4 %) → una entrada `{"criterio":"peso_validacion","posicion":"V2","valor":2.4,"umbral":2.0,"exceso":0.4}` (exceso ±1e-9);
  un fallo de COP en `V5` (6.1 mm) → `cop_validacion`; persona con 3 % → `peso_persona` con `posicion "P"`; varios fallos → varias entradas; con `Umbrales(peso_pct=4.0)` el mismo 2.4 % pasa (RF-21: la función evalúa con los umbrales recibidos y no guarda estado); los residuos de ajuste y el desplazamiento del cero **no** generan criterios.
- **Hecho cuando:** `pytest tests/test_evaluacion.py --collect-only -q` colecta ≥ 8 tests.

## T14 — Implementar `analysis/evaluacion.py`  `[ ]`
- **Cubre:** RF-19, RF-20, RF-21, RNF-06
- **Depende de:** T08, T13
- **Archivos:** `backend/app/analysis/evaluacion.py` (nuevo)
- **Qué hacer:** implementar `PuntoMedida`, `metricas_posicion`, `metricas_persona`, `resumen_grupo`, `evaluar_criterios` (plan §3.1 "Métricas" y "Criterios", §3.4). Convertir con `convertir_exacto(crudo, cero, modelo, umbrales.peso_minimo_cop_kg)` (sin redondear);
  si el COP es `None`, `error_cop_mm = None` y se cuenta como fallo `cop_validacion` con `valor = None`. `error_pct = 100·error_kg/masa`. Criterios: `abs(error_pct) > peso_pct` → `peso_validacion`; `error_cop_mm > cop_mm` → `cop_validacion`; persona `abs(error_pct) > persona_pct` → `peso_persona` (posición `"P"`).
  `exceso = valor − umbral`. Redondear los números que se guardan en las métricas a 6 decimales (la presentación a 3/1 decimales es del REST). Sin I/O.
- **Hecho cuando:** `pytest tests/test_evaluacion.py -q` pasa y `ruff check app tests` sin errores.

## T15 — Tests de la máquina de pasos  `[ ]` `[P]`
- **Cubre:** RF-09, RF-10, RF-15, RF-29
- **Depende de:** —
- **Archivos:** `backend/tests/test_procedimiento.py` (nuevo)
- **Qué hacer:** con `from app.domain.procedimiento import Paso, Procedimiento, pasos_calibracion, pasos_validacion_rapida` (T16). `pasos_calibracion()` tiene 45 pasos: orden `A1..A9` (cada uno `vacio_ant`, `carga`, `vacio_post`), luego `V1..V5`, luego persona (`P:vacio_ant`, `P:carga`, `P:vacio_post`); ids `"A1:vacio_ant"`, `"A1:carga"`, `"V5:vacio_post"`, `"P:carga"`;
  `grupo` `ajuste|validacion|persona`; `pesa` de `A*` y `V1..V4` = `"20lb"`, de `V5` = `"10lb"`, de persona `None`; `vacio_*` llevan `pesa None`. `pasos_validacion_rapida()` tiene 9 pasos para `A5`, `A3`, `A7` en ese orden. `Procedimiento`: `siguiente()` empieza en el primer paso; `registrar` del paso correcto avanza (`completados`);
  `registrar` de un paso que no es el siguiente → `ValueError`; `reiniciar_posicion("A2")` borra las capturas de A2 y `siguiente()` vuelve a `A2:vacio_ant`; `reiniciar_posicion(None)` borra las de persona; `completo` es `True` solo tras registrar todos; `siguiente()` es `None` al final; `total == 45`.
- **Hecho cuando:** `pytest tests/test_procedimiento.py --collect-only -q` colecta ≥ 8 tests.

## T16 — Implementar `domain/procedimiento.py`  `[ ]`
- **Cubre:** RF-09, RF-10, RF-15, RF-29
- **Depende de:** T06, T15
- **Archivos:** `backend/app/domain/procedimiento.py` (nuevo)
- **Qué hacer:** implementar `Paso`, `pasos_calibracion`, `pasos_validacion_rapida` y `Procedimiento` según plan §3.4. Construir los pasos desde `POSICIONES_AJUSTE`, `POSICIONES_VALIDACION` y `POSICIONES_RAPIDA` de `app.analysis.geometria`. `Procedimiento(tipo, pasos)` guarda `capturas: dict[str, dict]` (id de paso → captura) y el índice del siguiente.
  `registrar(paso_id, captura)` lanza `ValueError` si `paso_id` no es el siguiente. `reiniciar_posicion(pos)` elimina las capturas de los pasos cuya `posicion` sea `pos` (los de persona tienen `posicion "P"` internamente; `None` equivale a `"P"`) y retrocede el índice al primer paso de esa posición. Puro.
- **Hecho cuando:** `pytest tests/test_procedimiento.py -q` pasa y `ruff check app tests` sin errores.

## T17 — Dobles de prueba ampliados  `[ ]`
- **Cubre:** RF-11, RF-23, RF-35, RNF-11
- **Depende de:** T08, T16
- **Archivos:** `backend/tests/falsos.py` (modificar), `backend/tests/conftest.py` (modificar)
- **Qué hacer:** (1) `RepoMemoria.crear(...)` acepta además `calibracion_id=None, cero_id=None, cero_usado=None` y los guarda en el registro; añadir `obtener(prueba_id) -> dict | None` y `asociar_vacio_posterior(prueba_id, cero_id)` (guarda `vacio_posterior_id` y pone `cero_usado = "promedio"`).
  (2) Nueva clase `RepoCalibracionesMemoria` que implementa el Protocol `RepoCalibraciones` de plan §3.4 con diccionarios: `ceros`, `calibraciones`, `validaciones`; flags `falla` (todas las operaciones lanzan `RuntimeError("pg caida")`) y `falla_guardar` (solo `guardar_calibracion`/`guardar_validacion`);
  `contexto(origen)` devuelve la estructura de plan §3.4 (vigente del origen, última validación de esa vigente por `terminada_en`, último cero de fuente `tara`); `guardar_calibracion(..., estado="aceptada")` pone la vigente anterior del mismo origen en `vigente=False` y `reemplazada_en` y esta en `vigente=True`; `guardar_validacion` con resultado marca `en_duda` (`falla` → True, `pasa` → False);
  `version` correlativa; `cerrar_huerfanas` pasa `en_curso` a `incompleta`; fechas con el reloj `datetime.now(UTC)` o un atributo `ahora` inyectable (callable) para poder envejecer ceros y validaciones en los tests.
  (3) `ConexionFalsa`: nuevo atributo `generador` (callable `(seq:int) -> dict` de crudos; por defecto `None`) y `intervalo_s` (por defecto 0.005). Si `auto == "aceptado"` y `generador` está definido, tras responder a `iniciar` lanza `asyncio.create_task` que, mientras no reciba `detener`, llama a `servicio.procesar_mensaje(muestra_json_crudos(prueba_id, seq, generador(seq)))` cada `intervalo_s`;
  `detener` para la tarea. Helper `muestra_json_crudos(prueba_id, seq, celdas, t_ms=0)` (como `muestra_json` pero con los crudos dados). `tarar` de la conexión devuelve `self.vacio` (atributo con el dict, por defecto el actual).
  (4) `conftest.py`: la fixture autouse instala también `app.state.calibraciones = ServicioCalibracion(servicio, RepoCalibracionesMemoria())` (el módulo se crea en T25: importar de forma diferida dentro de la fixture y, mientras T25 no exista, el `ImportError` se ignora con `try/except ImportError`; T29 quita ese `try`).
- **Hecho cuando:** `pytest -q` completo sigue pasando (los 100+ tests anteriores) y `ruff check app tests` sin errores.

## T18 — Tests de capturas y bloqueos en `ServicioPruebas`  `[ ]`
- **Cubre:** RF-10, RF-11, RF-35
- **Depende de:** T17
- **Archivos:** `backend/tests/test_servicio_captura.py` (nuevo)
- **Qué hacer:** con `falsos.py` y `asyncio.run`; `monkeypatch.setattr(servicio, "CAPTURA_S", 0.3)` y `intervalo_s = 0.01`. Casos: (1) `capturar()` con `generador` constante devuelve `Captura` con ≥ 20 muestras (dicts C1..C4 enteros), `contadores["validas"] == len(muestras)`, la conexión recibió `iniciar` con un UUID y luego `detener` con el mismo, y no queda adquisición activa (`estado()["prueba_activa"] is None`); no crea registros en `RepoMemoria`.
  (2) sin dispositivo → `ErrorDominio("dispositivo_no_conectado")`; (3) con prueba activa → `prueba_activa`; (4) con `bloquear(obj)` activo → `iniciar`, `tarar` y `vacio_posterior` lanzan `procedimiento_en_curso` (409), `capturar` sí funciona; tras `liberar` vuelven a funcionar; (5) `dispositivo_desconectado(conn)` durante una captura: `capturar` lanza `dispositivo_no_conectado` y se llamó `interrumpir("dispositivo_desconectado")` en el objeto bloqueado (usar un doble con `async def interrumpir(self, motivo)` que lo anota);
  (6) muestras inválidas (decimal) durante la captura no entran en `muestras`; (7) dos `capturar` simultáneos → uno falla con `operacion_en_curso`; (8) las muestras de una captura no suman a `descartadas_sin_prueba`.
- **Hecho cuando:** `pytest tests/test_servicio_captura.py --collect-only -q` colecta ≥ 8 tests (fallan hasta T19).

## T19 — Implementar `capturar` y bloqueo en `ServicioPruebas`  `[ ]`
- **Cubre:** RF-10, RF-11, spec §7
- **Depende de:** T18
- **Archivos:** `backend/app/acquisition/servicio.py` (modificar)
- **Qué hacer:** añadir `CAPTURA_S = 4.0`, la dataclass `Captura` y los métodos de plan §3.4: `bloquear(proc)` / `liberar(proc)` (guarda `self._procedimiento`), `capturar(duracion_s=CAPTURA_S)`. `capturar`: mismas guardas que `tarar` (prueba activa → `prueba_activa`, `_ocupado` → `operacion_en_curso`, sin dispositivo → `dispositivo_no_conectado`);
  pone `_ocupado = True`, crea un `SeguimientoPrueba` con id `str(uuid.uuid4())`, lo guarda en `self._captura` (nuevo atributo, junto con `_captura_muestras: list`) y envía `iniciar` con ese id (timeouts y errores 502/504 como en `iniciar`, sin tocar PostgreSQL); `await asyncio.sleep(duracion_s)`; deja `self._captura = None` **antes** de enviar `detener` y vuelve a mirar si el dispositivo sigue conectado (si no → `ErrorDominio("dispositivo_no_conectado", …, 409)`); devuelve `Captura(id, muestras, t_ms, contadores.a_dict(frecuencia))`.
  En `_procesar_muestra`: si hay `_captura` y el `prueba_id` coincide, validar con `validar_muestra`, registrar con `registrar_valida`/`registrar_invalida` y, si es válida, añadir `muestra.celdas_crudo` y `muestra.t_ms`; **sin `await`** y sin tocar `_descartadas_sin_prueba`. `iniciar`, `tarar` y el nuevo `vacio_posterior` (T22) lanzan `ErrorDominio("procedimiento_en_curso", "Hay un procedimiento de calibración en curso", 409)` si `self._procedimiento` no es `None` (comprobar después de `prueba_activa`/`operacion_en_curso`/`dispositivo_no_conectado`).
  `dispositivo_desconectado`: tras limpiar, si hay `_procedimiento`, `await self._procedimiento.interrumpir("dispositivo_desconectado")` (capturar excepciones con `# noqa: BLE001` y registrar en log) y si había `_captura`, ponerla en `None`. No importar `ServicioCalibracion` (acoplamiento por duck typing).
- **Hecho cuando:** `pytest -q` completo pasa (incluye `test_servicio_captura.py`) y `ruff check app tests` sin errores.

## T20 — Tests de contexto de calibración en `iniciar`, tara con cero y vacío posterior  `[ ]` `[P]`
- **Cubre:** RF-02, RF-03, RF-04, RF-28, RF-31
- **Depende de:** T17
- **Archivos:** `backend/tests/test_servicio_contexto.py` (nuevo), `backend/tests/test_prueba.py` (modificar)
- **Qué hacer:** `ServicioPruebas(RepoMemoria(), ahora=..., contexto=RepoCalibracionesMemoria())` con relojes inyectables; sembrar la memoria directamente (`repo_cal.calibraciones[...]`, `repo_cal.ceros[...]`, `repo_cal.validaciones[...]`) o con helpers. Casos de `iniciar(1, 30)`:
  **origen `real`:** sin vigente → 409 `sin_calibracion_vigente`; vigente `en_duda` → `calibracion_en_duda`; vigente sin validación `pasa` → `validacion_rapida_requerida`; validación `pasa` de hace 13 h → `validacion_rapida_requerida`; validación `falla` más reciente → `calibracion_en_duda`; sin cero → `cero_desactualizado`; cero de 301 s → `cero_desactualizado`; cero de 299 s → éxito;
  en cada 409 no se crea registro en `RepoMemoria` ni se envía `iniciar`; orden de las comprobaciones (sin vigente + sin cero → `sin_calibracion_vigente`); éxito: registro con `calibracion = "cal-<versión>"`, `calibracion_id`, `cero_id`, `cero_usado == "anterior"`, y el objeto REST de la prueba las contiene.
  **origen `simulado`:** con vigente simulada y cero → asociados; sin vigente o sin cero → `calibracion == "SIMULADO"`, ids `None`, sin 409; una vigente de origen `real` **no** se asocia a un dispositivo `simulado` ni al revés (RF-28: el contexto se pide con el origen del dispositivo; la memoria separa orígenes); sin `contexto` inyectado el comportamiento es el de la 002.
  PostgreSQL caído (`falla = True` en el repo de calibraciones) con origen real → `postgres_no_disponible` 503.
  **tarar:** éxito registra un cero (`ceros` con `valores` = `vacio_crudo`, `lecturas`, `fuente "tara"`, origen) y la respuesta lleva `cero_id`; con el repo de calibraciones caído → `postgres_no_disponible` y `ultimo_vacio` sin cambios; sin `contexto` no registra.
  **vacío posterior:** `vacio_posterior(prueba_id)` de una prueba terminada con cero → 200 con `cero_id`, registro con `vacio_posterior_id` y `cero_usado == "promedio"`; `prueba_no_encontrada` (404); prueba activa → `prueba_activa`; prueba sin cero → `prueba_sin_cero`; segunda vez → `vacio_ya_registrado`.
  `test_prueba.py`: `SeguimientoPrueba(..., calibracion_id=None, cero_id=None, cero_usado=None)` (parámetros con valor por defecto) y `a_dict` contiene `calibracion_id`, `cero_id`, `cero_usado`.
- **Hecho cuando:** `pytest tests/test_servicio_contexto.py tests/test_prueba.py --collect-only -q` colecta ≥ 22 tests (fallan hasta T21–T22).

## T21 — `SeguimientoPrueba` y repositorio de pruebas con ids de calibración  `[ ]`
- **Cubre:** RF-03, RF-04, RF-23
- **Depende de:** T17
- **Archivos:** `backend/app/domain/prueba.py` (modificar), `backend/app/infra/pruebas_repo.py` (modificar)
- **Qué hacer:** `SeguimientoPrueba.__init__` gana `calibracion_id: str | None = None, cero_id: str | None = None, cero_usado: str | None = None` (al final, con valor por defecto) y `a_dict` los añade como claves (`calibracion_id`, `cero_id`, `cero_usado`). `RepoPostgres.crear` acepta los tres kwargs opcionales
  (`calibracion_id`, `cero_id`, `cero_usado`) e `INSERT` con las columnas nuevas (siempre con parámetros `%s`; UUID como `str`). Añadir `obtener(prueba_id) -> dict | None` (`SELECT id, estado, origen, cero_id, vacio_posterior_id FROM pruebas WHERE id=%s`; devuelve claves con esos nombres, ids como `str` o `None`) y
  `asociar_vacio_posterior(prueba_id, cero_id)` (`UPDATE pruebas SET vacio_posterior_id=%s, cero_usado='promedio' WHERE id=%s`). No capturar excepciones (las trata el servicio). Actualizar el Protocol `RepoPruebas` en `servicio.py` solo en T22.
- **Hecho cuando:** `pytest tests/test_prueba.py -q` pasa y `ruff check app tests` sin errores; `python -m py_compile backend/app/infra/pruebas_repo.py`.

## T22 — Implementar contexto, tara con cero y vacío posterior en `ServicioPruebas`  `[ ]`
- **Cubre:** RF-02, RF-03, RF-04, RF-28, RF-31
- **Depende de:** T19, T20, T21
- **Archivos:** `backend/app/acquisition/servicio.py` (modificar)
- **Qué hacer:** (1) `__init__(…, contexto: ContextoCalibracion | None = None)`; Protocol `ContextoCalibracion` (§3.4) y actualizar `RepoPruebas` con los kwargs nuevos de `crear` y los métodos `obtener`/`asociar_vacio_posterior`. Constantes `ANTIGUEDAD_CERO_MAX_S = 300`, `VALIDEZ_VALIDACION_H = 12`.
  (2) `iniciar`: tras las guardas existentes y `procedimiento_en_curso`, si `self._contexto` no es `None`, `ctx = await asyncio.to_thread(self._contexto.contexto, info.origen)` (cualquier excepción → `postgres_no_disponible` 503, sin crear registro). Origen `real`: comprobar en este orden `sin_calibracion_vigente`, `calibracion_en_duda`
  (vigente `en_duda` **o** última validación con resultado `falla`), `validacion_rapida_requerida` (no hay validación `pasa` con `terminada_en` ≥ `ahora − 12 h`), `cero_desactualizado` (sin cero o `ahora − creado_en > 300 s`), todos `ErrorDominio(codigo, mensaje, 409)`. Origen `simulado`: si hay vigente **y** cero → asociar; si no → legacy. Cuando se asocia:
  `calibracion = f"cal-{version}"`, `calibracion_id`, `cero_id`, `cero_usado = "anterior"` pasados a `repo.crear` y `SeguimientoPrueba`. Si no hay `contexto` o no se asocia: `calibracion_para(origen)` como hoy. Origen real con todo correcto también asocia.
  (3) `tarar`: tras recibir un vacío válido y **antes** de actualizar `_ultima_tara`/`_ultimo_vacio`, si hay `contexto`, registrar el cero con `asyncio.to_thread(self._contexto.crear_cero, origen, "tara", vacio_crudo, lecturas, None)` (el Protocol `ContextoCalibracion` incluye `crear_cero`); fallo → `ErrorDominio("postgres_no_disponible", …, 503)` sin cambiar el estado; la respuesta añade `"cero_id"`.
  (4) `vacio_posterior(prueba_id)`: guardas de `tarar` (+ `procedimiento_en_curso`), `repo.obtener` (`None` → `prueba_no_encontrada` 404; estado `activa` → `prueba_activa` 409; sin `cero_id` → `prueba_sin_cero` 409; con `vacio_posterior_id` → `vacio_ya_registrado` 409), medir el vacío con el mismo mecanismo de `tarar` (extraer un método privado `_medir_vacio()` compartido que devuelve `Respuesta` validada o lanza 502/504), registrar el cero con fuente `"posterior_prueba"`, `repo.asociar_vacio_posterior` y devolver `{"prueba": {…id, cero_usado "promedio", …}, "cero_id", "vacio_crudo", "lecturas"}`; **no** cambia `_ultima_tara`/`_ultimo_vacio`.
  Mantener el comportamiento anterior cuando `contexto is None` (los tests actuales siguen pasando).
- **Hecho cuando:** `pytest -q` completo pasa y `ruff check app tests` sin errores.

## T23 — Tests de `ServicioCalibracion`: calibración  `[ ]`
- **Cubre:** RF-10, RF-12, RF-13, RF-14, RF-15, RF-16, RF-17, RF-20, RF-21, RF-22, RF-23, RF-24, RNF-07
- **Depende de:** T14, T17, T19
- **Archivos:** `backend/tests/test_servicio_calibracion.py` (nuevo)
- **Qué hacer:** con `falsos.py`, `mecanica_simulada.py` y `asyncio.run`; `ServicioPruebas(RepoMemoria(), contexto=repo_cal)` + `ServicioCalibracion(servicio, repo_cal)`; `ConexionFalsa.generador` produce crudos con la mecánica SIMULADA según una "carga actual" mutable (`estado_sim = {"masa":0,"x":0,"y":0}`; `generador = lambda seq: crudo(**estado_sim)`);
  `monkeypatch.setattr(servicio_mod, "CAPTURA_S", 0.3)` (también el de `calibracion` si lo define) y `intervalo_s = 0.01`; umbral `lecturas_minimas` reducido pasando `Umbrales(lecturas_minimas=10)` al servicio (parámetro opcional `umbrales` del constructor). Helper `recorrer(svc, cal_id, mover)` que ejecuta todos los pasos llamando a `capturar` y ajusta `estado_sim` según el paso (vacío → masa 0; carga → masa y (x, y) de la posición; persona → 70.0 kg SIMULADOS en (10, −5)).
  Casos: (1) `iniciar_calibracion(sens, pesas)` → fila `en_curso` en el repo, `siguiente_paso == "A1:vacio_ant"`, `total == 45`, el servicio de pruebas queda bloqueado (`POST` de prueba → `procedimiento_en_curso`); sensibilidades con un 0 o NaN → 422 (`ErrorDominio("sensibilidad_invalida", …, 422)`); sin dispositivo/con prueba activa/otro procedimiento → 409.
  (2) procedimiento completo con la mecánica sin perturbaciones → la última `capturar` devuelve `resultado` con `estado "aceptada"`, `vigente True`, `origen "simulado"`, `modelo.tipo`, `software_ajuste`, `umbrales` con los de plan §3.1, `metricas` con 9 + 4 + 1 filas y `persona` con `peso_referencia_kg`, `incertidumbre_kg == 0.1`, sin claves de identidad (`nombre`, `id_persona`…); capturas con `pesa` y `masa_verificada_kg` en las de carga; el repo tiene la calibración con las capturas; el servicio de pruebas queda desbloqueado.
  (3) segunda calibración aceptada del mismo origen → la nueva vigente, la anterior `vigente False` con `reemplazada_en`, nunca dos vigentes (comprobar tras cada paso del reemplazo). (4) cambio de mecánica (`factor_celda` de C1 = 1.25) tras el paso `A9:vacio_post` → `rechazada` con `criterios_fallidos` no vacío, `vigente False`, la vigente anterior intacta (RF-22).
  (5) captura rechazada por ruido (generador con ruido alto) → `captura.valida False`, `motivos` con `dispersion_excesiva`, `siguiente_paso` no cambia, `rechazos` crece; repetir con el generador limpio avanza; por saturación (crudo `8388607`) → `saturacion`; por deriva (generador con deriva entre vacíos) en `A1:vacio_post` → `deriva_excesiva` y `siguiente_paso == "A1:vacio_ant"`.
  (6) `paso_inesperado` (409 con el esperado) al capturar otro paso; `P:carga` sin `peso_referencia_kg` → `peso_referencia_requerido` 422. (7) `abandonar` → `incompleta` en el repo, vigente previa sin cambios, servicio desbloqueado; `capturar` después → `procedimiento_no_activo` (RF-15: no se reanuda); desconexión del dispositivo a mitad (`servicio.dispositivo_desconectado(conn)`) → `incompleta`. (8) celda muerta (C3 sin respuesta) → `rechazada` con criterio `celda_no_responde` y `celda "C3"`, sin modelo.
  (9) PostgreSQL caído al terminar (`falla_guardar = True`): la última captura lanza `calibracion_no_guardada` 503, la calibración **no** es vigente y `estado()["calibracion"]["pendientes_de_guardar"]` la lista; con `falla_guardar = False`, `reintentar_pendientes()` devuelve 1 y queda vigente. (10) `hacer_vigente` de una `rechazada` → `calibracion_no_aceptada` (RF-22). (11) la repetición a mitad de una calibración con `en_curso` no deja dos filas `en_curso`.
  (12) inmutabilidad: `detalle` dos veces seguidas con una consulta intermedia → `==`.
- **Hecho cuando:** `pytest tests/test_servicio_calibracion.py --collect-only -q` colecta ≥ 14 tests (fallan hasta T25).

## T24 — Tests de `ServicioCalibracion`: validación rápida, retirada y estado  `[ ]`
- **Cubre:** RF-22, RF-24, RF-25, RF-26, RF-29, RF-30, RF-31
- **Depende de:** T17, T19
- **Archivos:** `backend/tests/test_servicio_validacion_rapida.py` (nuevo)
- **Qué hacer:** mismo montaje que T23; sembrar en `RepoCalibracionesMemoria` una calibración `aceptada` y vigente con `ficha` que contenga `modelo` (obtenido con `ajustar` sobre los 9 puntos de la mecánica SIMULADA sin perturbaciones, vía helper del test) y `pesas = {"20lb": {"masa_verificada_kg": 9.072}, "10lb": {…}}`.
  Casos: (1) `iniciar_validacion_rapida` sin vigente → 409 `sin_calibracion_vigente`; con vigente → 9 pasos `A5, A3, A7`, bloquea el servicio. (2) recorrido con mecánica correcta → `resultado "pasa"`, `valida_hasta == terminada_en + 12 h`, `errores` por posición, umbrales `peso_pct 2.0`/`cop_mm 5.0`, `en_duda False`; el contexto del repo muestra la validación `pasa`; un `iniciar` de prueba **real** pasa entonces el control de validación (con cero reciente).
  (3) con `factor_celda["C1"] = 1.25` → `falla`, la calibración `en_duda True`; `iniciar` de prueba real → `calibracion_en_duda`; repetir con mecánica correcta → `pasa` y `en_duda False`. (4) validación de hace 13 h (reloj/`ahora` inyectado) → el contexto la considera vencida y `estado()` marca `"vigente": false`. (5) captura rechazada (ruido) no avanza; abandono → `incompleta` y no cambia `en_duda`; desconexión → `incompleta`.
  (6) `retirar(id, "estructura movida")` → `vigente False`, `retirada_en` y `motivo_retirada` en el detalle, `estado()` sin vigente para el origen; `retirar` sin motivo (vacío) → 422 `motivo_requerido`; calibración no vigente → 409 `calibracion_no_vigente`; id inexistente → 404 `calibracion_no_encontrada`; tras retirar, una prueba real → `sin_calibracion_vigente`.
  (7) `listar()` devuelve todas con `version, creada_en, origen, estado, vigente, en_duda, reemplazada, metricas_resumen`; `detalle(id, incluir_crudos=False)` no trae `muestras` y con `True` sí. (8) `estado()` tiene las claves de plan §3.2 (`calibracion.disponible/vigente/en_curso/pendientes_de_guardar`, `cero`); con `falla = True` → `{"calibracion": {"disponible": False}, "cero": None}`. (9) `arrancar()` pasa `en_curso` a `incompleta`. (10) RF-28: una vigente `real` y un dispositivo `simulado` → la vigente simulada no existe → `iniciar_validacion_rapida` lanza `sin_calibracion_vigente`.
- **Hecho cuando:** `pytest tests/test_servicio_validacion_rapida.py --collect-only -q` colecta ≥ 10 tests (fallan hasta T26).

## T25 — Implementar `ServicioCalibracion` (calibración)  `[ ]`
- **Cubre:** RF-09, RF-10, RF-11, RF-12, RF-13, RF-14, RF-15, RF-16, RF-17, RF-18, RF-19, RF-20, RF-21, RF-22, RF-23, RF-24, RNF-02, RNF-07
- **Depende de:** T12, T14, T16, T22, T23
- **Archivos:** `backend/app/acquisition/calibracion.py` (nuevo)
- **Qué hacer:** crear el módulo con el Protocol `RepoCalibraciones` y `ServicioCalibracion` de plan §3.4 (constructor con `umbrales: Umbrales = Umbrales()` opcional). En esta tarea: `procedimiento_descripcion`, `iniciar_calibracion`, `capturar` (parte calibración), `abandonar`, `interrumpir`, `reintentar_pendientes`, `arrancar`, `hacer_vigente` y el cierre.
  `iniciar_calibracion(sensibilidad_aprox, pesas)`: validar (4 números finitos ≠ 0; pesas `20lb` y `10lb` finitas > 0, si no `ErrorDominio("sensibilidad_invalida"|"pesas_invalidas", …, 422)`); guardas: sin dispositivo → 409; `ServicioPruebas` con prueba activa → `prueba_activa`; ya hay procedimiento → `procedimiento_en_curso`; crear la fila (`repo.crear_calibracion(origen, firmware, ficha_inicial)` por `to_thread`; fallo → `postgres_no_disponible` 503), crear `Procedimiento("calibracion", pasos_calibracion())`, llamar `servicio.bloquear(self)` y devolver el objeto *procedimiento* (plan §3.2, con `indicacion` en español por paso, p. ej. "Deje la plataforma vacía", "Coloque la pesa 20lb en A3 (x=200 mm, y=200 mm)", "Persona de pie, quieta").
  `capturar(procedimiento_id, paso_id, peso_referencia_kg, incertidumbre_kg)`: validar id (`procedimiento_no_encontrado` 404 / `procedimiento_no_activo` 409) y paso (`paso_inesperado` 409 con `esperado` en el mensaje); `P:carga` exige `peso_referencia_kg > 0`; `captura = await servicio.capturar(CAPTURA_S)` (errores del dispositivo `dispositivo_no_conectado` → `interrumpir`; `502/504` se propagan y el paso sigue pendiente); resumir (`resumir_captura`), dispersión (`dispersion_total_kg` con `sensibilidad_aprox`), `motivos_captura`; para `vacio_post` comparar con el `vacio_ant` de la misma posición (`abs(deriva_kg) > umbrales.deriva_kg` → `deriva_excesiva`; en ese caso `reiniciar_posicion`); cada rechazo se anota en `rechazos` (`{paso, motivos, en}`); captura válida → `procedimiento.registrar(paso_id, {id, paso, posicion, pesa, masa_verificada_kg (de `pesas` para pasos de carga), media, desviacion, lecturas: n, muestras: {Ci: [...]}, dispersion_kg})`.
  Al completarse: `finalizar` mide el tiempo (`duracion_ajuste_s`) y: (a) para cada posición `A*`: `cero_efectivo(media vacio_ant, media vacio_post)` y `PuntoAjuste(delta = media_carga − cero)`; (b) `celdas_sin_respuesta(deltas, sensibilidad_aprox, umbrales.celda_sin_respuesta_kg)` → si no vacío: estado `rechazada`, criterios `celda_no_responde`, **sin modelo**; si no: `ajustar` (si `ErrorAjuste` → `rechazada` con criterio `ajuste_no_posible`); (c) métricas con `metricas_posicion` para `A1..A9` y `V1..V5` y `metricas_persona`, `resumen_grupo`, `evaluar_criterios`; estado `aceptada` si no hay criterios fallidos; (d) ficha completa (plan §3.2 "Ficha": posiciones, pesas con `masa_verificada_kg`, `sensibilidad_aprox`, `modelo {tipo, parametros: Modelo.a_dict(), software_ajuste}`, `umbrales: Umbrales.a_dict()`, `metricas`, `criterios_fallidos`, `persona`, `rechazos`, `repetibilidad_referencia_pct`, `duracion_ajuste_s`, `coordenadas`) y lista de capturas; (e) `repo.guardar_calibracion(...)` por `to_thread` (una transacción; `aceptada` → vigente automática). Si el guardado falla: guardar `(id, estado, ficha, capturas)` en `_pendientes`, liberar el bloqueo y lanzar `ErrorDominio("calibracion_no_guardada", …, 503)`; `reintentar_pendientes` intenta guardarlos y devuelve cuántos guardó.
  `abandonar`/`interrumpir(motivo)`: idempotentes; guardan lo capturado con estado `incompleta` (`repo.guardar_calibracion`), liberan el bloqueo (`servicio.liberar(self)`) y vacían el procedimiento; si el guardado falla se anota en el log (no se propaga). `hacer_vigente(id)`: si el estado no es `aceptada` → `calibracion_no_aceptada` 409. `arrancar()` llama a `repo.cerrar_huerfanas()` (errores solo al log). El servicio no guarda ningún dato personal: solo `peso_referencia_kg` e `incertidumbre_kg`.
- **Hecho cuando:** `pytest tests/test_servicio_calibracion.py -q` pasa, `pytest -q` completo pasa y `ruff check app tests` sin errores.

## T26 — Implementar `ServicioCalibracion` (validación rápida, retirada, consulta, estado)  `[ ]`
- **Cubre:** RF-22, RF-24, RF-25, RF-26, RF-29, RF-30, RF-31, RF-28
- **Depende de:** T24, T25
- **Archivos:** `backend/app/acquisition/calibracion.py` (modificar)
- **Qué hacer:** añadir `iniciar_validacion_rapida` (contexto del origen del dispositivo → sin vigente: `sin_calibracion_vigente` 409; guardas y bloqueo como la calibración; `Procedimiento("validacion_rapida", pasos_validacion_rapida())`; masa = `ficha["pesas"]["20lb"]["masa_verificada_kg"]` de la vigente; el modelo y la sensibilidad ajustada de `ficha["modelo"]["parametros"]` se usan para las reglas de captura),
  la rama de validación rápida de `capturar` (mismas reglas de captura; al completar: `metricas_posicion` por cada posición, error de peso y de COP contra `Umbrales` actuales; `resultado = "pasa"` si todas cumplen `peso_pct` y `cop_mm`, si no `"falla"`; `valida_hasta = terminada_en + 12 h` solo si pasa; `repo.guardar_validacion` que además fija `en_duda` de la calibración; mismo manejo de PostgreSQL caído que en T25),
  `abandonar`/`interrumpir` también para validaciones, `retirar(calibracion_id, motivo)` (motivo vacío → 422 `motivo_requerido`; no existe → 404 `calibracion_no_encontrada`; no vigente → 409 `calibracion_no_vigente`; `repo.retirar_calibracion`), `listar`, `detalle` (con `incluir_crudos`; `None` → 404), `listar_validaciones`, `detalle_validacion` (404 `validacion_no_encontrada`),
  y `estado()` con la forma de plan §3.2: `calibracion.vigente` por origen con su última validación (`vigente` = `pasa` y `terminada_en ≥ ahora − 12 h`; `valida_hasta`), `en_curso` (`{tipo, id, siguiente_paso}` o `None`), `pendientes_de_guardar` (lista de ids) y `cero` por origen con `antiguedad_s`. La consulta usa `asyncio.wait_for(asyncio.to_thread(repo.contexto…), 1.0)` por origen; cualquier excepción o *timeout* → `{"calibracion": {"disponible": False}, "cero": None}`. Añadir a `RepoCalibraciones.contexto` lo necesario para listar ambos orígenes en una llamada (parámetro `origen: str | None`).
- **Hecho cuando:** `pytest tests/test_servicio_validacion_rapida.py tests/test_servicio_calibracion.py -q` pasa, `pytest -q` completo pasa y `ruff check app tests` sin errores.

## T27 — Repositorio PostgreSQL de calibraciones  `[ ]` `[P]`
- **Cubre:** RF-02, RF-15, RF-22, RF-23, RF-24, RF-25, RF-30
- **Depende de:** T03, T04, T25
- **Archivos:** `backend/app/infra/calibraciones_repo.py` (nuevo)
- **Qué hacer:** `class RepoCalibracionesPostgres` con `__init__(self, s: Settings)` y la misma conexión que `RepoPostgres` (`psycopg.connect(... connect_timeout=2)`, una conexión por operación; copiar `_conectar`), que implementa todos los métodos del Protocol `RepoCalibraciones` (plan §3.4) y además `crear_cero` (el servicio de pruebas lo usa como `ContextoCalibracion`). Todo SQL con parámetros `%s`; `jsonb` con `psycopg.types.json.Jsonb(...)`; UUID devueltos como `str`; fechas `datetime`. No capturar excepciones.
  Detalles: `contexto(origen)`: consulta de la vigente (`WHERE origen=%s AND vigente`), su última validación terminada (`ORDER BY terminada_en DESC LIMIT 1`, solo `estado='terminada'`) y el último cero `fuente='tara'` del origen; con `origen=None` devuelve ambos orígenes (`{"real": {...}, "simulado": {...}}`).
  `crear_calibracion` inserta (`ficha`, estado `en_curso`) y devuelve `(id, version, creada_en)`. `guardar_calibracion(id, estado, motivo, ficha, capturas)`: **una transacción**: `UPDATE ... WHERE id=%s AND estado='en_curso'` (si no afecta fila → `RuntimeError("calibracion_no_en_curso")`); si `estado == 'aceptada'`: primero `UPDATE calibraciones SET vigente=false, reemplazada_en=now() WHERE origen=%s AND vigente`, luego marcar la nueva `vigente=true`; devuelve la fila (dict). `guardar_validacion`: actualiza la validación y, si `resultado` no es `None`, `UPDATE calibraciones SET en_duda = (resultado = 'falla') WHERE id = calibracion_id`; `terminada_en = now()`.
  `retirar_calibracion`: `UPDATE ... SET vigente=false, retirada_en=now(), motivo_retirada=%s WHERE id=%s AND vigente RETURNING ...` (`None` si no hay fila). `obtener_calibracion(id, incluir_crudos)`: arma el dict plano de la ficha (campos de columnas + `ficha` fusionada); si no `incluir_crudos` elimina `muestras` de cada captura. `cerrar_huerfanas` → `(n_calibraciones, n_validaciones)`. Sin tests unitarios propios (como `pruebas_repo`); lo cubre el E2E (T32).
- **Hecho cuando:** `python -m py_compile backend/app/infra/calibraciones_repo.py` y `ruff check app tests` sin errores; `grep -c "%s" backend/app/infra/calibraciones_repo.py` ≥ 15 y ninguna cadena SQL con f-string o concatenación (`grep -n 'execute(f"' backend/app/infra/calibraciones_repo.py` sin resultados).

## T28 — Tests de la API REST v1.2  `[ ]` `[P]`
- **Cubre:** RF-03, RF-04, RF-09, RF-24, RF-25, RF-26, RF-29, RF-30
- **Depende de:** T22, T26
- **Archivos:** `backend/tests/test_api_calibraciones.py` (nuevo), `backend/tests/test_api_pruebas.py` (modificar)
- **Qué hacer:** `with TestClient(app) as cliente:` con la fixture autouse (servicios en memoria). Para el WebSocket del dispositivo usar el helper de `test_ws_dispositivo.py`/`ConexionFalsa` conectada al servicio de `app.state` (con `generador`, `CAPTURA_S` reducido a 0.2 con `monkeypatch`).
  `test_api_pruebas.py`: la prueba de las claves de `GET /estado` (línea ≈ 38) pasa a `{"dispositivo","prueba_activa","descartadas_sin_prueba","calibracion","cero"}`; `POST /dispositivo/tarar` incluye `cero_id` (sin `contexto` en esa fixture: `cero_id` es `None`; con la fixture de calibración, UUID). Nuevos casos en `test_api_calibraciones.py`: `GET /calibraciones/procedimiento` (9 + 5 posiciones, `captura_s 4.0`, coordenadas, umbrales, `modelo`);
  `POST /calibraciones` válido → 201 con `procedimiento.siguiente_paso.id == "A1:vacio_ant"`; cuerpo inválido (sensibilidad 0, falta `pesas`, tipo erróneo) → 422; sin dispositivo → 409 `dispositivo_no_conectado`; `POST /calibraciones/{id}/capturas` con `{"paso": "A2:carga"}` → 409 `paso_inesperado`; id desconocido → 404; `P:carga` sin peso → 422 `peso_referencia_requerido`;
  `POST /calibraciones/{id}/abandonar` → 200 `incompleta` y capturas posteriores → 409 `procedimiento_no_activo`; `GET /calibraciones` y `GET /calibraciones/{id}` (404 con id no UUID → 422 de FastAPI); `POST /calibraciones/{id}/retirar` (motivo vacío → 422, no vigente → 409); `POST /validaciones-rapidas` sin vigente → 409; `GET /validaciones-rapidas`; `POST /pruebas/{id}/vacio` → 404 con id desconocido; formas de plan §3.2 (claves exactas de procedimiento y captura).
- **Hecho cuando:** `pytest tests/test_api_calibraciones.py tests/test_api_pruebas.py --collect-only -q` colecta ≥ 14 tests (fallan hasta T29).

## T29 — API REST, `GET /estado` ampliado y cableado  `[ ]`
- **Cubre:** RF-03, RF-04, RF-09, RF-22, RF-24, RF-25, RF-26, RF-29, RF-30, RF-31
- **Depende de:** T27, T28
- **Archivos:** `backend/app/api/calibraciones.py` (nuevo), `backend/app/api/pruebas.py`, `backend/app/main.py`, `backend/tests/conftest.py` (modificar)
- **Qué hacer:** `calibraciones.py`: `APIRouter` con los recursos de plan §3.2, cada uno delega en `request.app.state.calibraciones` (dependencia `get_calibraciones` igual que `get_servicio`). Modelos pydantic con tipos estrictos: `IniciarCalibracion {sensibilidad_aprox: dict[str, float], pesas: dict[str, float]}` (claves exactas `C1..C4` y `20lb`,`10lb`, validar en el servicio), `Captura {paso: str, peso_referencia_kg: float | None, incertidumbre_kg: float = 0.1}`,
  `Abandono {motivo: str | None}`, `Retiro {motivo: str}`; ids de ruta `UUID` (se convierten a `str`). Códigos de éxito: `201` para los `POST` de creación, `200` en el resto. `pruebas.py`: `POST /pruebas/{prueba_id}/vacio` → `servicio.vacio_posterior(str(prueba_id))`; `GET /estado` pasa a `async` y devuelve `{**servicio.estado(), **await calibraciones.estado()}`.
  `main.py`: en `lifespan`, si no existe `app.state.servicio`, crear `repo_cal = RepoCalibracionesPostgres(settings)`, `ServicioPruebas(RepoPostgres(settings), contexto=repo_cal)` y `app.state.calibraciones = ServicioCalibracion(servicio, repo_cal)`; añadir a las tareas de fondo `calibraciones.arrancar()` y un bucle `_reintentar_pendientes` cada `INTERVALO_REINTENTO_S = 10.0`; incluir el router. `conftest.py`: quitar el `try/except ImportError` de T17.
  Si `ServicioPruebas.estado()` debía seguir sin cambios, no tocarlo.
- **Hecho cuando:** `pytest -q` completo pasa (todos los tests, nuevos y anteriores) y `ruff check app tests` sin errores; `python -c "from app.main import app"` (desde `backend/` con el venv y `POSTGRES_*`/`MONGO_*` de prueba exportados con valores ficticios) importa sin error.

## T30 — Simulador: mecánica SIMULADA y pesa virtual  `[ ]` `[P]`
- **Cubre:** RF-32, RF-33, RF-18 (insumo), RF-20 (insumo)
- **Depende de:** T11
- **Archivos:** `scripts/simulador_esp32.py` (modificar), `backend/tests/test_mecanica_simulada.py` (nuevo)
- **Qué hacer:** añadir `Mecanica` y los métodos de `Simulador` de plan §3.5 (`quitar_pesa`, `colocar_pesa`, `colocar_persona`, `cambiar_mecanica`, `configurar`) y el atributo `senal` (por defecto `"senoidal"`: **`_celdas_crudo` actual intacto**). Con `senal == "mecanica"`: `_muestra` usa `Mecanica.crudo(t_s, carga)` con `t_s` = segundos desde el inicio del simulador (`time.monotonic()` menos el instante de arranque), `random.Random(12345)` con la `ruido_cuentas` gaussiana, recorte a [−8388608, 8388607]; `tarar` devuelve `{Ci: round(cero_i + deriva_i·t, 1)}` y `lecturas`; con `senal == "senoidal"` sigue devolviendo `VACIO_SIM`.
  `colocar_persona(masa)`: `(masa, 10 + 15·sin(2π·0.3·t), −5 + 15·cos(2π·0.3·t))` evaluada en cada muestra. Documentar en el docstring del módulo, con letras visibles, que la mecánica es **SIMULADA** (valores inventados, no de la plataforma) y los escenarios de deriva, ruido y cambio de mecánica de plan §3.5. φ y g implementadas en el propio simulador (sin importar `app`).
  `test_mecanica_simulada.py`: cargar el simulador con `importlib.util.spec_from_file_location` (ruta `scripts/simulador_esp32.py` desde la raíz del repo) y comprobar que `Mecanica().crudo(0, (9.072, x, y))` con ruido 0 coincide **exacto** con `tests/mecanica_simulada.crudo(9.072, x, y)` en los 9 + 5 puntos; sin carga con ruido 0 → igual al cero; el modo por defecto sigue emitiendo la señal senoidal (la primera muestra tiene `C1 == 330000`, como el ejemplo de plan 002 §7.1); `cambiar_mecanica(factor_celda={"C1": 1.25})` cambia solo C1.
- **Hecho cuando:** `pytest tests/test_mecanica_simulada.py -q` pasa; `python -m py_compile scripts/simulador_esp32.py` y `ruff check --config backend/pyproject.toml scripts` sin errores; `grep -c "SIMULAD" scripts/simulador_esp32.py` ≥ 8.

## T31 — Script de laboratorio `calibrar_plataforma.py`  `[ ]`
- **Cubre:** RF-09, RF-10, RF-13, RF-14, RF-29, RF-33
- **Depende de:** T29, T30
- **Archivos:** `scripts/calibrar_plataforma.py` (nuevo)
- **Qué hacer:** CLI con subcomandos de plan §3.6 (`calibrar`, `validar-rapida`, `estado`, `listar`, `retirar`), solo `argparse`, `json`, `urllib.request` y `asyncio`. Clase `Cliente(base_url)` con `peticion(metodo, ruta, cuerpo=None, timeout=15) -> (codigo, cuerpo)` (JSON; errores HTTP devuelven el cuerpo JSON, error de red → `SystemExit(2)` con mensaje en español; nunca imprimir cabeceras ni variables de entorno).
  `ejecutar_procedimiento(cliente, tipo, preparar, confirmar, **cuerpo) -> dict`: `POST /calibraciones` o `/validaciones-rapidas`; mientras haya `siguiente_paso`: `preparar(paso)`, `confirmar(paso)`, `POST …/capturas` (con `peso_referencia_kg`/`incertidumbre_kg` en `P:carga`); si `captura.valida` es falso imprime los `motivos` en español y repite el paso; devuelve el `resultado` final. `calibrar` lee `--sensibilidades` (JSON `{"C1":…}`; error de uso si falta, salvo `--simulado`), `--pesas 20lb=<kg> 10lb=<kg>` (obligatorio salvo `--simulado`, donde por defecto 9.072 y 4.536 SIMULADOS) y `--peso-persona` (se pide por teclado en real, 70.0 en `--simulado`; incertidumbre 0.1).
  `--simulado`: arranca `Simulador` (importando `scripts/simulador_esp32.py` con `sys.path`) en la misma corrutina contra `ws://<host>:<puerto>/ws/dispositivo` (derivado de `--url`), espera su presentación, hace `quitar_pesa()` y define `preparar(paso)` que coloca la pesa virtual en la posición del paso (`colocar_pesa(masa, x, y)`, `colocar_persona(70.0)` o `quitar_pesa()`) y `confirmar` sin pedir Enter; con `sens` = `SENS_SIM` del simulador. En modo real `confirmar` imprime la indicación del paso y espera Enter. Al final imprime estado, criterios fallidos (`valor`, `umbral`, `exceso`), error máximo de peso y COP y el id de la calibración. Códigos de salida de plan §3.6. Prefijo en la salida "SIMULADO:" cuando `--simulado`.
  La función `ejecutar_procedimiento` y `Cliente` deben poder importarse sin ejecutar nada (`if __name__ == "__main__"`).
- **Hecho cuando:** `python -m py_compile scripts/calibrar_plataforma.py` y `ruff check --config backend/pyproject.toml scripts` sin errores; `python scripts/calibrar_plataforma.py --help` y `python scripts/calibrar_plataforma.py calibrar --help` muestran las opciones sin conectarse.

## T32 — Verificación: grupo `calibracion` (C01..C15)  `[ ]`
- **Cubre:** RF-01..RF-34 (E2E), RNF-02, RNF-05, RNF-07
- **Depende de:** T31
- **Archivos:** `scripts/verificacion/grupo_calibracion.py` (nuevo)
- **Qué hacer:** mismo estilo que `grupo_flujo_b.py` (importar de `.nucleo`: `Tabla`, `comprobar`, `con_simulador`, `http_a`, `estado_a`, `psql_a`, `es_uuid`, `esperar_a`, `num_registros`, `contiene_secreto`, `ErrorVerificacion`; `asyncio.run` por fila; todo SIMULADO). Función `ejecutar(tabla)` que registra las filas C01..C14 de plan §4.1 (C15 la pone T33) con `comprobar(tabla, "C01", descripcion, "RF-..", lambda: asyncio.run(_c01()))`.
  Guardar antes de empezar en un contexto de módulo (`_previo`) el id de la calibración simulada vigente (si la hay) y los conteos de `calibraciones`, `validaciones_rapidas` y `ceros` (por `psql`: `SELECT count(*) FROM …`), y retirar esa vigente por REST con motivo "verificacion" (C03 lo necesita) — la limpieza de T33 la restaura. Reutilizar `calibrar_plataforma.ejecutar_procedimiento` y `Cliente` (importar con `sys.path` a `scripts/`) con un `Simulador` dentro de `con_simulador`; el `Cliente` apunta a `base_url()`. Escenarios: C03 `POST /pruebas` (duración 3 s, detener) sin vigente; C04 calibración limpia (mide el tiempo del último `POST …/capturas` menos 4 s → `duracion_ajuste_s` del detalle < 10);
  C05 detalle con `?incluir_crudos=true` (≈ 40 lecturas por celda por captura: aceptar 30–50), masa verificada = la enviada, sin claves de identidad en `persona`; C06 detalle antes/después igual; C07 `tarar` → `POST /pruebas` (3 s) → leer el registro con `psql` (`calibracion_id`, `cero_id`, `cero_usado`) → `POST /pruebas/{id}/vacio` → `cero_usado='promedio'`, `vacio_posterior_id` no nulo; C08 con una calibración iniciada: `configurar(deriva_cuentas_por_s={"C1":400,…})`, recorrer `A1:vacio_ant`, `A1:carga` y `A1:vacio_post` (esperar `valida False`, `deriva_excesiva`), restaurar deriva 0, repetir, luego `configurar(ruido_cuentas=2000)` y comprobar `dispersion_excesiva` en una captura, y por último abandonar (C09: el simulador se cierra a mitad → `incompleta`, vigente igual, capturas → 409 `procedimiento_no_activo`);
  C10 calibración con `cambiar_mecanica(factor_celda={"C1":1.25})` tras el paso `A9:vacio_post`: `rechazada`, `criterios_fallidos` no vacío, la vigente de C04 sigue vigente; C11 `validar-rapida` con mecánica correcta (restaurar con `cambiar_mecanica(factor_celda={"C1":1.0})`): `pasa`, duración < 300 s, `/estado` la muestra `vigente`; C12 con `factor 1.25`: `falla` y `en_duda true`, restaurar y repetir → `en_duda false`; C13 `retirar` con motivo → `/estado.calibracion.vigente.simulado is None`, motivo en el detalle; C14 con una calibración en curso (sin capturar): `POST /pruebas`, `POST /dispositivo/tarar` y `POST /validaciones-rapidas` → 409 `procedimiento_en_curso`, luego abandonarla; C15 **no** la registra este grupo: la registra el orquestador tras la limpieza (T33); este grupo solo acumula el texto serializado de sus respuestas en una lista de módulo `RESPUESTAS` para que C15 compruebe con `contiene_secreto` que no hay secretos.
  Cada fila usa `try/finally` para dejar el simulador sin carga y sin procedimiento en curso (abandonar si `estado_a()["calibracion"]["en_curso"]`). Detalle de cada fila con valores obtenidos vs esperados (sin secretos). Docstring del módulo: "Grupo calibración de la verificación (spec 003; C01..C15). Todos los datos son SIMULADOS".
- **Hecho cuando:** `python -m py_compile scripts/verificacion/grupo_calibracion.py` y `ruff check --config backend/pyproject.toml scripts` sin errores; `grep -c "comprobar(" scripts/verificacion/grupo_calibracion.py` ≥ 14.

## T33 — Orquestador: grupo, limpieza, duración y F09  `[ ]`
- **Cubre:** RF-34, RNF-09 (002, ampliado), RF-23
- **Depende de:** T32
- **Archivos:** `scripts/verificar_entorno.py`, `scripts/verificacion/grupo_flujo_a.py` (modificar)
- **Qué hacer:** (1) `verificar_entorno.py`: importar `grupo_calibracion`; `--solo` admite `calibracion`; `_ejecutar_grupos`: `if solo in (None, "calibracion"): grupo_calibracion.ejecutar(tabla)` **después** de los grupos de flujo. (2) `_preparar`: además de lo actual, guardar en `ctx` los conteos y ids previos de `calibraciones`, `validaciones_rapidas` y `ceros` (`SELECT id FROM …`) y el id de la calibración simulada vigente (`SELECT id FROM calibraciones WHERE origen='simulado' AND vigente`).
  (3) `_limpiar` (después de `_borrar_simulados_nuevos`, que ya borra las pruebas): borrar por SQL, en este orden y solo `origen='simulado'` y ids que no estaban en `ctx`: `validaciones_rapidas`, `calibraciones`, `ceros`; luego restaurar la vigente previa (`UPDATE calibraciones SET vigente=true, reemplazada_en=NULL, en_duda=false WHERE id='<id previo>'` — **después** de borrar las nuevas, por el índice único); si no había lista inicial no borrar nada. Validar cada id con `es_uuid` antes de interpolarlo en el SQL.
  (4) `_comprobaciones_finales`: añadir la fila `C15` (solo aquí): conteos de `calibraciones`, `validaciones_rapidas` y `ceros` iguales a los iniciales, vigente simulada previa restaurada y ningún texto de `grupo_calibracion.RESPUESTAS` con secretos (`contiene_secreto`); F37 sigue igual. (5) Duración: constante `DURACION_MAXIMA_S` actual (600) se mantiene para `infra`/`flujo`; con el grupo calibración (ejecución completa o `--solo calibracion`) el límite es 1200 s; la fila `T` indica cuál aplicó.
  (6) `grupo_flujo_a.py`, `_f09`: aceptar `fila[3] == "SIMULADO"` **o** que coincida con `^cal-\d+$`. Nada más en F01..F39. Actualizar los docstrings y la ayuda de `--solo`.
- **Hecho cuando:** `python -m py_compile scripts/verificar_entorno.py scripts/verificacion/*.py` y `ruff check --config backend/pyproject.toml scripts` sin errores; `python scripts/verificar_entorno.py --help` lista `calibracion`; `git diff scripts/verificacion/grupo_flujo_a.py` solo toca `_f09` y docstring.

## T34 — README: calibración, script y filas nuevas  `[ ]`
- **Cubre:** RF-32, RF-33, RF-34
- **Depende de:** T30, T31, T33
- **Archivos:** `README.md` (modificar solo las secciones indicadas)
- **Qué hacer:** añadir la sección "Calibración por software (spec 003)": qué hace (cero, conversión, malla de 9 posiciones, validación con persona, criterios 2 % / 8 mm, validación rápida y su validez de 12 h), cómo marcar las 14 posiciones sobre la placa (tabla de plan §3.1 con coordenadas en mm y el sistema de coordenadas), qué se necesita (pesas de 20 lb y 10 lb con masa verificada, báscula de 0.1 kg, `sens.json` con la sensibilidad aproximada por celda), ejemplos de `calibrar_plataforma.py` (real y `--simulado`) y del flujo de `estado`/`retirar`; advertencia de que los resultados con el simulador son **SIMULADOS** y que la herramienta es de investigación.
  Ampliar "Simulador del ESP32" (pesa virtual y mecánica SIMULADA, sin cambiar el modo por defecto) y "Verificación automática" (filas C01..C15, `--solo calibracion`, duración ≈ 10 min extra y límite de 20 min). No tocar el resto.
- **Hecho cuando:** `grep -c "calibrar_plataforma\|C15\|SIMULADO" README.md` ≥ 4 y contiene `--solo calibracion`.

## T35 — Verificación E2E de la spec 003 (agente principal + persona)  `[ ]`
- **Cubre:** RF-01..RF-35, RNF-01..RNF-08 (ver matriz)
- **Depende de:** T01–T34
- **Archivos:** ninguno (el resultado se anota en `docs/contexto/estado.md`)
- **Qué hacer / criterios** (la ejecuta el agente principal con el comando ya autorizado en la 002; la persona hace los puntos 6 y 7):
  1. `cd backend && .venv/Scripts/python.exe -m pytest -q` y `ruff check app tests`; `ruff check --config backend/pyproject.toml scripts`; `python -m py_compile` de `scripts/*.py` y `scripts/verificacion/*.py`.
  2. `git status`/`git diff --stat`: sin cambios en `firmware/`, `frontend/`, `.env*`, `backend/migrations/0001_pruebas.sql` ni `backend/requirements.txt` (RNF-08: sin dependencias nuevas; `numpy` ya estaba, licencia BSD-3).
  3. `docker compose up -d --build` y `docker compose ps`: `migraciones` terminada (exit 0, aplica 0002 y 0003) y `backend` arriba. Vigilar el disco C.
  4. `python scripts/verificar_entorno.py`: PASA si el código de salida es 0 y **todas** las filas son PASA: las 51 anteriores (I01..I12, F01..F39, F36, F37, P, L, T) más C01..C15. Si falla una fila, corregir en la tarea correspondiente y repetir. Si `T` supera el límite, anotar la duración y decidir con la persona.
  5. `python scripts/verificar_entorno.py --solo calibracion` pasa por separado.
  6. **Persona (hardware real, no lo hace Claude):** marcar las 14 posiciones (±5 mm); preparar `sens.json`; ejecutar `python scripts/calibrar_plataforma.py calibrar ...` con las pesas de masa verificada y una persona de peso conocido (≤ 30 min, RNF-05); anotar si la calibración real queda `aceptada` o `rechazada` y qué criterios fallan (riesgos R1 y R2); ejecutar `validar-rapida` (≤ 5 min) y confirmar que antes de aceptar la calibración real una prueba `real` se rechaza con 409.
  7. **Persona:** D-010 aprobada (2026-12-13) con umbral de COP de 8 mm (riesgo R2 mitigado).
  8. Anotar en `docs/contexto/estado.md` el resultado (n.º de filas PASA, fecha) y proponer la línea para la bitácora de `GOBERNANZA_IA.md`.
- **Hecho cuando:** `verificar_entorno.py` devuelve 0 con todas las filas en PASA, `pytest` completo pasa y la persona confirma los puntos 6 y 7 (el 6 puede quedar pendiente por hardware, anotándolo).

---

## Matriz de requisitos → tareas
| Requisito | Tareas |
|---|---|
| RF-01 Crudos intactos | T07, T08, T23, T25, T32 (C06) |
| RF-02 Cero en el backend | T03, T20, T21, T22, T27, T32 (C02) |
| RF-03 Cero y calibración de la prueba / 409 | T01, T04, T20, T21, T22, T28, T29, T32 (C03, C07) |
| RF-04 Vacío tras la prueba | T04, T20, T21, T22, T28, T29, T32 (C07) |
| RF-05 Conversión única | T07, T08, T14, T25, T32 (C04) |
| RF-06 Coordenadas | T02, T05, T06, T07, T08 |
| RF-07 Carga insuficiente | T07, T08 |
| RF-08 Saturación | T07, T08, T09, T10, T23 |
| RF-09 Posiciones | T02, T05, T06, T15, T16, T25, T29, T31 |
| RF-10 Secuencia guiada | T15, T16, T18, T19, T23, T25, T31 |
| RF-11 Captura | T09, T10, T18, T19, T32 (C05) |
| RF-12 Captura válida | T09, T10, T23, T25, T30, T32 (C08) |
| RF-13 Validación con persona | T13, T14, T23, T25, T31, T32 (C05) |
| RF-14 Peso patrón | T05, T06, T23, T25, T31, T32 (C05) |
| RF-15 Procedimiento incompleto | T15, T16, T19, T23, T25, T32 (C09) |
| RF-16 Origen | T23, T25, T30, T32 (C05) |
| RF-17 Datos del ajuste | T11, T12, T23 |
| RF-18 Corrección por posición | T11, T12, T30 |
| RF-19 Métricas | T13, T14, T25, T32 (C04) |
| RF-20 Criterios | T13, T14, T23, T25, T32 (C04, C10) |
| RF-21 Umbrales registrados | T05, T06, T13, T14, T23, T32 (C05) |
| RF-22 Rechazada no se usa | T03, T23, T24, T25, T26, T32 (C09, C10) |
| RF-23 Registro inmutable | T03, T04, T23, T25, T27, T32 (C01, C05, C06) |
| RF-24 Una sola vigente | T03, T23, T24, T26, T27, T32 (C04) |
| RF-25 Invalidación manual | T24, T26, T27, T28, T29, T32 (C13) |
| RF-26 Consulta y estado | T24, T26, T28, T29, T32 (C11, C13) |
| RF-27 Recalcular | T11, T12 |
| RF-28 Origen coherente | T20, T22, T24, T32 (C07) |
| RF-29 Validación rápida | T15, T16, T24, T26, T31, T32 (C11) |
| RF-30 Resultado registrado | T03, T24, T26, T27, T32 (C11, C12) |
| RF-31 Validez y fallo | T20, T22, T24, T26, T32 (C11, C12) |
| RF-32 Mecánica SIMULADA | T30, T34 |
| RF-33 Pesa virtual | T30, T31, T34 |
| RF-34 Verificación ampliada | T32, T33, T34, T35 |
| RF-35 Pruebas de dominio | T05, T07, T09, T11, T13, T15 (centro, esquinas y puntos medios en T07) |
| RNF-01 Conversión sin frenar | T07 (1000 conversiones < 1 s, máx. < 10 ms; 600 muestras a 10 Hz), T19 (muestras sin `await`) |
| RNF-02 Ajuste < 10 s | T11, T12, T32 (C04) |
| RNF-03 Precisión 3 decimales / 0.1 mm | T07, T08 |
| RNF-04 Determinismo | T07, T08, T11, T12 |
| RNF-05 Duración (≤ 30 min / ≤ 5 min) | T32 (C04, C09, C11), T35 (punto 6) |
| RNF-06 Coherencia con repetibilidad | T02 (campo `repetibilidad_referencia_pct`), T05, T06, T14; riesgo R2 en T35 |
| RNF-07 Privacidad | T23, T25, T32 (C05) |
| RNF-08 Secretos y software libre | T35 (puntos 2 y 4: sin dependencias nuevas, F36 y C15 sin secretos), T32 (C15) |
