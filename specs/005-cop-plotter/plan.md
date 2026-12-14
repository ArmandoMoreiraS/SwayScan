# Plan 005 — COP en tiempo real y plotter en el frontend

- **Spec:** [spec.md](spec.md) (aprobada por D-011, 2026-12-13)
- **Fecha:** 2026-12-13
- **Estado:** propuesto; excepción D-011 (sin aprobación intermedia). Las decisiones de §6 las revisa la persona a posteriori.

## 1. Enfoque
- **Backend: conversión y publicación dentro del servicio existente, sin tareas nuevas.** `ServicioPruebas._procesar_muestra` (síncrono, 10 Hz)
  ya recibe la muestra validada; tras `registrar_valida == "valida"` llama a una función pura que construye el mensaje `muestra`
  (conversión de la 003 + tiempo relativo) y a `publicador.publicar(msg)`, que **no hace `await`**: serializa el JSON una vez y lo
  deja en la cola de cada cliente. La conversión de una muestra cuesta ≈ decenas de microsegundos (RNF-01 de la 003 ya lo mide < 10 ms),
  así que no hace falta hilo ni tarea. Un `try/except` alrededor aísla cualquier fallo (RF-06).
- **Parámetros de la prueba fijados al iniciar (RF-02):** `_asociar_calibracion` ya consulta `contexto()` antes de crear la prueba. Se amplía
  ese diccionario con el **modelo** de la vigente (`ficha.modelo.parametros`) y el cero ya trae sus `valores`. Con ellos se crea un objeto
  `ConversionPrueba` (puro, en memoria) que vive mientras la prueba está activa. Durante la prueba no hay consultas a PostgreSQL.
- **Difusor con cola por cliente (RF-13, RF-14):** nuevo `app/ws/difusor.py` (sin importar FastAPI, probable sin red). Cada cliente tiene una
  `deque` de `(tipo, texto)` y un `asyncio.Event`. `encolar` es síncrono: si es `muestra` y ya hay 50 muestras pendientes, borra la **más antigua**
  de ese cliente; los mensajes de control nunca se descartan. El WebSocket de cada cliente lo atiende su propia tarea (`await ws.send_text`),
  de modo que un cliente lento solo se atrasa a sí mismo. El descarte se cuenta y se informa de forma agregada (mismo bucle de log que los
  descartes sin prueba).
- **Orden `prueba_iniciada` → muestras → `prueba_terminada` (RF-10):** la prueba se anuncia solo cuando el dispositivo confirma `iniciar`. Como una
  muestra puede llegar entre la confirmación y la reanudación de `iniciar()`, las muestras convertidas **antes del anuncio se retienen** en una
  lista y se publican justo después de `prueba_iniciada`. `prueba_terminada` se publica en `_finalizar` justo tras dejar `_activa = None` (así no
  hay muestras posteriores) y solo si la prueba fue anunciada (una `fallida` nunca se anuncia).
- **Contrato nuevo `ws-stream` v1.0** (`docs/contratos/ws-stream-v1.md`): 5 tipos (`estado`, `dispositivo`, `prueba_iniciada`, `muestra`,
  `prueba_terminada`), solo salida. REST y ESP32↔backend no cambian.
- **Frontend: sin librerías nuevas (RF-31).** Un `StreamService` (WebSocket, señales de estado de conexión, reconexión a los 2 s, decodificador
  tolerante), un `ControlService` (REST: `GET /estado`, `POST /dispositivo/tarar`, `POST /pruebas`, `POST /pruebas/{id}/detener`, con traducción de
  errores legibles), un `MedicionStore` (estado de la pantalla) y una página `MedicionPage` con dos componentes de canvas (trayectoria X-Y y COP
  frente al tiempo). La **lógica de datos del plotter es pura y probada** (`series.ts`: buffer de 6 000, tramos con huecos, encuadres); el dibujo
  en canvas es una capa fina sin lógica de negocio. Se redibuja con `requestAnimationFrame` y una marca de "sucio" (≤ 1 vez por fotograma).
- **Verificación E2E:** grupo nuevo `scripts/verificacion/grupo_stream.py` (filas `S01..S09`). Como necesita la calibración SIMULADA vigente que crea
  el grupo de calibración, se ejecuta mediante **dos ganchos** que `grupo_calibracion.ejecutar` llama tras `C03` (sin calibración vigente) y tras
  `C12` (con calibración vigente y antes de `C14`/`C13`, que la retira). F33 se **enmienda** (ya no exige un stream mudo).
