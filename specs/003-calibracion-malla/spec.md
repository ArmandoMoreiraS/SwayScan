# Spec 003 — Calibración por software con malla de 9 posiciones

- **Estado:** Implementada (2026-12-13; E2E 67/68 + flujo 42/42 al repetir; falta la calibración con la plataforma real)
- **Fecha:** 2026-12-12
- **Solicitud original:** [solicitud.md](solicitud.md)
- **Depende de:** enmienda de la spec 002 ([enmienda-002.md](enmienda-002.md), D-009), **ya implementada**: el dispositivo
  envía lecturas **crudas** (`celdas_crudo`, enteros con signo de 24 bits; contrato ESP32↔backend 1.0), `tarar` devuelve
  `vacio_crudo` y `lecturas` (`LECTURAS_TARA = 30`), `GET /estado` muestra `dispositivo.ultimo_vacio` (en memoria) y el registro
  de prueba lleva `calibracion` = `SIMULADO` / `sin_calibracion` hasta esta spec.
- **Aclaraciones:** resueltas con la persona el 2026-12-12 (ver §9).

## 1. Objetivo
Convertir en el backend las 4 lecturas crudas del HX711 en **peso total (kg), kg por celda y COP (x, y en mm)** con una
calibración que corrija la **dependencia de la posición** que la mecánica de la plataforma no deja perfecta, obtenida con un
**procedimiento guiado** (malla 3×3 + posiciones de validación independientes) y aceptada solo si cumple **criterios
cuantitativos fijados de antemano**. Las calibraciones se guardan versionadas, cada prueba registra cuál usó, y una
**validación rápida** antes de medir detecta que la mecánica cambió. Va dirigida a la persona que desarrolla la tesis: sin una
calibración aceptada, el COP de las specs siguientes no es interpretable.

**Por qué (evidencia del 2026-12-11/12, datos reales en `firmware/calibracion/resultados/`):**
- Un factor por celda cuadra las 4 esquinas por construcción, pero con la pesa en el centro el total sale entre +12 % y +21 %:
  la pérdida de carga depende de la posición.
- Un modelo lineal general ajustado con solo 5 puntos tampoco reproduce centro y esquinas a la vez, y su validación dejando
  uno fuera se dispara: hacen falta **más puntos de ajuste** y **puntos de validación independientes**.
- La respuesta cambia al mover o renivelar la estructura (una esquina pasó de ~32 mil a ~88 mil cuentas): la calibración
  caduca con la mecánica y hay que detectarlo.
- Con la estructura quieta y el cero tomado como promedio del vacío antes y después de cada carga, la repetibilidad en un mismo
  punto fue 0.5 %. El cero de cada celda deriva ~0.2–0.4 kg en 10 min (la suma ~0.15 kg) y tras 86 kg quedó ~1 kg desplazado.
- Se calibró con una pesa de 20 lb (9.072 kg) y se midió una persona de 86 kg: la calibración debe validarse también con
  carga grande (≈ 10 veces la de ajuste). Ninguna celda se saturó con 86 kg.

## 2. Alcance
- **Incluye:**
  - **Cero (tara) calculado en el backend** a partir de lecturas crudas del vacío; registro del cero usado por cada prueba.
  - **Conversión** crudo → (kg total, kg por celda, COP x/y) como función pura, determinista y probada (principio V), con un
    sistema de coordenadas documentado.
  - **Procedimiento de calibración guiado**: malla de 9 posiciones, posiciones de validación que no entran en el ajuste,
    vacío antes y después de cada carga, validación con una persona de peso conocido.
  - **Ajuste** del modelo de calibración con las 9 posiciones y **métricas** sobre los puntos de validación y la persona.
  - **Criterios de aceptación** cuantitativos; calibración `aceptada` o `rechazada`.
  - **Gestión de calibraciones** en PostgreSQL: versionadas, inmutables, con sus datos crudos, métricas, umbrales y estado;
    una sola vigente; invalidación manual cuando se mueve la estructura.
  - **Validación rápida** antes de medir, con pocas posiciones, y su efecto si falla.
  - **Simulador**: crudos coherentes con una mecánica SIMULADA (incluida pérdida dependiente de la posición) y pesa virtual,
    para ejecutar todo el procedimiento sin hardware; ampliación de la verificación automática.
  - Ampliación **aditiva** del contrato REST (v1.1 → v1.2) para cero, calibración y validación rápida.
- **No incluye:**
  - La enmienda de la 002 en sí (cambio del contrato ESP32↔backend a crudos): descrita en [enmienda-002.md](enmienda-002.md)
    y ya implementada en la 002 (D-009).
  - Procesamiento de la serie de una prueba: filtrado, ROI, características, gráfica en tiempo real (specs siguientes).
  - Guardado de las series de las pruebas en MongoDB (spec de persistencia de series); esta spec solo exige que la conversión
    sea reproducible desde los crudos.
  - Firmware real (006): el firmware no aplica factores ni tara; esta spec no lo modifica.
  - Interfaz web del procedimiento: en esta versión el procedimiento se ejecuta con un **script de laboratorio que usa el
    backend por REST**; la interfaz guiada en el frontend queda para una spec posterior. El frontend no cambia en esta spec.
  - Compensación de temperatura, modelos no lineales de fluencia (creep) o corrección de la deriva dentro de una prueba más allá
    de lo indicado en RF-04.
  - Login y roles (D-006 sigue vigente).

