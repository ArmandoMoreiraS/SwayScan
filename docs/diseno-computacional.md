# Diseño computacional de SwayScan — descripción técnica

> **Material de apoyo, no texto de la tesis.** Este documento describe cómo está planteado el software del
> repositorio para que la persona autora lo use como base al redactar su propio capítulo de metodología
> (ver `GOBERNANZA_IA.md` §3 y §5). No debe copiarse tal cual. Si la universidad o el asesor/a piden una
> metodología concreta (p. ej. modelo en V / VDI 2206, cascada, iterativa), hay que ajustar los nombres de
> las fases; aquí se usa una estructura genérica de diseño en ingeniería. Las referencias bibliográficas
> las debe buscar y verificar la persona; este documento no cita fuentes.
>
> Fuentes internas: `docs/contexto/constitucion.md`, `docs/contexto/decisiones.md` (D-001…D-015),
> `specs/001…005`, `docs/contratos/`, código en `firmware/`, `backend/`, `frontend/`, `scripts/`.
> Fecha del estado descrito: 2026-12-13.

---

## 1. Ubicación dentro de la metodología de diseño

El proyecto tiene dos líneas de diseño: la **física** (plataforma, 4 celdas de carga de 50 kg, 4 HX711, ESP32)
y la **computacional** (firmware de adquisición, backend, frontend, bases de datos, calibración por software
y, más adelante, el modelo de aprendizaje automático). Este documento cubre solo la segunda.

El diseño computacional sigue las fases clásicas de diseño en ingeniería, y cada fase deja un artefacto
concreto en el repositorio, lo que da trazabilidad:

| Fase de la metodología | Qué se hace | Artefacto en el repositorio |
|---|---|---|
| 1. Definición del problema y requerimientos | Propósito, dominio (posturografía estática), protocolo de 4 pruebas, restricciones | `docs/contexto/constitucion.md` (principios 0–X) |
| 2. Diseño conceptual | Arquitectura del sistema, reparto de responsabilidades, elección de tecnologías | Constitución §II, decisiones D-002, D-004, D-005 |
| 3. Diseño detallado | Requisitos funcionales y no funcionales por módulo, contratos de comunicación, modelos de datos, algoritmos | `specs/NNN-*/spec.md`, `plan.md`, `docs/contratos/*.md` |
| 4. Implementación | Código por tareas atómicas | `specs/NNN-*/tasks.md`, `firmware/`, `backend/`, `frontend/` |
| 5. Verificación | Pruebas unitarias, de integración y extremo a extremo; con simulador | `backend/tests/` (pytest), tests del frontend, `scripts/verificar_entorno.py` |
| 6. Validación | Contraste con el hardware real y con cargas conocidas | Calibración con malla 3×3, validación V1–V5, verificaciones V-01…V-09 con la placa |
| 7. Iteración / mantenimiento | Cambios justificados que modifican el diseño | Enmiendas (`enmienda-*.md`) y registro de decisiones (D-009, D-014, D-015) |

Se puede leer también como un **modelo en V**: la rama izquierda (requerimientos → arquitectura → specs y
contratos → código) tiene su par en la rama derecha (tests unitarios de funciones puras → tests de integración
de servicios → verificación E2E con simulador → validación con la plataforma real).

### 1.1 Proceso operativo: desarrollo guiado por especificaciones (SDD)

Dentro de las fases 3–5 se aplica *Spec Driven Development* (Constitución, principio I; D-003):

1. `spec.md`: qué debe hacer la funcionalidad (requisitos RF/RNF, casos límite, chequeo contra la constitución).
2. `plan.md` + `tasks.md`: cómo se construye (módulos, decisiones técnicas, tareas atómicas con criterio de verificación).
3. Implementación tarea por tarea y verificación.

La persona aprueba al final de cada fase. Las decisiones duraderas quedan en un registro tipo ADR
(`decisiones.md`), y los cambios posteriores entran como enmiendas, no como reescrituras. Las funcionalidades
ya diseñadas son: 001 infraestructura, 002 adquisición y control, 003 calibración por malla, 004 puente USB
y 005 COP en tiempo real con plotter.

---

## 2. Requerimientos que guían el diseño

**Funcionales (resumen):**
- Adquirir las 4 celdas a 10 Hz y mostrar el COP en tiempo real.
- Ejecutar una evaluación de 4 pruebas de `n` segundos: ojos abiertos/cerrados × superficie rígida/blanda.
- Iniciar y detener la medición desde un botón del frontend; tarar (medir el vacío) bajo comando.
- Calibrar por software y validar la calibración con cargas conocidas.
- Guardar las señales crudas y poder recalcular todo a partir de ellas.
- Extraer características de la curva COP en una región de interés (ROI) y, en una fase posterior, analizarlas
  con un modelo entrenado.