- **No se tocan:** `firmware/`, `backend/migrations/`, `backend/requirements.txt`, `frontend/package.json`, contratos REST y ESP32↔backend, `.env*`.

## 2. Componentes afectados
| Capa | Archivo / módulo | Cambio |
|---|---|---|
| docs | `docs/contratos/ws-stream-v1.md` | crear (v1.0) |
| backend | `backend/app/domain/mensajes_stream.py` | crear (puro: constructores de mensajes y `ConversionPrueba`) |
| backend | `backend/app/ws/difusor.py` | crear (`Difusor`, `ClienteStream`; sin FastAPI) |
| backend | `backend/app/ws/stream.py` | modificar: reemplaza el esqueleto `ConnectionManager` por el manejador de `/ws/stream` |
| backend | `backend/app/acquisition/servicio.py` | modificar: `publicador`, conversión en `_procesar_muestra`, anuncio/fin de prueba, `dispositivo`, `mensaje_estado()`, `resumen_publicacion()` |
| backend | `backend/app/infra/calibraciones_repo.py` | modificar: `contexto()` añade `vigente["modelo"]` |
| backend | `backend/app/main.py` | modificar: crea `Difusor`, lo pasa al servicio, `app.state.difusor`, log agregado |
| backend | `backend/tests/falsos.py`, `conftest.py` | modificar: `contexto()` del repo en memoria con `modelo`; fixture con `Difusor`; `PublicadorFalso` |
| backend | `backend/tests/test_mensajes_stream.py`, `test_difusor.py`, `test_servicio_publicacion.py`, `test_ws_stream.py` | crear |
| scripts | `scripts/simulador_esp32.py` | modificar: `registrar_envios` opcional (instante de envío por `seq`) |
| scripts | `scripts/verificacion/grupo_stream.py` | crear (S01..S09) |
| scripts | `scripts/verificacion/grupo_calibracion.py` | modificar: `ejecutar(tabla, ganchos=None)` |
| scripts | `scripts/verificacion/grupo_flujo_b.py` | modificar: F33 (enmienda) |
| scripts | `scripts/verificar_entorno.py` | modificar: importa el grupo y pasa los ganchos (**punto de integración con la 004**, ver §5) |
| frontend | `frontend/src/app/core/services/config.service.ts` | crear (extrae `apiUrl$` de `HealthService`) |
| frontend | `frontend/src/app/core/services/health.service.ts` | modificar: usa `ConfigService` |
| frontend | `frontend/src/app/core/models/stream.ts`, `rest.ts` | crear (tipos y decodificador) |
| frontend | `frontend/src/app/core/services/stream.service.ts`, `control.service.ts`, `errores.ts` (+ `.spec.ts`) | crear |
| frontend | `frontend/src/app/core/services/realtime.service.ts` | **eliminar** (esqueleto sin consumidores) |
| frontend | `frontend/src/environments/environment.ts` | modificar: se quita `wsUrl` (la URL se deriva de `apiUrl`) |
| frontend | `frontend/src/app/features/medicion/` (`plotter/series.ts`, `plotter/dibujo.ts`, `plotter/trayectoria.component.ts`, `plotter/tiempo.component.ts`, `medicion.store.ts`, `medicion.page.ts/.html/.scss` + specs) | crear |
| frontend | `frontend/src/app/app.routes.ts` | modificar: ruta `''` → `MedicionPage` |
| raíz | `README.md` | modificar: pantalla de medición, stream y filas S01..S09 |
| firmware / REST / ESP32↔backend / migraciones / `package.json` | — | no se tocan |

## 3. Contratos

### 3.1 `/ws/stream` — ws-stream v1.0 (backend → frontend, solo salida)
Transporte: `ws://<backend>/ws/stream` (`wss://` tras el proxy). Cada mensaje es un objeto JSON en una trama de **texto** con el campo `tipo`.
Los mensajes del cliente se leen y se **ignoran** (cualquier trama, incluida binaria). Campos desconocidos se ignoran (menor = solo campos añadidos;
mayor distinta de 1 = incompatible). Todo ejemplo marcado **SIMULADO**. Fechas ISO 8601 UTC.