## 3. Escenarios de uso
1. Como investigadora, tras montar o renivelar la plataforma, quiero seguir un procedimiento guiado que me diga dónde poner la
   pesa y cuándo dejar la plataforma vacía, para obtener una calibración sin cálculos manuales.
2. Como investigadora, quiero que el sistema me diga si la calibración cumple los criterios en puntos que no se usaron para
   ajustarla y con una persona de peso conocido, y que la rechace si no, para no medir con una calibración mala.
3. Como investigadora, antes de una sesión, quiero una validación rápida con la pesa en pocas posiciones, para saber si la
   mecánica cambió desde la última calibración.
4. Como investigadora, quiero saber qué calibración y qué cero usó cada prueba y poder recalcular sus resultados con otra
   calibración, para que los datos crudos sigan siendo útiles si la calibración se mejora.
5. Como desarrolladora, quiero ejecutar el procedimiento completo contra el simulador con datos SIMULADOS, para probarlo sin
   la plataforma.
6. Como tribunal/revisor, quiero ver para cada calibración sus datos crudos, sus métricas de validación y los umbrales con
   los que se aceptó, para auditar la calidad de las mediciones.

## 4. Requisitos funcionales

### 4.1 Lecturas crudas, cero y conversión
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-01 | **Crudos intactos:** el backend nunca modifica las lecturas crudas recibidas; todo valor derivado (kg, COP) se obtiene de (crudos, cero, calibración) y es reproducible a partir de ellos (principio IV). | Dado una muestra cruda, un cero y una calibración, cuando se convierte dos veces o en otro proceso, entonces el resultado es idéntico (RNF-04) y la muestra cruda conservada no cambia. |
| RF-02 | **Cero (tara) en el backend:** el cero de cada celda se obtiene de lecturas crudas con la plataforma vacía, como valor por celda en cuentas, con fecha, número de lecturas usadas y el origen (`real`/`simulado`), y se **registra en PostgreSQL** con un identificador (hoy `dispositivo.ultimo_vacio` solo vive en memoria). Fuera de la calibración, el cero se obtiene con el comando `tarar` del contrato ESP32↔backend 1.0, que devuelve la media (`vacio_crudo`) de `lecturas` = `LECTURAS_TARA` (30) lecturas; ese contrato no devuelve las lecturas individuales, por lo que la dispersión solo se registra cuando el vacío se obtiene como captura (RF-11). | Dado el simulador conectado sin adquisición activa, cuando se pide la tara, entonces queda registrado en PostgreSQL un cero con 4 valores en cuentas, fecha, número de lecturas y origen, y el estado muestra su identificador y su fecha. |
| RF-03 | **Cero y calibración de cada prueba:** al iniciar una prueba, el backend asocia a su registro el **cero vigente** y la **calibración vigente** del mismo origen (ambos por identificador), en lugar de los valores provisionales `SIMULADO` / `sin_calibracion` de la 002. Iniciar una prueba de origen `real` se **rechaza** con `409` y un código explícito por cada causa si: no hay calibración vigente; la vigente está "en duda" (RF-31); no hay una validación rápida que pase con menos de **12 h** de antigüedad para la vigente (RF-31); o el cero vigente tiene **más de 5 min** (la deriva observada es 0.2–0.4 kg por celda en 10 min). Los nombres de los códigos los fija el contrato REST v1.2. Para origen `simulado`, si existe calibración simulada vigente y cero, se asocian igual; si no, la prueba se inicia y registra `SIMULADO` como en la 002. | Dado una calibración vigente, una validación rápida que pasa de hace menos de 12 h y un cero de hace menos de 5 min, cuando se inicia una prueba, entonces su registro contiene los identificadores de calibración y cero; y dado un dispositivo de origen `real` sin calibración vigente (o con cero de más de 5 min, o sin validación rápida vigente, o con la calibración "en duda"), cuando se inicia una prueba, entonces se responde `409` con el código de esa causa y no se crea ninguna prueba activa. |
| RF-04 | **Vacío tras la prueba (opcional):** al terminar una prueba se puede registrar un vacío (la persona se baja) asociado a ella. Si existe, se guarda y la conversión puede usar como cero el promedio del vacío anterior y el posterior; el registro de la prueba indica **qué cero se usó** (anterior o promedio). Si no existe, se usa el cero anterior. | Dado una prueba con vacío posterior registrado, cuando se convierte, entonces el registro indica qué cero se usó; y dado una prueba sin vacío posterior, entonces se usa el cero anterior y así consta. |
| RF-05 | **Conversión:** existe una única función de conversión que, a partir de las 4 lecturas crudas de una muestra, un cero y una calibración, devuelve **peso total (kg)**, **kg por celda (C1..C4)** y **COP (x, y en mm)**. La usan la app, la validación y el entrenamiento (principio V). Los kg por celda suman el total (diferencia ≤ redondeo). "Kg por celda" es una **estimación de la carga en cada apoyo**, para depuración; el COP no se calcula a partir de ella. | Dado una calibración SIMULADA y crudos generados con el simulador para una pesa virtual de peso y posición conocidos, cuando se convierten, entonces total y COP coinciden con los simulados dentro de los umbrales de RF-20, y la suma de los kg por celda es igual al total. |
| RF-06 | **Sistema de coordenadas** documentado en el contrato REST y en la ficha de la calibración: los 4 apoyos forman un **cuadrado de 500 mm de lado** (separación C1–C2 y C1–C4 = 500 mm); **origen en el centro de los 4 apoyos**; montaje vista superior `C3 C2 / C4 C1`; **+x hacia C1/C2** (derecha) y **+y hacia C2/C3** (arriba), en mm. Apoyos: C1 (+250, −250), C2 (+250, +250), C3 (−250, +250), C4 (−250, −250). La persona mira hacia el lado C2–C3 (+y): **AP = eje y** (+ anterior) y **ML = eje x** (+ derecha de la persona). | Dado la documentación, cuando se coloca la pesa (real o virtual) junto a C1, entonces el COP calculado tiene x > 0 e y < 0; junto a C2, x > 0 e y > 0; junto a C3, x < 0 e y > 0; junto a C4, x < 0 e y < 0. |
| RF-07 | **Carga insuficiente:** si el peso total es menor que **2 kg**, el COP se informa como **no definido** (no un número), sin error. | Dado la plataforma vacía (o una carga total < 2 kg), cuando se convierte una muestra, entonces el COP es "no definido"; y dado una carga de 2 kg o más, entonces el COP es numérico. |
| RF-08 | **Saturación:** una lectura cruda en el límite del rango de 24 bits del HX711 se marca como **saturada**; la muestra se conserva, el resultado convertido lleva la marca, y las capturas de calibración con alguna lectura saturada se rechazan (RF-12). | Dado una muestra con una celda en el valor máximo o mínimo representable, cuando se convierte, entonces el resultado lleva la marca de saturación. |