**No funcionales / restricciones:**
- Reproducibilidad: los datos crudos se guardan sin modificar (principio IV).
- Una sola fuente de verdad (el backend) y un frontend que no calcula (principio II).
- Contratos versionados entre componentes (principio III).
- Seguridad: login con roles, contraseñas con hash, tráfico cifrado, datos personales solo en PostgreSQL (principio VI).
- Solo software libre y contenedores, un solo comando para levantar todo (principio VIII).
- Simplicidad (YAGNI), por ser una tesis (principio IX).
- Uso de investigación: la interfaz debe decir que el resultado no es un diagnóstico médico.

---

## 3. Diseño conceptual: arquitectura

```
ESP32 + 4×HX711 ──WebSocket──▶ Backend FastAPI ──WebSocket──▶ Frontend Angular ◀── navegador
 (crudos, 10 Hz)  ◀─comandos──   adquisición, conversión,      ◀──REST──  (pantalla de medición,
                                 COP, calibración, ML ONNX                 plotter del COP)
                                     │              │
                                PostgreSQL       MongoDB
                           (entidades, IDs,   (series crudas)
                            calibraciones,
                            características)
         Todo en docker compose; proxy HTTPS/WSS delante (pendiente)
```

Decisiones de arquitectura y su justificación:

| Decisión | Justificación |
|---|---|
| El firmware **solo adquiere** y envía cuentas crudas del HX711 (24 bits), sin factor ni tara (D-009) | La calibración puede cambiar sin reprogramar la placa; los datos guardados permiten recalcular con otra calibración |
| ESP32 como **cliente WebSocket** del backend, sin broker (D-005) | Un solo dispositivo; datos y comandos por el mismo canal; menos componentes |
| **Backend como única fuente de verdad** | El cálculo (COP, características, inferencia) está en un solo sitio y es el mismo para la app y el entrenamiento |
| **Frontend sin cálculo** | Presenta lo que envía el backend; evita resultados distintos entre clientes |
| **PostgreSQL + MongoDB** (D-004) | Datos relacionales (pacientes, evaluaciones, calibraciones) en Postgres, que es dueño de los IDs; series temporales voluminosas en Mongo, referenciadas por esos IDs y sin datos personales |
| **ONNX Runtime** para inferencia (D-002) | Separa entrenamiento e inferencia; el servidor no depende de librerías de entrenamiento |
| **Contenedores** (`docker compose`) | Entorno reproducible y despliegue en servidor propio con el mismo archivo |

Mientras no existe el firmware WiFi, un **puente USB** (`scripts/puente_usb.py`, spec 004) conecta el Serial
del ESP32 con el WebSocket del backend usando el mismo contrato, de modo que el backend no distingue el
transporte.

---

## 4. Diseño detallado

### 4.1 Contratos de comunicación (`docs/contratos/`)
- **ESP32 ↔ backend v1.0:** WebSocket `/ws/dispositivo`, mensajes JSON con campo `tipo`: `presentacion`,
  `muestra` (`celdas_crudo {C1..C4}`, enteros con signo de 24 bits), `respuesta`; comandos `iniciar`,
  `detener`, `tarar` con `id`. Reenvío único de un comando sin confirmación (D-014) por el ruido observado en el USB.
- **Transporte USB v1:** cómo viaja ese mismo contrato por el Serial durante el desarrollo.
- **REST v1.x:** crear/detener prueba, tarar, estado, calibraciones, salud.
- **ws-stream v1.0:** backend → frontend; primero un mensaje `estado`, después las muestras ya convertidas (kg y COP).
- **Serial v1 (heredado):** CSV `tiempo_ms,celda1_kg,…,total_kg`, solo para depuración.

Cualquier cambio de contrato actualiza ambos extremos y sube la versión.

### 4.2 Módulos del backend (`backend/app/`)
| Paquete | Responsabilidad |
|---|---|
| `domain/` | Mensajes del dispositivo y del stream, prueba, procedimiento, errores: validación de datos de entrada |
| `analysis/` | **Funciones puras** (sin E/S ni reloj): geometría, cero, conversión, ajuste, evaluación de la calibración, capturas |
| `acquisition/` | Servicio de pruebas (una sola prueba activa), servicio de calibración, lector serie |
| `ws/` | WebSocket del dispositivo, stream al frontend y difusor (cola de 50 muestras por cliente, descarta la más antigua) |
| `api/` | Endpoints REST |
| `infra/` | Repositorios PostgreSQL, migraciones SQL numeradas, chequeos de BD |
| `ml/` | Carga perezosa del modelo ONNX (esqueleto; la inferencia está pendiente de spec) |

Que el análisis sea puro es una decisión deliberada (principio V): las mismas funciones las usan la app y el
futuro entrenamiento, y se pueden probar con casos de carga conocidos.