| `tipo` | Campos (exactos) |
|---|---|
| `estado` | `contrato` ("1.0"), `dispositivo` {`conectado` bool, `origen` "real"\|"simulado"\|null, `firmware` str\|null}, `prueba` (objeto de `prueba_iniciada` sin `tipo`) \| null |
| `dispositivo` | `conectado`, `origen`, `firmware` (null cuando `conectado` es false) |
| `prueba_iniciada` | `prueba_id` (UUID), `condicion` (1–4), `duracion_s` (número), `inicio`, `origen`, `calibracion` ("cal-<n>" \| "SIMULADO" \| "sin_calibracion"), `conversion` ("calibrada" \| "sin_calibracion") |
| `muestra` | `prueba_id`, `seq` (int ≥ 0), `t_ms` (int), `t_s` (número, 3 decimales: tiempo relativo a la primera muestra válida de la prueba, la primera vale 0), `origen`, `conversion`, `peso_kg` (3 dec. \| null), `cop_x_mm`, `cop_y_mm` (1 dec. \| null), `cop_estado` ("ok" \| "carga_insuficiente" \| "sin_calibracion"), `saturada` bool, `celdas_saturadas` (lista de "C1".."C4"), `crudo` ({C1..C4} enteros, solo con `sin_calibracion`, si no null), `neto` ({C1..C4} = crudo − último vacío conocido al iniciar, 1 dec.; null si calibrada o si no hubo tara) |
| `prueba_terminada` | `prueba_id`, `estado` ("completada" \| "detenida" \| "interrumpida"), `fin`, `contadores` (el mismo objeto que `prueba.contadores` de REST: `recibidas`, `validas`, `descartadas`, `invalidas`, `fuera_de_orden`, `duplicadas`, `perdidas`, `frecuencia_hz`) |

Reglas de contenido de `muestra` (todas con `conversion`):
- `calibrada` y peso ≥ 2 kg → `cop_estado = "ok"`, COP numérico. Peso < 2 kg (o `Q ≤ 0`) → `cop_estado = "carga_insuficiente"`, COP `null`, peso numérico.
- `sin_calibracion` → `peso_kg`, `cop_x_mm`, `cop_y_mm` = `null`; `cop_estado = "sin_calibracion"`; `crudo` y `neto` informados. **Nunca un COP o peso estimado.**
- Sin kg por celda. Coordenadas = las de la 003: x = ML (+ derecha, hacia C1/C2), y = AP (+ anterior, hacia C2/C3), origen en el centro, apoyos ±250 mm.
- `saturada`/`celdas_saturadas` siempre presentes (función `saturadas` de la 003 sobre el crudo).
Orden por cliente: `estado` primero; después los mensajes en el orden en que se generan; las `muestra` de una prueba solo entre su `prueba_iniciada`
(o el `estado` que la incluye) y su `prueba_terminada`. Al desconectarse el dispositivo con prueba activa: `prueba_terminada` (`interrumpida`) y después `dispositivo` (`conectado: false`).
Descarte: solo `muestra`, la más antigua pendiente de ese cliente, con 50 pendientes. `estado`, `dispositivo`, `prueba_iniciada` y `prueba_terminada` nunca se descartan.

Ejemplos **SIMULADOS**:
```json
{"tipo":"estado","contrato":"1.0","dispositivo":{"conectado":true,"origen":"simulado","firmware":"simulador-0.2"},"prueba":null}
{"tipo":"prueba_iniciada","prueba_id":"3f2b…","condicion":2,"duracion_s":10.0,"inicio":"2026-12-13T15:00:00+00:00","origen":"simulado","calibracion":"cal-3","conversion":"calibrada"}
{"tipo":"muestra","prueba_id":"3f2b…","seq":12,"t_ms":1200,"t_s":1.2,"origen":"simulado","conversion":"calibrada","peso_kg":70.012,"cop_x_mm":12.3,"cop_y_mm":-4.8,"cop_estado":"ok","saturada":false,"celdas_saturadas":[],"crudo":null,"neto":null}
{"tipo":"muestra","prueba_id":"7a10…","seq":3,"t_ms":300,"t_s":0.3,"origen":"simulado","conversion":"sin_calibracion","peso_kg":null,"cop_x_mm":null,"cop_y_mm":null,"cop_estado":"sin_calibracion","saturada":false,"celdas_saturadas":[],"crudo":{"C1":120500,"C2":-84800,"C3":40300,"C4":-14900},"neto":{"C1":99.6,"C2":199.6,"C3":299.8,"C4":100.1}}
{"tipo":"prueba_terminada","prueba_id":"3f2b…","estado":"completada","fin":"2026-12-13T15:00:10+00:00","contadores":{"recibidas":100,"validas":100,"descartadas":0,"invalidas":0,"fuera_de_orden":0,"duplicadas":0,"perdidas":0,"frecuencia_hz":10.0}}
```