### 4.2 Procedimiento de calibración guiado
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-09 | **Posiciones:** el procedimiento define una **malla de ajuste de 9 posiciones** (3×3), situadas 50 mm hacia dentro de cada apoyo: esquinas (±200, ±200), puntos medios de los lados (0, ±200) y (±200, 0), y centro (0, 0), en mm en el sistema de RF-06 (propuesta de la persona, pendiente de su confirmación al aprobar la spec). Define además **5 posiciones de validación**: los **centros de los 4 cuadrantes** (±100, ±100) con la pesa de 20 lb, y el **centro (0, 0) con la pesa de 10 lb** como comprobación de linealidad. Las posiciones se **marcan físicamente** sobre la placa; tolerancia de colocación de la pesa **±5 mm**. Las coordenadas, la pesa de cada posición y la tolerancia se guardan con cada calibración. | Dado el procedimiento, cuando se consulta, entonces lista las 9 posiciones de ajuste y las 5 de validación con coordenadas y pesa, y ningún par (posición, pesa) de validación coincide con uno de ajuste (la única posición compartida, el centro, se valida con otra pesa). |
| RF-10 | **Secuencia guiada por posición:** para cada posición el procedimiento indica, en orden, (1) plataforma vacía, (2) pesa en la posición indicada, (3) plataforma vacía otra vez, y espera la confirmación de la persona antes de cada captura. Al final indica la validación con persona (RF-13). En esta versión el procedimiento lo ejecuta un **script de laboratorio que usa el backend por REST**; la interfaz web queda para una spec posterior. | Dado una calibración en curso desde el script, cuando la persona confirma cada paso, entonces se registran 3 capturas por posición (vacío, carga, vacío) y el procedimiento indica la siguiente posición hasta completar todas. |
| RF-11 | **Captura:** cada captura dura **4 s** (≈ 40 lecturas a 10 Hz) y guarda todas sus lecturas crudas, su media y dispersión por celda. Se obtiene como una adquisición con `iniciar`/`detener` del contrato ESP32↔backend, igual que una prueba (§6). | Dado una captura terminada, cuando se consulta, entonces contiene las lecturas crudas individuales (≈ 40 por celda), la media y la dispersión de cada celda. |
| RF-12 | **Captura válida:** una captura se rechaza y se pide repetirla si: alguna lectura está saturada (RF-08); su dispersión supera **0.05 kg equivalentes** (en la captura de la persona, que se balancea, **0.5 % de su peso de referencia**, D-010); o, para una carga, la diferencia entre el vacío anterior y el posterior supera **0.3 kg equivalentes del total** (0.1 kg hasta la enmienda D-015). La forma de expresar las cuentas en kg equivalentes durante el procedimiento (antes de que exista el ajuste) la fija el plan y queda registrada en la calibración. El cero de cada carga es el **promedio del vacío anterior y el posterior**. | Dado el simulador con deriva excesiva o ruido excesivo configurados (SIMULADO), cuando se captura, entonces el procedimiento rechaza la captura indicando el motivo y pide repetirla; y dado una carga válida, entonces su cero registrado es el promedio de sus dos vacíos. |
| RF-13 | **Validación con persona de peso conocido:** tras las posiciones con pesa, la persona introduce el **peso de referencia** de quien se sube, medido con una báscula de resolución **0.1 kg** (la resolución se registra como incertidumbre del peso de referencia), y se captura vacío → persona de pie quieta → vacío. Solo se evalúa el **peso** (el COP de una persona no se conoce de antemano). Se guarda solo el peso de referencia, sin identidad (principio VI). | Dado el procedimiento al final de la malla y la validación, cuando se completa la captura de la persona, entonces la calibración guarda el peso de referencia, su incertidumbre (0.1 kg), las capturas y el error de peso, y no guarda nombre ni identificador de la persona. |
| RF-14 | **Peso patrón:** se usan dos pesas: **20 lb (9.072 kg nominal)** para toda la malla y los centros de cuadrante, y **10 lb (4.536 kg nominal)** para la comprobación de linealidad en el centro (RF-09). Ambas tienen **masa verificada**, y cada calibración registra, por captura de carga, el identificador de la pesa y su **masa verificada** en kg (no la nominal). | Dado una calibración, cuando se consulta, entonces cada captura de carga indica qué pesa se usó y su masa verificada. |
| RF-15 | **Procedimiento incompleto:** si se abandona o interrumpe (incluida la desconexión del dispositivo), no se produce calibración vigente; lo capturado se conserva con estado `incompleta` y no puede pasar a vigente. Una calibración incompleta **no se reanuda**: se empieza una nueva. | Dado una calibración a medio hacer, cuando el simulador se desconecta, entonces la calibración queda `incompleta` y la vigente no cambia; y cuando se intenta continuarla, entonces se rechaza la operación. |
| RF-16 | **Origen:** una calibración hecha con el dispositivo de origen `simulado` queda marcada **SIMULADA** de forma permanente. | Dado el procedimiento ejecutado contra el simulador, cuando se guarda, entonces su origen es `simulado` y así aparece en toda respuesta que la muestre. |