### 4.3 Modelo geométrico y cálculo del COP
- Origen en el centro de los cuatro apoyos; semilado de 250 mm; +x hacia C1/C2 (ML) y +y hacia C2/C3 (AP).
- Para cada muestra: `q_i = (c_i − z_i) / s_i`, donde `c_i` es la lectura cruda, `z_i` el cero (vacío medido
  con `tarar`) y `s_i` la sensibilidad de la celda (cuentas/kg). La carga total aproximada es `Q = Σ q_i`.
- De los `q_i` sale una posición estimada normalizada `(u, v)`, recortada a ±1,2 para que el polinomio no se
  dispare con cargas casi nulas.
- **Peso corregido:** polinomio de grado 2 en `(u, v)` con términos `[1, u, v, u², v², uv]`, que corrige la
  pérdida de carga que depende de la posición.
- **COP corregido:** corrección afín `[1, u, v]` para `x` y para `y`.
- Este modelo (`polinomio_posicion_v1`, D-010) se compara con una línea base de un factor por celda, que no
  basta para cumplir los criterios.

### 4.4 Calibración por software (spec 003)
- **Ajuste:** pesa de 20 lb en una malla de 3×3 posiciones (A1–A9, a ±200 mm), recorridas en serpentina, con un
  vacío antes y después de cada carga; el cero de cada carga es el promedio de ambos vacíos. Mínimos cuadrados (numpy).
- **Validación:** posiciones distintas a las de ajuste (V1–V4 con 20 lb a ±100 mm y V5 en el centro con 10 lb) y una
  captura con una persona de peso de referencia.
- **Criterios de aceptación:** error de peso ≤ 2 %, error de COP ≤ 8 mm, persona ≤ 2 %; límite de deriva entre vacíos
  de 0,3 kg (D-015).
- **Gestión:** las calibraciones se versionan y cada prueba registra la que usó (`cal-<versión>`); hay una
  validación rápida (centro + diagonal C2–C4) para comprobar que la vigente sigue siendo válida.
- **Fuente de incertidumbre documentada:** la deriva térmica del cero en celdas de medio puente (D-015), que hay que
  tratar en la tesis.

### 4.5 Flujo en tiempo real (spec 005)
Botón *Iniciar* (frontend) → `POST /pruebas` (backend crea el registro en PostgreSQL y carga modelo y cero) →
comando `iniciar` al ESP32 → muestras crudas a 10 Hz → conversión síncrona (microsegundos, sin consultar la BD) →
difusor → `/ws/stream` → plotter en canvas (Angular con *signals*). Si no hay calibración, el sistema dice
`sin_calibracion` y no muestra un valor inventado. Las muestras que llegan sin una prueba activa se descartan.

### 4.6 Datos y persistencia
- **PostgreSQL:** usuarios, pacientes, evaluaciones, pruebas (condición, duración, ROI), calibraciones,
  características, etiquetas clínicas, resultados del modelo. Genera los UUID.
- **MongoDB:** series crudas de los 4 canales por `prueba_id`, solo con IDs y señales (spec *persistencia-series*, pendiente).
- Cada prueba registra condición, duración, calibración, versión de firmware y, si aplica, versión del modelo:
  procedencia completa para reproducir cualquier resultado.

### 4.7 Seguridad (planificada)
Login con roles `admin` y `evaluador`, contraseñas con bcrypt/argon2, JWT, proxy HTTPS/WSS y secretos en `.env`.
Excepción temporal (D-006): por ahora sin login ni TLS, con puertos publicados solo en `localhost` y sin datos
reales de pacientes.

---

## 5. Diseño del componente de aprendizaje automático (detección)

> **Estado:** está definido a nivel de arquitectura (Constitución 0 y V, D-002, D-004, D-005). Las características
> concretas y el modelo **se decidirán en specs propias**; en el código solo existe la carga del `.onnx`
> (`backend/app/ml/inference.py`). Lo de abajo separa lo **acordado** de lo **propuesto**, que hay que validar con el asesor/a.

### 5.1 Planteamiento en dos fases (acordado)
1. **Recolección y caracterización:** se capturan muchas evaluaciones etiquetadas (grupo o diagnóstico guardado en
   PostgreSQL, con consentimiento informado) y se extraen sus características. Es la fase de investigación.
2. **Análisis automático:** con esas características se entrena un modelo fuera de la app (`backend/training/`),
   se exporta a ONNX y la app lo usa para analizar evaluaciones nuevas (`backend/app/ml/`).