### 3.2 Firmas internas del backend
```python
# app/domain/mensajes_stream.py   (puro: sin I/O ni relojes; importa app.analysis.conversion)
CONTRATO_STREAM = "1.0"
def mensaje_dispositivo(conectado: bool, origen: str | None, firmware: str | None) -> dict           # tipo "dispositivo"
def mensaje_prueba_iniciada(prueba: dict, conversion: str) -> dict       # `prueba` = SeguimientoPrueba.a_dict(ACTIVA, None); tipo "prueba_iniciada"
def mensaje_prueba_terminada(prueba: dict) -> dict                       # `prueba` = a_dict(estado_final, fin)
def mensaje_estado(dispositivo: dict, prueba_iniciada: dict | None) -> dict   # `prueba_iniciada` ya construido; se le quita "tipo"
class ConversionPrueba:
    def __init__(self, prueba_id: str, origen: str, modelo: Modelo | None, cero: dict[str, float] | None,
                 ultimo_vacio: dict[str, float] | None): ...
    @property
    def tipo(self) -> str                                                # "calibrada" si hay modelo y cero; si no "sin_calibracion"
    def muestra(self, seq: int, t_ms: int, celdas: Mapping[str, int]) -> dict   # mensaje `muestra`; la 1.ª llamada fija t0
# app/ws/difusor.py
MAX_MUESTRAS_PENDIENTES = 50
class ClienteStream:
    descartadas: int                          # acumuladas
    def encolar(self, tipo: str, texto: str) -> None      # síncrono; descarta la muestra más antigua si hay 50 pendientes
    async def siguiente(self) -> str
    @property
    def muestras_pendientes(self) -> int
class Difusor:
    def __init__(self, max_muestras: int = MAX_MUESTRAS_PENDIENTES): ...
    def registrar(self, inicial: dict) -> ClienteStream   # el `estado` queda como primer mensaje, antes de cualquier publicación
    def quitar(self, cliente: ClienteStream) -> None
    def publicar(self, mensaje: dict) -> None             # json.dumps una vez; nunca espera ni lanza
    def resumen_descartes(self) -> str | None             # texto agregado desde la última llamada
# app/acquisition/servicio.py (ampliaciones)
class Publicador(Protocol):
    def publicar(self, mensaje: dict) -> None: ...
class ServicioPruebas:
    def __init__(self, repo, reloj=..., ahora=..., contexto=None, publicador: Publicador | None = None): ...   # None = sin publicación (tests de la 002/003 sin cambios)
    def mensaje_estado(self) -> dict                      # lo que recibe cada cliente nuevo
    def resumen_publicacion(self) -> str | None           # errores de conversión agregados desde la última llamada
```
`contexto()` de `RepoCalibraciones`: `vigente` gana la clave `"modelo": dict | None` (= `ficha["modelo"]["parametros"]` o `None` si la ficha no lo trae). El repo en memoria de `falsos.py` hace lo mismo.
`_asociar_calibracion` devuelve además `"modelo"` (`Modelo.desde_dict`, o `None`) y `"cero_valores"`; si el modelo es `None` la conversión de la prueba es `sin_calibracion` (se registra un aviso: no se inventa nada).