### 4.3 Ajuste, métricas y aceptación
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-17 | **Datos del ajuste:** el modelo se ajusta **solo** con las 9 posiciones de la malla (pesa de 20 lb); las posiciones de validación (incluida la de 10 lb en el centro) y la persona nunca entran en el ajuste. | Dado una calibración, cuando se altera a propósito una captura de validación y se reajusta, entonces los parámetros del modelo no cambian. |
| RF-18 | **Corrección dependiente de la posición:** el modelo convierte las 4 lecturas en total y COP corrigiendo la variación de la respuesta con la posición de la carga; un factor fijo por celda no basta. El tipo de modelo lo elige el plan y se registra como decisión; la ficha de la calibración guarda el tipo de modelo, sus parámetros y la versión del software de ajuste. | Dado crudos SIMULADOS generados con una pérdida de carga dependiente de la posición conocida (p. ej. centro +15 % respecto de las esquinas), cuando se calibra, entonces la calibración resultante cumple los umbrales de RF-20 en las posiciones de validación, mientras que un factor por celda ajustado con los mismos datos no los cumple (prueba `pytest`). |
| RF-19 | **Métricas:** cada calibración calcula y guarda: residuos en las 9 posiciones de ajuste (peso en kg y %, COP en mm); en cada posición de validación, error de peso (kg y %) y error de COP (mm, distancia euclídea); con la persona, error de peso (kg y %); máximos y medias de cada grupo; y el desplazamiento del cero tras la carga de la persona. | Dado una calibración completa, cuando se consulta, entonces aparecen todas esas métricas por posición y agregadas. |
| RF-20 | **Criterios de aceptación:** la calibración es `aceptada` solo si, **en todas** las posiciones de validación (los 4 centros de cuadrante con 20 lb y el centro con 10 lb), el error de peso ≤ **2 %** y el error de COP ≤ **8 mm** (subido de 5 mm al aprobar el plan, D-010: deja margen sobre la tolerancia de colocación ±5 mm), y con la persona el error de peso ≤ **2 %**. No hay criterios adicionales: los residuos de la malla y el desplazamiento del cero tras la persona se calculan y guardan (RF-19) pero no deciden la aceptación. En otro caso es `rechazada` y su registro indica qué criterios fallaron y por cuánto. | Dado el simulador sin perturbaciones, cuando se calibra, entonces la calibración es `aceptada`; y dado el simulador con un cambio de mecánica entre la malla y la validación (SIMULADO), cuando se calibra, entonces es `rechazada` con los criterios fallidos listados. |
| RF-21 | **Umbrales registrados:** cada calibración guarda los umbrales con los que se evaluó; cambiar los umbrales no cambia el estado de calibraciones ya evaluadas. | Dado una calibración aceptada, cuando se cambian los umbrales del sistema, entonces su estado y sus umbrales registrados no cambian. |
| RF-22 | **Rechazada no se usa:** una calibración `rechazada` o `incompleta` nunca es vigente ni se asocia a una prueba; se conserva para trazabilidad. | Dado una calibración rechazada, cuando se intenta hacerla vigente, entonces se rechaza la operación y la vigente no cambia. |