### 5.2 Pipeline de datos (acordado en estructura)
```
crudos 4 canales (MongoDB)
  → conversión con la calibración de la prueba (analysis/)       [funciones puras]
  → serie COP (x = ML, y = AP) a 10 Hz
  → recorte a la ROI temporal (p. ej. quitar el transitorio inicial)
  → extracción de características por prueba
  → vector de la evaluación (4 condiciones)
  → [entrenamiento: training/ → .onnx + ficha .json]
  → [inferencia: ml/ con ONNX Runtime → resultado guardado en PostgreSQL]
```
Como el preprocesamiento y la extracción usan **las mismas funciones** en entrenamiento y en producción, se evita
que el modelo vea en la app datos procesados de otra forma que en el entrenamiento (*training/serving skew*).

### 5.3 Características (propuesta; las mencionadas en la constitución van primero)
- Del dominio del tiempo: área de balanceo (p. ej. elipse de confianza), longitud de trayectoria, velocidad media
  (total, AP, ML), rangos y desviaciones AP/ML, distancia media al centro.
- Del dominio de la frecuencia: potencia por bandas o frecuencia media. **Restricción:** a 10 Hz solo hay
  contenido hasta 5 Hz (Nyquist, D-004), y el modelo debe entrenarse y usarse con datos a 10 Hz.
- Entre condiciones: cocientes tipo Romberg (ojos cerrados / ojos abiertos; superficie blanda / rígida), que
  muestran cuánto depende la persona de la visión y de la propiocepción. El protocolo de 4 pruebas permite calcularlos.
- Cada característica se implementa como función pura con test (principio VII).

### 5.4 Entrenamiento y validación (propuesta)
- Con pocas evaluaciones (situación esperable en una tesis), conviene empezar por modelos sencillos e
  interpretables (regresión logística, SVM, bosque aleatorio) sobre las características, y no por redes profundas
  sobre la señal cruda.
- **Partición por paciente** (ningún paciente en entrenamiento y prueba a la vez) y validación cruzada estratificada
  para no sobrestimar el rendimiento.
- Métricas: sensibilidad, especificidad, AUC y matriz de confusión, comparadas con una línea base (p. ej. la
  característica individual más discriminante).
- Normalización y selección de características se ajustan solo con el conjunto de entrenamiento y se exportan dentro del modelo o en la ficha.

### 5.5 Empaquetado e inferencia (acordado)
- Cada `.onnx` lleva una ficha `<modelo>.json`: versión, dataset, preprocesamiento, características, esquema de
  entrada/salida (10 Hz) y métricas de validación.
- En producción solo se usa ONNX Runtime; la inferencia corre fuera del flujo en tiempo real (después de cerrar la
  prueba o la evaluación) y nunca lo bloquea.
- El resultado (p. ej. probabilidad o grupo más probable, con la versión del modelo) se guarda en PostgreSQL y el
  frontend lo muestra con el aviso de que **no es un diagnóstico médico**.

---

## 6. Verificación y validación del software
- **Unitarias (pytest):** parseo de mensajes, conversión, COP con casos de carga conocidos (centro y esquinas),
  ajuste y criterios de calibración, servicios de adquisición, reenvío. Más de 550 tests en el backend.
- **Frontend:** `npm run build` sin errores y tests de servicios (stream, control, salud).
- **Extremo a extremo:** `scripts/verificar_entorno.py` levanta el sistema con un **simulador del ESP32** cuyos
  datos están marcados *SIMULADOS* y recorre los flujos (adquisición, calibración, stream; `--con-puente` para el USB).
- **Validación con hardware (pendiente):** V-01…V-09 con la placa real, primera calibración real con
  `scripts/calibrar_plataforma.py` y comprobación de los criterios de §4.4.

---

## 7. Estado actual

| Componente | Estado |
|---|---|
| Infraestructura (compose, Postgres, Mongo, salud) | Implementada (001) |
| Adquisición y control, contrato de crudos | Implementada (002 + D-009, D-014) |
| Calibración por malla 3×3 | Implementada (003); falta la calibración real |
| Puente USB | Implementado (004); falta la verificación con la placa |
| COP en tiempo real y plotter | Implementado (005) |
| Persistencia de series en MongoDB | Pendiente (siguiente spec) |
| Firmware WiFi + WebSocket a 10 Hz | Pendiente (el firmware actual envía a 5 Hz) |
| Login y roles, proxy HTTPS, despliegue | Pendiente |
| ROI, características, entrenamiento, inferencia ONNX | Pendiente (fase 2, specs propias) |

---

## 8. Lo que debe hacer la persona autora al redactar
- Elegir la metodología que pide la universidad y reetiquetar las fases de §1.
- Buscar y verificar en la fuente original las referencias de posturografía, COP, características y validación de modelos.
- Escribir con sus propias palabras; usar este documento como guion.
- Incluir la declaración de uso de IA (`GOBERNANZA_IA.md` §5).
- No presentar como resultados los datos del simulador ni las cifras de diseño (umbrales); los resultados salen de la calibración y las mediciones reales.