### 3.3 Frontend (tipos y servicios)
```ts
// core/models/stream.ts
export type Origen = 'real' | 'simulado';
export type MensajeStream = MsgEstado | MsgDispositivo | MsgPruebaIniciada | MsgMuestra | MsgPruebaTerminada;   // interfaces con los campos de §3.1
export function decodificarMensaje(texto: string): MensajeStream | null;   // null si no es JSON/objeto, sin `tipo` o `tipo` desconocido; ignora campos extra
export const CONTRATO_STREAM_MAYOR = 1;
export function contratoCompatible(contrato: string): boolean;             // mayor === 1
// core/services/stream.service.ts
export type EstadoConexion = 'conectando' | 'conectado' | 'desconectado';
export const WEBSOCKET_FACTORY: InjectionToken<(url: string) => WebSocket>;   // por defecto `new WebSocket(url)`; los tests inyectan uno falso
export function urlStream(apiUrl: string): string;                          // http→ws, https→wss, + "/ws/stream" (sin doble barra)
@Injectable({ providedIn: 'root' }) export class StreamService {
  readonly conexion: Signal<EstadoConexion>;
  readonly incompatible: Signal<boolean>;
  readonly mensajes$: Observable<MensajeStream>;          // solo mensajes decodificados (los desconocidos no salen)
  abrir(): void; cerrar(): void;                          // abrir es idempotente; cerrar cancela el reintento
}   // reintento: setTimeout(2000) tras cada cierre mientras esté "abierto"
// core/models/rest.ts
export interface ErrorLegible { mensaje: string; indicacion: string | null; codigo: string | null }
// core/services/errores.ts
export function traducirError(error: unknown): ErrorLegible;   // HttpErrorResponse: 0 → "backend no alcanzable"; 422 → "datos no válidos"; 409/502/503/504 → `error.error.mensaje` + indicación por código; si no, genérico sin traza ni JSON
// core/services/control.service.ts
@Injectable({ providedIn: 'root' }) export class ControlService {
  estado(): Observable<EstadoRest>;                                   // GET {apiUrl}/estado
  tarar(): Observable<ResultadoTara>;                                 // POST {apiUrl}/dispositivo/tarar
  iniciar(condicion: number, duracionS: number): Observable<{ prueba: PruebaRest }>;   // POST {apiUrl}/pruebas
  detener(pruebaId: string): Observable<{ prueba: PruebaRest; advertencias: string[] }>;   // POST {apiUrl}/pruebas/{id}/detener
}
```
`EstadoRest` solo declara los campos que la pantalla usa de `GET /estado` (`dispositivo`, `prueba_activa`, `calibracion`, `cero`) tal como los da la REST v1.2. Textos de las indicaciones (RF-23): `cero_desactualizado` → "Tare de nuevo con la plataforma vacía";
`validacion_rapida_requerida`/`calibracion_en_duda`/`sin_calibracion_vigente` → "Ejecute la validación rápida / la calibración con el script de laboratorio (scripts/calibrar_plataforma.py)";
`dispositivo_sin_respuesta` → "Revise la conexión del dispositivo"; `dispositivo_rechazo` → "El dispositivo rechazó la orden; reintente"; `prueba_activa` → "Hay una prueba en curso; deténgala o espere a que termine";
`operacion_en_curso` → "Espere a que termine la operación en curso"; `procedimiento_en_curso` → "Hay una calibración o validación en curso"; `dispositivo_no_conectado` → "Conecte el dispositivo";
`postgres_no_disponible` → "La base de datos no está disponible; reintente en unos segundos".

### 3.4 Lógica pura del plotter (`features/medicion/plotter/series.ts`)
```ts
export const CAPACIDAD_PLOTTER = 6000;
export interface PuntoCop { seq: number; t_s: number; x: number | null; y: number | null; }   // x,y null = hueco
export class BufferMuestras {                 // capacidad fija; push descarta la más antigua; no calcula nada
  push(m: MsgMuestra): void; limpiar(): void; get longitud(): number; datos(): readonly MsgMuestra[];
}
export function segmentar(muestras: readonly MsgMuestra[]): MsgMuestra[][];       // tramos con COP numérico; corta en COP nulo y en hueco de seq (seq ≠ anterior+1)
export type VistaXY = { xmin: number; xmax: number; ymin: number; ymax: number };
export function vistaCompleta(): VistaXY;                                           // ±250 mm
export function vistaAjustada(muestras: readonly MsgMuestra[]): VistaXY;            // encuadre con la MISMA escala en ambos ejes, lado mínimo 20 mm (centrada en la trayectoria)
export function rangoVertical(valores: readonly number[], minimo = 10): [number, number];   // rango mínimo 10 mm
export function aPixeles(v: VistaXY, ancho: number, alto: number, x: number, y: number): [number, number];   // misma escala, y hacia arriba
```
`dibujo.ts` solo recibe estos datos y un `CanvasRenderingContext2D` (rótulos C3 C2 / C4 C1 en las esquinas, flecha "frente" en el lado C2–C3, trayectoria, punto actual).
La ausencia de `getContext` (jsdom) no debe lanzar excepciones.