### 4.4 Gestión de calibraciones
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-23 | **Registro inmutable** en PostgreSQL (principio IV) con: identificador, número de versión correlativo, fecha, origen, versión de firmware del dispositivo, posiciones y peso patrón, capturas crudas (o su referencia), ceros usados, tipo y parámetros del modelo, métricas, umbrales, estado (`incompleta` / `aceptada` / `rechazada`) y, si aplica, motivo. Las lecturas crudas de las capturas se guardan **en PostgreSQL con la calibración** (no en MongoDB). Una vez terminada, ninguna operación modifica sus datos (salvo su condición de vigente y "en duda", RF-24/RF-25/RF-31). | Dado una calibración terminada, cuando se consulta dos veces con operaciones intermedias, entonces sus datos son idénticos. |
| RF-24 | **Una sola vigente por origen:** al quedar `aceptada`, una calibración pasa a ser la **vigente** de su origen y la anterior deja de serlo (queda como `reemplazada`). El paso a vigente es **automático** al aceptarse, sin confirmación adicional. | Dado una vigente, cuando se acepta otra del mismo origen, entonces la nueva es vigente, la anterior no, y en ningún momento hay dos vigentes del mismo origen. |
| RF-25 | **Invalidación manual:** la persona puede retirar la calibración vigente indicando un motivo (p. ej. "estructura movida", "renivelada"). Tras ello no hay vigente de ese origen hasta una nueva calibración aceptada. **Recalibración obligatoria:** tras mover o renivelar la estructura (se hace con esta retirada manual) y tras una validación rápida fallida (RF-31: la calibración queda "en duda" hasta repetir la validación con éxito o recalibrar). **No hay caducidad por días.** | Dado una vigente, cuando se retira con motivo, entonces el estado indica que no hay calibración vigente y el registro conserva el motivo y la fecha. |
| RF-26 | **Consulta:** se puede listar calibraciones (versión, fecha, origen, estado, vigente sí/no, métricas resumidas) y ver el detalle de una; el estado del sistema muestra la calibración vigente (y si está "en duda"), el último cero (con su antigüedad) y la última validación rápida (con su resultado y si sigue dentro de las 12 h de validez). | Dado varias calibraciones, cuando se lista, entonces aparecen todas con esos campos; y cuando se consulta el estado, entonces muestra la vigente. |
| RF-27 | **Recalcular con otra calibración:** dada una serie cruda, un cero y cualquier calibración `aceptada` del mismo origen, se obtienen sus resultados convertidos sin modificar los crudos ni el registro original de la prueba. (La aplicación a series guardadas depende de la spec de persistencia de series.) | Dado crudos SIMULADOS y dos calibraciones aceptadas, cuando se convierten con cada una, entonces se obtienen dos resultados distintos y los crudos no cambian. |
| RF-28 | **Origen coherente:** una calibración SIMULADA nunca se aplica a datos de origen `real`, ni una real a datos simulados. | Dado una prueba real, cuando solo existe una calibración simulada vigente, entonces la prueba no queda asociada a ella. |

### 4.5 Validación rápida
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-29 | **Procedimiento corto** contra la calibración vigente, con la pesa de 20 lb en **3 posiciones de la malla: el centro (0, 0) y dos esquinas opuestas** (una diagonal; las coordenadas usadas se registran), con las mismas reglas de captura (RF-10..RF-12). | Dado una calibración vigente, cuando se ejecuta la validación rápida, entonces se capturan solo esas posiciones con vacío antes y después. |
| RF-30 | **Resultado registrado:** cada validación rápida guarda fecha, calibración evaluada, capturas crudas, errores de peso y COP por posición, umbrales usados (los **mismos de RF-20**: peso ≤ 2 %, COP ≤ 8 mm) y resultado `pasa` / `falla`. | Dado una validación rápida terminada, cuando se consulta, entonces aparecen esos campos. |
| RF-31 | **Validez y fallo:** una validación rápida que pasa tiene **validez de 12 h**; sin una validación que pase dentro de las últimas 12 h no se inician pruebas reales (RF-03). Si una validación **falla**, la calibración vigente queda **"en duda"** y se rechazan las pruebas reales hasta repetir la validación rápida con éxito (deja de estar en duda) o hacer una nueva calibración aceptada. | Dado el simulador con la mecánica cambiada tras calibrar (SIMULADO), cuando se ejecuta la validación rápida, entonces falla, el estado muestra la vigente "en duda", y un inicio de prueba con origen `real` en esa situación se rechazaría con `409` (comprobable con prueba `pytest` del servicio); y dado una validación que pasó hace más de 12 h, entonces el estado la muestra caducada. |