## 4. Estrategia de pruebas
- **Backend (`pytest`, sin Docker ni hardware, datos SIMULADOS; tests antes que implementación):**
  - `test_mensajes_stream.py`: forma exacta de cada mensaje (claves de §3.1); `ConversionPrueba` calibrada **igual** a `convertir_muestra` con los mismos crudos, cero y modelo (RF-01); `sin_calibracion` con peso y COP `None`, `crudo`, `neto` (con y sin vacío) (RF-03); `carga_insuficiente` (RF-04); saturación en `CRUDO_MAX`/`CRUDO_MIN` con celda listada (RF-05); tiempo relativo (primera = 0, n-ésima = (n−1)·0.1, 3 decimales) (RF-07); redondeo 3/1 decimales y nunca COP numérico con estado ≠ `ok` (RF-12); los diccionarios de entrada no se modifican.
  - `test_difusor.py`: orden y entrega a varios clientes (RF-13); cola de 50: el cliente que no consume tiene como mucho 50 muestras pendientes y conserva las más nuevas en orden creciente de `seq`; los mensajes de control no se descartan aunque haya 1000 muestras; `publicar` no lanza ni espera con clientes rotos; resumen agregado (RF-14, RNF-03).
  - `test_servicio_publicacion.py` (con `PublicadorFalso` que guarda los mensajes y `ConexionFalsa` + `generador` de la 002): orden `prueba_iniciada` → muestras → `prueba_terminada` y nada después (RF-10); muestra procesada entre la confirmación y la reanudación de `iniciar()` se publica **después** de `prueba_iniciada`; prueba `fallida` (no responde / rechaza) sin mensajes; `completada`/`detenida`/`interrumpida` con contadores iguales a los del objeto `prueba`; `dispositivo` al conectar y al desconectar y orden `prueba_terminada` → `dispositivo` (RF-11); conversión forzada a fallar (monkeypatch) con 20 muestras → 20 válidas, prueba activa, nada publicado, contadores intactos y un solo aviso agregado (RF-06); PostgreSQL caído a mitad de prueba (`repo_cal.falla = True`) → se sigue publicando; calibración retirada a mitad → misma conversión (RF-02); PostgreSQL caído al iniciar → `503 postgres_no_disponible` y ningún mensaje (RF-02); capturas de calibración no publican (RF-16); muestras descartadas (inválida, duplicada, fuera de orden, sin prueba) no publican; `mensaje_estado()` con y sin prueba; sin publicador el servicio se comporta como antes (RNF-02: la suite existente no cambia); conversión + publicación de 600 muestras < 1 s.
  - `test_ws_stream.py` (`with TestClient(app)`): primer mensaje `estado` con `contrato "1.0"`; conexión a mitad de prueba: `estado` con la prueba y después muestras nuevas; dos y tres clientes reciben los mismos `seq` en orden; cerrar uno no afecta a los demás; el texto del cliente se ignora y la conexión sigue; un cliente que no lee mientras llegan 200 muestras no frena a otro y recibe `prueba_terminada` (RF-09, RF-13..RF-15).
  - Regresión: `python -m pytest -q` completo y `ruff check app tests`.
- **Frontend (`ng test`, vitest + jsdom; `npm run build`):** `stream.service.spec.ts` (URL http/https, decodificación de cada tipo, texto no JSON y `tipo` desconocido ignorados, `estado` con contrato `2.0` → `incompatible`, reconexión a los 2 s con temporizadores simulados, `cerrar()` cancela el reintento), `control.service.spec.ts` (URL y cuerpo de cada llamada con `HttpTestingController`), `errores.spec.ts` (traducción por código y por estado HTTP, 0/422), `series.spec.ts` (buffer 6 000 con 7 000 muestras, tramos con COP nulo y con hueco de `seq`, vistas, rango vertical, `aPixeles`), `medicion.page.spec.ts` (aviso de no diagnóstico, "DATOS SIMULADOS", botones habilitados/deshabilitados según estado, error 409 con mensaje e indicación, validación de duración, conservación de lo dibujado al terminar), y los specs existentes (`app.spec.ts`, `health.service.spec.ts`) sin cambios de comportamiento. El dibujo en canvas se comprueba a mano (RNF-04).
- **E2E (`python scripts/verificar_entorno.py`, Docker real, lo ejecuta el agente principal con la autorización existente):** las 68 filas actuales (con F33 enmendada) más S01..S09 = **77**. Detalle en §4.1.
- **Estáticas:** `ruff check --config backend/pyproject.toml scripts`, `python -m py_compile` de los scripts, `git diff --stat` sin cambios en `frontend/package.json`/`package-lock.json`, `requirements.txt`, `firmware/`, `backend/migrations/`.
- **Persona (no lo hace Claude):** abrir `http://localhost:4200` con el simulador y comprobar a ojo la fluidez del plotter con una prueba larga (RNF-04), la vista 1280×720 (RF-24) y, cuando exista la 004 y una calibración real, el flujo con la plataforma real.

### 4.1 Filas nuevas de `verificar_entorno.py` (grupo `grupo_stream`, todo SIMULADO)
Cliente de prueba = `websockets` a `ws://<backend>/ws/stream` (ya es dependencia de la verificación). Todo mensaje recibido se guarda para S09.
| Id | Gancho | Qué comprueba | Cubre |
|---|---|---|---|
| S01 | tras C03 | un cliente sin dispositivo recibe como primer mensaje `estado` con `contrato 1.0` y `dispositivo.conectado = false`; al conectarse el simulador recibe `dispositivo` conectado `simulado`; un texto enviado por el cliente se ignora y la conexión sigue | RF-09, RF-11, RF-15, RF-17 |
| S02 | tras C03 | sin calibración simulada vigente: tarar (`neto` disponible) y prueba de 3 s: `prueba_iniciada` con `conversion = sin_calibracion`, `calibracion = SIMULADO`; todas las muestras con peso y COP nulos, `crudo` de 4 enteros y `neto` de 4 valores; `prueba_terminada` `completada` | RF-03, RF-10, RF-12 |
| S07 | tras C03 | modo `rechaza_iniciar`: el cliente no recibe `prueba_iniciada`; modo `desconecta` a mitad: recibe `prueba_terminada` `interrumpida` y después `dispositivo` desconectado | RF-10, RF-11 |
| S03 | tras C12 | con la calibración SIMULADA vigente, cero reciente (tarar con `quitar_pesa`) y persona SIMULADA de 70 kg: prueba de 10 s con 2 clientes: orden `prueba_iniciada` → muestras → `prueba_terminada` `completada`; contadores iguales a REST; ambos clientes con los mismos `seq`; `conversion = calibrada`; peso dentro del 2 % de 70 kg y COP dentro de ±(15 + 8) mm de (10, −5) en todas las muestras; peso ≤ 3 y COP ≤ 1 decimales; `t_s` de la primera = 0 | RF-01, RF-07, RF-10, RF-12, RF-13, RF-17 |
| S04 | tras C12 | plataforma vacía (`quitar_pesa`): muestras con `carga_insuficiente`, COP nulo y peso numérico; `POST /pruebas/{id}/detener` a los 3 s → `prueba_terminada` `detenida` | RF-04, RF-10 |
| S05 | tras C12 | pesa SIMULADA desmesurada (p. ej. 3000 kg en el centro): al menos una muestra con `saturada = true` y celdas listadas | RF-05 |
| S06 | tras C12 | prueba de 10 s sin clientes (referencia) y prueba de 30 s con 3 clientes (uno conectado que **no lee**): 0 perdidas y 0 descartadas, frecuencia medida a ±0.1 Hz de la de referencia, `GET /estado` < 1 s durante la prueba, p95 de latencia (instante de envío del simulador a la recepción) ≤ 200 ms, el cliente que no lee recibe luego `prueba_terminada` y sus `seq` crecen | RF-13, RF-14, RNF-01, RNF-02 |
| S08 | tras C12 | durante una captura de la validación rápida (`A5:vacio_ant`) el cliente no recibe ninguna `muestra`; se abandona la validación | RF-16 |
| S09 | tras C12 | ningún texto recibido en todo el grupo contiene secretos (`contiene_secreto`) ni campos de identidad | RNF-06 |
Además: **F33 enmendada** (grupo flujo B): durante una prueba el cliente de `/ws/stream` recibe `estado` como primer mensaje y después al menos una `muestra`; sigue exigiendo 0 colecciones en MongoDB.
Duración estimada del grupo: ≈ 2 – 2.5 min (RNF-08 ≤ 3 min). Los conteos de pruebas, calibraciones y ceros al final los siguen comprobando `F37` y `C15` (las pruebas y ceros simulados nuevos los borra `L`).