### 4.6 Simulador y verificación
| ID | Requisito | Criterio de aceptación (Dado / Cuando / Entonces) |
|---|---|---|
| RF-32 | **Mecánica SIMULADA:** el simulador genera crudos a partir de una mecánica simulada configurable y documentada como SIMULADA: cero por celda, sensibilidad por celda con signos distintos, pérdida de carga dependiente de la posición, ruido y deriva del cero. No reproduce ni se presenta como datos medidos. | Dado el simulador, cuando se inspecciona su documentación y sus mensajes, entonces la mecánica está descrita como SIMULADA y todos los mensajes llevan origen `simulado`. |
| RF-33 | **Pesa virtual:** el simulador permite indicar la carga presente (ninguna, o peso en kg en una posición x, y; o una "persona" SIMULADA con un COP que oscila) y un "cambio de mecánica" a mitad de sesión, de modo que el procedimiento completo y la validación rápida se puedan ejecutar sin hardware. | Dado el simulador, cuando el procedimiento pide la pesa en una posición, entonces se puede colocar la pesa virtual allí y la captura refleja esa carga. |
| RF-34 | **Verificación automática ampliada** (extensión de la de la 002, misma regla de un solo comando y mismas reglas de seguridad): calibración SIMULADA completa → `aceptada` y vigente; calibración con cambio de mecánica → `rechazada`; validación rápida que pasa y otra que falla tras un cambio de mecánica; prueba iniciada que registra calibración y cero; captura rechazada por deriva. Al terminar borra las calibraciones, ceros y validaciones SIMULADAS que creó y restaura la vigente previa. | Dado el comando de verificación, cuando termina, entonces hay una fila PASA/FALLA por cada comprobación y el número de calibraciones en PostgreSQL es el mismo que antes. |
| RF-35 | **Pruebas de dominio** (principio VII): `pytest` sin Docker ni hardware para cero, conversión, saturación, ajuste, métricas y criterios, con datos SIMULADOS; el COP se prueba con **casos de carga conocidos en el centro y en cada esquina** y en los puntos medios de los lados. | Dado `pytest`, cuando se ejecuta, entonces existen y pasan pruebas para cada uno de esos casos. |

## 5. Requisitos no funcionales
| ID | Requisito | Métrica |
|---|---|---|
| RNF-01 | La conversión no frena el tiempo real (principio V). | Conversión de una muestra < 10 ms en el servidor; con el simulador a 10 Hz durante 60 s, sin retraso acumulado. |
| RNF-02 | Tiempo del ajuste y de las métricas al terminar el procedimiento. | < 10 s. |
| RNF-03 | Precisión de los resultados. | Peso en kg con 3 decimales; COP en mm con 1 decimal (0.1 mm). |
| RNF-04 | Determinismo. | Mismas entradas → mismos resultados (diferencia 0 o ≤ 1e-9 relativo) en ejecuciones y procesos distintos. |
| RNF-05 | Duración del procedimiento completo (9 + 5 de validación + persona). | ≤ 30 min en condiciones normales; validación rápida ≤ 5 min. |
| RNF-06 | Coherencia de umbrales con la repetibilidad medida. | Los umbrales de RF-20 deben ser mayores que la repetibilidad observada (0.5 % con cero antes/después); la ficha de la calibración la documenta como referencia. |
| RNF-07 | Privacidad (principio VI). | 0 datos identificativos de la persona de validación; solo el peso de referencia. |
| RNF-08 | Secretos y software libre (principios VI, VIII). | 0 secretos en logs/respuestas; 100 % dependencias nuevas con licencia libre. |

## 6. Datos y contratos afectados
- **Serial v1 (depuración):** sin cambios.
- **ESP32 ↔ backend: sin cambios** (sigue en **1.0**, ya redefinida por D-009: `celdas_crudo` enteros con signo de 24 bits,
  `tarar` devuelve `vacio_crudo` y `lecturas`, `LECTURAS_TARA = 30`, sin `calibracion` en la presentación). Las capturas de
  calibración y de validación rápida son adquisiciones iniciadas desde el backend con `iniciar`/`detener` y un UUID creado en
  PostgreSQL, igual que una prueba: el dispositivo no distingue si el UUID es de una prueba o de una captura (confirmado por la
  persona). Los ceros fuera de la calibración usan `tarar`.
- **REST: cambia, v1.1 → v1.2 (aditivo):** cero/tara (la respuesta de `POST /dispositivo/tarar` añade el identificador del cero
  registrado en PostgreSQL, conservando `vacio_crudo` y `lecturas`), vacío opcional tras una prueba (RF-04), procedimiento de
  calibración (crear, capturar por paso, terminar/abandonar), listar/consultar/retirar calibraciones, validación rápida, y en
  `GET /estado`: calibración vigente (y si está "en duda"), último cero con su antigüedad (además de `dispositivo.ultimo_vacio`) y
  última validación rápida con su validez. El registro de prueba identifica calibración y cero usados (la 002 dejaba `calibracion`
  = `SIMULADO` / `sin_calibracion`; la forma aditiva exacta la fija el plan). Nuevos errores `409` con código explícito al iniciar
  una prueba real sin calibración vigente, con la vigente "en duda", sin validación rápida vigente (< 12 h) o con cero de más de
  5 min (RF-03). Sistema de coordenadas del COP documentado (RF-06). Los clientes del cambio son el script de laboratorio y la
  verificación automática; el frontend no cambia.
- **WebSocket backend → frontend:** sin cambios (lo define la spec del plotter, que usará la conversión de RF-05).
- **Modelo ONNX:** sin cambios.
- **PostgreSQL:** nuevos registros de cero, calibración (con las lecturas crudas de sus capturas) y validación rápida; el registro de
  la prueba pasa a referenciar calibración y cero por identificador y, si existe, el vacío posterior (RF-04).
- **MongoDB:** sin cambios (los crudos de las capturas van en PostgreSQL, RF-23).
- **Constitución:** sin cambios; la enmienda del principio II ("lecturas crudas") ya está en la v1.1 (D-009).

## 7. Casos límite y errores
- **Sin dispositivo / desconexión durante el procedimiento:** la captura en curso se descarta y la calibración queda `incompleta` (RF-15).
- **Adquisición activa:** no se puede calibrar, tarar ni validar con una prueba o captura activa, ni iniciar una prueba con una
  calibración o validación rápida en curso.
- **Pesa mal colocada:** se detecta solo a través de las métricas; si el error de COP en una posición de validación supera el umbral,
  la calibración se rechaza (no se puede distinguir colocación errónea de mecánica mala).
- **Celda con signo invertido o sensibilidad muy distinta:** es lo normal en esta plataforma (signos distintos según la celda); el
  modelo no debe suponer signo positivo.
- **Celda que no responde** (crudo constante con y sin carga): se detecta explícitamente durante la calibración: si la respuesta
  de una celda a la carga es menor que un umbral en **todas** las posiciones, la calibración se rechaza con el motivo "celda que no
  responde" indicando cuál. El valor del umbral lo fija el plan y se registra con la calibración.
- **Saturación:** RF-08 / RF-12.
- **Deriva o ruido excesivos:** se repite la captura (RF-12).
- **Carga muy superior a la de ajuste** (persona ≈ 10× la pesa): se valida con RF-13/RF-20; si falla, la calibración se rechaza.
- **Estructura movida tras calibrar:** solo se detecta con la validación rápida o por retirada manual (RF-25, RF-31).
- **Total < 2 kg (p. ej. vacío):** COP no definido (RF-07).
- **Sin calibración vigente, calibración "en duda", sin validación rápida vigente o cero de más de 5 min:** la prueba real se
  rechaza con `409` (RF-03).
- **PostgreSQL caída al terminar una calibración:** no se pierde la calibración en silencio: la respuesta indica el error, el
  backend **reintenta el guardado con los datos en memoria** mientras siga vivo, y la calibración **no queda vigente hasta
  guardarse**. Si el backend se reinicia antes, se pierde y hay que repetir el procedimiento.
- **Reinicio del backend durante el procedimiento:** la calibración en curso queda `incompleta`.

## 8. Chequeo de constitución
| Principio | Cumple | Nota |
|---|---|---|
| 0. Propósito y dominio | ✅ | Mejora la validez del COP, base del análisis. No produce resultados clínicos. |
| I. Spec antes que código | ✅ | Requiere aprobación. La enmienda de la 002 ya se aprobó e implementó aparte (D-009). |
| II. Arquitectura | ✅ | Constitución v1.1 (D-009): el firmware envía lecturas **crudas** y la calibración y el cero se aplican en el backend, como exige esta spec. Las capturas de calibración y de validación rápida son adquisiciones iniciadas por la persona desde el backend con `iniciar`/`detener`: "prueba activa" se interpreta como "adquisición activa" (confirmado por la persona); el ESP32 sigue sin transmitir fuera de una adquisición iniciada por el backend. El procedimiento lo conduce un script de laboratorio por REST; el frontend no calcula; el backend hace cero, ajuste y conversión. |
| III. Contratos | ✅ | REST v1.2 aditivo (backend + clientes: script de laboratorio y verificación automática, en la misma feature). ESP32↔backend sin cambios (1.0, ya redefinida en D-009). |
| IV. Datos y persistencia | ✅ | Crudos sin modificar (RF-01); calibraciones en PostgreSQL con datos crudos y métricas (RF-23); cada prueba registra calibración y cero (RF-03); "los factores solo cambian tras una calibración física documentada": cada calibración real es un procedimiento físico registrado y auditable. Calibraciones SIMULADAS marcadas (RF-16). |
| V. Análisis y ML | ✅ | Conversión y ajuste como funciones puras compartidas (RF-05); no bloquean el tiempo real (RNF-01). Sin ML. |
| VI. Seguridad y privacidad | ⚠️ Desviación temporal (D-006) | Sin login: mientras rija D-006, las operaciones de calibración son públicas en `localhost`. Cuando exista el login (spec login-roles): `admin` y `evaluador` podrán calibrar y hacer la validación rápida; solo `admin` podrá retirar una calibración. Persona de validación sin identidad (RNF-07). |
| VII. Calidad y pruebas | ✅ | `pytest` con centro, esquinas y puntos medios (RF-35); verificación E2E ampliada (RF-34). La persona debe ejecutar el procedimiento con la plataforma real (no lo puede hacer Claude). |
| VIII. Infraestructura | ✅ | Sin servicios nuevos; software libre (RNF-08). |
| IX. Simplicidad | ✅ | Una sola vigente por origen, sin reanudación, sin compensación térmica; el tipo de modelo, el mínimo que cumpla RF-18/RF-20. |
| X. Flujo de git | ✅ | `feature/003-calibracion-malla` desde `develop`, commits `[003] …` (la 002 enmendada ya está integrada en `develop`). |