## 5. Riesgos y mitigaciones
- **R1 — Carrera confirmación/primeras muestras** (muestra procesada antes de que `iniciar()` reanude): mitigada con la lista de muestras retenidas y un test dedicado.
- **R2 — Cliente lento invisible en el E2E:** los búferes del kernel y de la librería cliente pueden absorber 30 s de muestras (≈ 100 KB) y el backend no vería cola llena. El E2E solo exige lo observable (sin pérdidas ni descartes del dispositivo, `prueba_terminada` entregado, `seq` crecientes); el límite de 50 se prueba a fondo en `pytest` (`Difusor` y servicio).
- **R3 — Mezcla de bucles en los tests:** `TestClient` ejecuta el WebSocket en otro bucle; el `Difusor` crea sus `asyncio.Event` en el bucle del manejador (al registrar) y `publicar` se llama desde ese mismo bucle (el que procesa el WebSocket del dispositivo). Las pruebas directas usan `asyncio.run`. Si apareciera una llamada desde otro hilo, usar `loop.call_soon_threadsafe` (hoy no ocurre).
- **R4 — Modelo ausente en la ficha de una vigente** (solo las vigentes sembradas a mano en tests): la prueba se convierte como `sin_calibracion` con un aviso. En producción toda `aceptada` trae modelo.
- **R5 — Reloj de `t_ms`:** `t_s` se calcula del `t_ms` del dispositivo; si el dispositivo se reinicia a mitad (el contrato no lo permite sin nueva prueba) saldría negativo. Se acepta el valor tal cual; el frontend corta la línea si `t_s` retrocede (hueco por `seq`).
- **R6 — jsdom no tiene Canvas 2D:** `getContext` devuelve `null`/avisa. El dibujo se aísla en `dibujo.ts` y los componentes toleran contexto nulo; la lógica se prueba sin canvas. El aspecto lo valida la persona (RNF-04).
- **R7 — Disco C justo:** sin imágenes ni dependencias nuevas (`package.json` sin cambios; `node_modules` del frontend ya existe).
- **R8 — Integración con la 004 (`verificar_entorno.py`):** ambos planes pueden tocar `scripts/verificar_entorno.py` (import de grupos, `_ejecutar_grupos`, `--solo`, docstring). **Punto de integración:** esta feature solo cambia la línea de import del grupo (`grupo_stream`) y la llamada `grupo_calibracion.ejecutar(tabla, ganchos={...})` dentro de `_ejecutar_grupos`; no añade opción `--solo` nueva ni toca `_preparar`, `_limpiar` ni las comprobaciones finales. Si la 004 añade un grupo/opción, deben aplicarse en orden (quien implemente después reaplica su parche sobre el archivo ya modificado). Tampoco se toca `scripts/puente_usb.py` ni nada de la 004; el simulador solo gana un parámetro opcional (`registrar_envios`) que no cambia su comportamiento por defecto.
- **R9 — Tiempo del E2E:** ≈ 2.5 min extra sobre los ≈ 10 de la 003: sigue dentro del límite de 20 min con calibración. `--solo calibracion` ejecuta también estas filas; `--solo infra|flujo` no.
- **R10 — Bloqueo del bucle por serialización:** `json.dumps` de ≈ 350 bytes por muestra (una vez, no por cliente) ≈ 10 µs; sin riesgo a 10 Hz.
- **R11 — Sin persistencia (principio IV parcial):** las pruebas con el dispositivo real no quedan guardadas hasta la spec de persistencia de series. La pantalla lo indica con un aviso discreto ("las series todavía no se guardan"); no usar para recoger datos de investigación.

## 6. Decisiones propuestas (para `docs/contexto/decisiones.md`; las revisa la persona a posteriori, D-011)
**D-012 — Decisiones técnicas del plan de la spec 005 (cop-plotter)  (propuesta):**
1. **Publicación síncrona sin tareas:** la conversión y el encolado se hacen en `procesar_mensaje` (microsegundos, sin `await`); cada cliente tiene su cola y su tarea de envío. Alternativa descartada: una cola/tarea intermedia entre la adquisición y el stream (más piezas sin necesidad a 10 Hz).
2. **Cola por cliente de 50 mensajes `muestra`** con descarte de la más antigua; control sin límite (son pocos). Los mensajes se serializan una sola vez.
3. **Muestras retenidas hasta el anuncio de la prueba** para garantizar el orden `prueba_iniciada` → `muestra`.
4. **Modelo y cero cargados una vez al iniciar** (amplía `contexto()` con `vigente.modelo`); un modelo ausente degrada a `sin_calibracion`, nunca a un valor inventado.
5. **Nombres del contrato ws-stream v1.0** (`t_s`, `cop_x_mm`, `cop_y_mm`, `cop_estado`, `conversion`, `crudo`, `neto`, `celdas_saturadas`) y `estado` como primer mensaje; sin historial al conectar.
6. **Frontend sin dependencias nuevas:** canvas propio, `signals` para el estado, `ConfigService` compartido; se elimina `RealtimeService` y `environment.wsUrl`.
7. **Verificación:** grupo `stream` con 9 filas (`S01..S09`) ejecutado con ganchos dentro de `grupo_calibracion` (necesita la calibración SIMULADA vigente); F33 enmendada.