## 9. Preguntas resueltas (respuestas de la persona, 2026-12-12)
1. **Umbrales (RF-20):** validación peso ≤ 2 %, COP ≤ 8 mm (D-010; inicialmente 5 mm); persona peso ≤ 2 %; sin criterios extra.
2. **Posiciones de validación (RF-09):** 4, en los centros de los cuadrantes (±100, ±100) mm, con la pesa de 20 lb (más la de
   10 lb en el centro, punto 4).
3. **Geometría y malla (RF-06, RF-09):** apoyos en un cuadrado de 500 mm de lado; malla 3×3 a 50 mm hacia dentro de cada apoyo:
   (±200, ±200), (0, ±200), (±200, 0), (0, 0). Se marcan físicamente; tolerancia ±5 mm. *La malla es una propuesta pendiente de
   que la persona la confirme* (se confirma al aprobar la spec).
4. **Pesos (RF-14):** 20 lb (9.072 kg) y 10 lb (4.536 kg), ambas con masa verificada; se registra la verificada, no la nominal.
   Malla con 20 lb; linealidad con 10 lb en el centro como validación adicional (no entra en el ajuste), con los mismos umbrales.
5. **Peso de referencia de la persona (RF-13):** báscula de resolución 0.1 kg; la resolución se registra como incertidumbre.
6. **Dónde se ejecuta (RF-10):** script de laboratorio que usa el backend por REST; interfaz web en una spec posterior.
7. **Recalibración obligatoria (RF-25):** tras mover/renivelar (retirada manual) o tras validación rápida fallida; sin caducidad por días.
8. **Validación rápida (RF-29..RF-31):** centro + 2 esquinas opuestas de la malla; mismos umbrales que RF-20; validez 12 h; si
   falla, la vigente queda "en duda" y se rechazan pruebas reales hasta repetirla con éxito o recalibrar; sin validación vigente
   (< 12 h) tampoco se inician pruebas reales.
9. **Roles (§8 VI):** `admin` y `evaluador` calibran; solo `admin` retira. Mientras rija D-006, público en `localhost`.
10. **Prueba real sin calibración vigente o con cero de más de 5 min (RF-03):** se rechaza con `409` y código explícito.
11. **Vacío tras cada prueba (RF-04):** opcional; si existe se guarda y se registra qué cero se usó.
12. **Kg por celda (RF-05):** estimación de la carga en cada apoyo, para depuración, no para el COP.
13. **Coordenadas (RF-06):** origen en el centro de los 4 apoyos; +x hacia C1/C2, +y hacia C2/C3; la persona mira hacia C2–C3:
    AP = y (+ anterior), ML = x (+ derecha).
14. **Peso mínimo para el COP (RF-07):** 2 kg.
15. **Captura (RF-11, RF-12):** 4 s (≈ 40 lecturas a 10 Hz); estable si dispersión ≤ 0.05 kg equivalentes; deriva máxima entre
    vacíos 0.3 kg equivalentes del total (D-015; antes 0.1).
16. **Calibración incompleta (RF-15):** no se reanuda.
17. **Crudos de las capturas (RF-23):** en PostgreSQL con la calibración.
18. **Paso a vigente (RF-24):** automático al aceptarse.
19. **Celda que no responde (§7):** se detecta (respuesta a la carga menor que un umbral en todas las posiciones; el umbral lo
    fija el plan) y se rechaza con ese motivo.
20. **PostgreSQL caída al terminar (§7):** se reintenta con los datos en memoria mientras el backend siga vivo; no queda vigente
    hasta guardarse.
21. **Precisión y duración (RNF-03, RNF-05):** peso 3 decimales, COP 0.1 mm; procedimiento ≤ 30 min, validación rápida ≤ 5 min.
22. **Capturas y constitución (§6, §8):** las capturas usan `iniciar`/`detener` como una prueba (el dispositivo no distingue);
    "prueba activa" se interpreta como "adquisición activa". La enmienda del principio II ya está en la constitución v1.1 (D-009).

**Notas para el plan (no son preguntas abiertas):** cómo expresar las cuentas en kg equivalentes para los umbrales de RF-12
antes de que exista el ajuste; el umbral de "celda que no responde"; los nombres de los códigos `409` de RF-03; la forma aditiva
de los campos de calibración y cero en el registro de prueba (REST v1.2); qué diagonal se usa en la validación rápida.
