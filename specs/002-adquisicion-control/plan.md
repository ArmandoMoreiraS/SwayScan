# Plan 002 — Adquisición y control de pruebas (ESP32 ↔ backend, simulador y verificación automática)

- **Spec:** [spec.md](spec.md)
- **Fecha:** 2026-12-12

## 1. Enfoque
- **Canal del dispositivo:** WebSocket `ws://<backend>/ws/dispositivo` con mensajes JSON de texto, todos con campo `tipo`
  (contrato `docs/contratos/esp32-backend-v1.md`, v1.0). El dispositivo abre la conexión y envía `presentacion`; después solo
  habla durante una prueba (`muestra`) o para contestar comandos (`respuesta`). El backend envía `iniciar`/`detener`/`tarar`.
- **Un único servicio de dominio** `ServicioPruebas` (`backend/app/acquisition/servicio.py`) guarda en memoria el dispositivo
  conectado y la prueba activa (una sola, bandera `_ocupado` activada antes de cualquier `await`: así, con dos peticiones
  simultáneas exactamente una gana). No usa colas ni brokers. Es **lógica pura + `asyncio`**: el acceso a PostgreSQL entra por un
  `RepoPruebas` inyectado y la conexión por un `ConexionDispositivo` inyectado, de modo que `pytest` lo prueba sin Docker.
- **Lógica pura** separada en `app/domain/`: validación de mensajes (`mensajes_dispositivo.py`) y seguimiento/conteo de una prueba
  (`prueba.py`: secuencia, perdidas, duplicadas, fuera de orden, frecuencia medida con la hora de recepción).
- **Temporizador:** al aceptar `iniciar` se crea una `asyncio.Task` que duerme `duracion_s` y cierra la prueba como `completada`.
  Cerrar = dejar `_activa = None` **primero** (así las muestras en vuelo se descartan, RNF-03), luego enviar `detener`
  (espera ≤ 2 s; si falla, se cierra igual) y luego cerrar el registro en PostgreSQL (si falla, se informa y el reinicio lo
  cerrará como `interrumpida`).
- **PostgreSQL:** `psycopg 3` síncrono, una conexión por operación (`connect_timeout=2`) ejecutada con `asyncio.to_thread`, igual que
  la 001 (D-007). Sin ORM. Una sola tabla `pruebas`.
- **Migraciones:** archivos SQL planos numerados en `backend/migrations/` + un ejecutor mínimo propio
  (`python -m app.infra.migraciones`) con tabla `schema_migraciones`, bloqueo consultivo y una transacción por migración.
  En compose corre como servicio de un solo uso `migraciones` (misma imagen del backend) y el backend depende de
  `service_completed_successfully`: si una migración falla, el backend no arranca.
- **Simulador:** `scripts/simulador_esp32.py` (fuera de `backend/`, así que no está en la imagen). Usa `websockets` (ya en
  `requirements.txt` por `uvicorn[standard]`). Se ejecuta desde el host o como servicio de compose con `profiles: ["simulador"]`
  reutilizando la **misma imagen** del backend (sin imágenes nuevas) y montando `./scripts`.
- **Verificación E2E:** `python scripts/verificar_entorno.py` (stdlib + `websockets` del venv). Importa el simulador y lo
  ejecuta en proceso para cada escenario; usa `docker compose` por `subprocess`, REST por `urllib` y SQL por
  `docker compose exec -T postgres psql` (las credenciales las toma el contenedor de sus propias variables: el script nunca las
  imprime). Lee `.env` solo en memoria para buscar secretos en logs.
- **Detección de desconexión ≤ 5 s (RNF-05):** uvicorn con `--ws-ping-interval 2 --ws-ping-timeout 2` (en el `CMD` del Dockerfile).
  Un cierre brusco se detecta al instante; una caída silenciosa en ≤ 4 s por ping.
- **Sin dependencias nuevas** (RNF-12): todo es stdlib + paquetes ya fijados en `requirements.txt`.
- **No se tocan** `firmware/`, `frontend/`, `/health` ni `/ws/stream`.

## 2. Componentes afectados
| Capa | Archivo / módulo | Cambio |
|---|---|---|
| docs | `docs/contratos/esp32-backend-v1.md` | crear (contrato v1.0) |
| docs | `docs/contratos/rest-v1.md` | modificar: v1.1 (recursos nuevos + entrada en "Cambios") |
| backend | `backend/migrations/0001_pruebas.sql` | crear |
| backend | `backend/app/infra/migraciones.py` | crear (ejecutor; `python -m app.infra.migraciones`) |
| backend | `backend/app/infra/pruebas_repo.py` | crear (`RepoPostgres`) |
| backend | `backend/app/domain/errores.py` | crear (`ErrorDominio`) |
| backend | `backend/app/domain/mensajes_dispositivo.py` | crear (validación/parseo del contrato) |
| backend | `backend/app/domain/prueba.py` | crear (`Contadores`, `SeguimientoPrueba`, `EstadoPrueba`) |
| backend | `backend/app/acquisition/servicio.py` | crear (`ServicioPruebas`) |
| backend | `backend/app/api/pruebas.py` | crear (REST: iniciar, detener, tarar, estado) |
| backend | `backend/app/ws/dispositivo.py` | crear (WS del dispositivo) |
| backend | `backend/app/main.py` | modificar: routers, handler de `ErrorDominio`, `lifespan` |
| backend | `backend/Dockerfile` | modificar: flags de ping del WS en el `CMD` |
| backend | `backend/tests/falsos.py`, `conftest.py` | crear / modificar (repo en memoria, conexión falsa, fixture autouse) |
| backend | `backend/tests/test_mensajes_dispositivo.py`, `test_prueba.py`, `test_servicio_*.py`, `test_migraciones.py`, `test_api_pruebas.py`, `test_ws_dispositivo.py` | crear |
| raíz | `docker-compose.yml` | modificar: ancla `x-backend`, servicios `migraciones` y `simulador` (perfil), dependencia del backend |
| scripts | `scripts/simulador_esp32.py` | crear |
| scripts | `scripts/verificar_entorno.py`, `scripts/verificacion/{__init__,nucleo,grupo_infra,grupo_flujo_a,grupo_flujo_b,grupo_flujo_c}.py` | crear |
| raíz | `README.md` | modificar: secciones simulador, verificación y migraciones |
| firmware / frontend | — | no se tocan |

## 3. Contratos

### 3.1 ESP32 ↔ backend v1.0 (WebSocket `/ws/dispositivo`, JSON en tramas de texto)
Versión del contrato: cadena `"MAYOR.MENOR"` (`"1.0"`). Compatible si MAYOR == 1. Cambios menores = campos opcionales nuevos
(el receptor ignora campos desconocidos); cambio mayor = rompe. Todo mensaje es un objeto con `"tipo"` (string).

**Dispositivo → backend**
```json
{"tipo":"presentacion","contrato":"1.0","firmware":"simulador-0.1","origen":"simulado","calibracion":"SIMULADO"}
{"tipo":"muestra","prueba_id":"0b7e...-uuid","seq":0,"t_ms":1234,
 "celdas_kg":{"C1":10.012,"C2":9.987,"C3":10.031,"C4":10.004},"origen":"simulado"}
{"tipo":"respuesta","id":"c1","resultado":"aceptado"}
{"tipo":"respuesta","id":"c2","resultado":"rechazado","motivo":"texto libre"}
{"tipo":"respuesta","id":"c3","resultado":"terminado"}
```
- `presentacion` (obligatoria, primer mensaje, ≤ 5 s tras conectar): `contrato` str `"N.M"`; `firmware` str no vacío; `origen`
  `"real"|"simulado"`; `calibracion` str no vacío (identificador; los factores NO viajan; el simulador envía `"SIMULADO"`).
- `muestra`: `prueba_id` UUID (el recibido en `iniciar`); `seq` int ≥ 0, **empieza en 0** en cada prueba y sube de 1 en 1;
  `t_ms` int ≥ 0 (reloj del dispositivo, se reinicia con él; **no** es la hora de recepción); `celdas_kg` objeto con **exactamente**
  las claves `C1..C4` (montaje `C3 C2 / C4 C1`), floats finitos en kg con 3 decimales (sin validar rango); `origen` igual al de la
  presentación. **Sin campo `total`.**
- `respuesta`: `id` = el del comando; `resultado`: para `iniciar`/`detener` `aceptado|rechazado`; para `tarar` `terminado|rechazado`
  (se envía **al terminar** la tara); `motivo` str opcional. Cualquier otro resultado se trata como `rechazado`.
- El dispositivo arranca **sin prueba** en cada conexión y solo envía `muestra` entre un `iniciar` aceptado y su `detener`.

**Backend → dispositivo**
```json
{"tipo":"iniciar","id":"c1","prueba_id":"<uuid>"}
{"tipo":"detener","id":"c2","prueba_id":"<uuid>"}
{"tipo":"tarar","id":"c3"}
```
- `id`: `"c<n>"`, único en la conexión. Espera de confirmación: `iniciar`/`detener` 2 s, `tarar` 5 s; si vence, comando fallido.
- Cierre de conexión por el backend (código WebSocket + motivo en la trama de cierre):
  `4001 version_contrato_incompatible`, `4002 dispositivo_ya_conectado`, `4003 presentacion_invalida` (incluye no presentarse en 5 s).
- Mensaje de `tipo` desconocido, JSON inválido o muestra mal formada: se ignora y se cuenta como inválida (no cierra la conexión).
- Reglas del backend sobre `muestra` (RF-17..RF-20): sin prueba activa, o `prueba_id` distinto del activo → `descartadas_sin_prueba += 1`.
  Con prueba activa: estructura inválida → `invalidas`; `seq` igual al último aceptado → `duplicadas`; menor → `fuera_de_orden`
  (ambas se descartan); mayor que `último+1` → `perdidas += seq - último - 1` y se acepta (la primera con `seq = k > 0` suma `k`
  perdidas). Una muestra tardía descartada no resta de `perdidas`. Frecuencia medida = `(validas-1) / (t_rec_última_válida - t_rec_primera_válida)`
  con la hora de recepción del backend (reloj monotónico); `null` con < 2 válidas. Las muestras no se guardan ni se reenvían.

### 3.2 REST v1.1 (aditivo; `GET /health` idéntico a v1.0; públicos mientras rija D-006)
Fechas: ISO 8601 UTC. Objeto **prueba**:
```json
{"id":"<uuid>","condicion":1,"duracion_s":30.0,"estado":"activa","inicio":"2026-12-12T10:00:00.123456+00:00","fin":null,
 "origen":"simulado","calibracion":"SIMULADO","firmware":"simulador-0.1","contrato_dispositivo":"1.0",
 "contadores":{"recibidas":0,"validas":0,"descartadas":0,"invalidas":0,"fuera_de_orden":0,"duplicadas":0,"perdidas":0,"frecuencia_hz":null}}
```
(`estado`: `activa|completada|detenida|interrumpida|fallida`; `descartadas = invalidas + fuera_de_orden + duplicadas`; `frecuencia_hz` con 2 decimales.)

| Recurso | Cuerpo / éxito | Errores |
|---|---|---|
| `POST /pruebas` body `{"condicion":1..4,"duracion_s":>0}` (ambos obligatorios; tipos estrictos: int y número finito) | `201 {"prueba":{…estado activa…}}` | `422` (validación estándar de FastAPI `{"detail":[…]}`); `409 dispositivo_no_conectado`; `409 prueba_activa` (con `prueba_id`); `409 operacion_en_curso`; `503 postgres_no_disponible`; `502 dispositivo_rechazo` y `504 dispositivo_sin_respuesta` (ambos con `prueba_id` del registro `fallida`) |
| `POST /pruebas/{id}/detener` (`id` UUID) | `200 {"prueba":{…estado detenida, fin…},"advertencias":[]}`; `advertencias` puede contener `dispositivo_sin_confirmar_detener` y/o `registro_no_cerrado` | `409 prueba_no_activa` (no hay prueba activa o el id no es el activo); `422` si el id no es UUID |
| `POST /dispositivo/tarar` (sin cuerpo) | `200 {"resultado":"terminado","ultima_tara":"<iso>"}` | `409 dispositivo_no_conectado`; `409 prueba_activa`; `409 operacion_en_curso`; `502 dispositivo_rechazo`; `504 dispositivo_sin_respuesta` |
| `GET /estado` | `200` (abajo) | — |

Error de dominio (todos salvo `422`): `{"error":{"codigo":"prueba_activa","mensaje":"texto en español","prueba_id":"<uuid>"}}` (`prueba_id` solo cuando aplica).
`GET /estado`:
```json
{"dispositivo":{"conectado":true,"firmware":"simulador-0.1","origen":"simulado","calibracion":"SIMULADO","contrato":"1.0",
                "conectado_desde":"<iso>","ultima_tara":null},
 "prueba_activa":null,
 "descartadas_sin_prueba":0}
```
Sin dispositivo: `{"conectado":false,"firmware":null,"origen":null,"calibracion":null,"contrato":null,"conectado_desde":null,"ultima_tara":null}`
(`ultima_tara` se conserva mientras el backend viva). `prueba_activa` = objeto **prueba** con contadores en vivo, o `null`.

### 3.3 PostgreSQL — `backend/migrations/0001_pruebas.sql`
```sql
CREATE TABLE pruebas (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  condicion smallint NOT NULL CHECK (condicion BETWEEN 1 AND 4),
  duracion_s double precision NOT NULL CHECK (duracion_s > 0),
  estado text NOT NULL DEFAULT 'activa' CHECK (estado IN ('activa','completada','detenida','interrumpida','fallida')),
  inicio_en timestamptz NOT NULL DEFAULT now(),
  fin_en timestamptz,
  calibracion text NOT NULL,
  firmware_version text NOT NULL,
  contrato_dispositivo text NOT NULL,
  origen text NOT NULL CHECK (origen IN ('real','simulado')),
  recibidas integer NOT NULL DEFAULT 0, validas integer NOT NULL DEFAULT 0, invalidas integer NOT NULL DEFAULT 0,
  fuera_de_orden integer NOT NULL DEFAULT 0, duplicadas integer NOT NULL DEFAULT 0, perdidas integer NOT NULL DEFAULT 0,
  frecuencia_hz double precision
);
CREATE INDEX pruebas_estado_idx ON pruebas (estado);
```
Tabla de control (la crea el ejecutor, no una migración): `schema_migraciones(version text PRIMARY KEY, aplicada_en timestamptz NOT NULL DEFAULT now())`.
Convención: `backend/migrations/NNNN_nombre.sql` (4 dígitos, minúsculas y `_`), orden por nombre, **inmutables una vez aplicadas**; cambios = migración nueva.
`gen_random_uuid()` es nativa en PostgreSQL 16 (sin extensiones).

### 3.4 Firmas internas
```python
# app/domain/errores.py
class ErrorDominio(Exception):
    def __init__(self, codigo: str, mensaje: str, status: int, prueba_id: str | None = None): ...

# app/domain/mensajes_dispositivo.py  (todo puro)
CONTRATO_VERSION = "1.0"; CELDAS = ("C1", "C2", "C3", "C4")
@dataclass(frozen=True) class Presentacion: contrato: str; firmware: str; origen: str; calibracion: str
@dataclass(frozen=True) class MuestraDisp: prueba_id: str; seq: int; t_ms: int; celdas_kg: dict[str, float]
@dataclass(frozen=True) class Respuesta: id: str; resultado: str; motivo: str | None
def decodificar(texto: str) -> dict | None                          # JSON objeto con "tipo" str, si no None
def contrato_compatible(version: str) -> bool                       # MAYOR == 1; formato inválido -> False
def parsear_presentacion(msg: dict) -> Presentacion | str           # str = motivo
def validar_muestra(msg: dict, origen_declarado: str) -> MuestraDisp | str
def parsear_respuesta(msg: dict) -> Respuesta | str
def comando(tipo: str, id: str, prueba_id: str | None = None) -> dict

# app/domain/prueba.py
class EstadoPrueba(StrEnum): ACTIVA="activa"; COMPLETADA="completada"; DETENIDA="detenida"; INTERRUMPIDA="interrumpida"; FALLIDA="fallida"
@dataclass class Contadores:  # recibidas, validas, invalidas, fuera_de_orden, duplicadas, perdidas (int=0)
    @property descartadas -> int
    def a_dict(self, frecuencia_hz: float | None) -> dict           # claves del objeto "contadores" de §3.2
class SeguimientoPrueba:
    def __init__(self, id: str, condicion: int, duracion_s: float, inicio: datetime, origen: str,
                 calibracion: str, firmware: str, contrato: str): ...
    contadores: Contadores
    def registrar_valida(self, seq: int, t_recepcion: float) -> str  # "valida"|"duplicada"|"fuera_de_orden"; actualiza contadores
    def registrar_invalida(self) -> None
    def frecuencia_hz(self) -> float | None
    def a_dict(self, estado: EstadoPrueba, fin: datetime | None) -> dict   # objeto "prueba" de §3.2

# app/acquisition/servicio.py
TIMEOUT_INICIAR_S = TIMEOUT_DETENER_S = 2.0; TIMEOUT_TARA_S = 5.0
class ConexionDispositivo(Protocol):
    async def enviar_json(self, msg: dict) -> None
    async def cerrar(self, codigo: int, motivo: str) -> None
class RepoPruebas(Protocol):   # síncrono; el servicio lo llama con asyncio.to_thread
    def crear(self, condicion: int, duracion_s: float, origen: str, calibracion: str, firmware: str,
              contrato: str) -> tuple[str, datetime]               # (uuid, inicio_en)
    def cerrar(self, prueba_id: str, estado: str, fin: datetime, contadores: Contadores,
               frecuencia_hz: float | None) -> None
    def cerrar_huerfanas(self) -> int                               # activas -> interrumpida; devuelve cuántas
class ServicioPruebas:
    def __init__(self, repo: RepoPruebas, reloj=time.monotonic, ahora=lambda: datetime.now(timezone.utc)): ...
    def registrar_dispositivo(self, conn, p: Presentacion) -> str | None   # None = aceptado; o "dispositivo_ya_conectado" / "version_contrato_incompatible"
    async def dispositivo_desconectado(self, conn) -> None                  # prueba activa -> interrumpida
    def procesar_mensaje(self, texto: str) -> None                          # SÍNCRONO, sin awaits: muestras y respuestas
    async def iniciar(self, condicion: int, duracion_s: float) -> dict      # {"prueba": ...}
    async def detener(self, prueba_id: str) -> dict                         # {"prueba": ..., "advertencias": [...]}
    async def tarar(self) -> dict                                           # {"resultado":"terminado","ultima_tara": iso}
    def estado(self) -> dict                                                # §3.2 GET /estado
    async def arrancar(self) -> None                                        # repo.cerrar_huerfanas() vía to_thread; errores -> log
    def resumen_descartes(self) -> str | None                               # texto agregado desde la última llamada; None si no hubo
# app/infra/pruebas_repo.py : class RepoPostgres(RepoPruebas) con __init__(self, s: Settings)
# app/infra/migraciones.py  : def listar(directorio: Path) -> list[tuple[str, Path]]; def pendientes(todas, aplicadas: set[str]) -> list;
#                             def aplicar(s: Settings, directorio: Path = MIGRACIONES_DIR) -> list[str]; def main() -> int
```
Reglas del servicio: no crea objetos `asyncio` en `__init__` (los tests lo construyen fuera del bucle); crea el `Future` del comando y lo
guarda en `_pendientes[id]` **antes** de llamar a `conn.enviar_json`; la prueba se registra en memoria **antes** de enviar `iniciar`.
Errores: `ErrorDominio(codigo, mensaje, status, prueba_id=None)` con los códigos/estados de §3.2. Un fallo de PostgreSQL en `crear` →
`ErrorDominio("postgres_no_disponible", …, 503)` (`except Exception  # noqa: BLE001`).

### 3.5 Docker Compose
```yaml
x-backend: &backend           # ancla: misma imagen para backend, migraciones y simulador
  build: ./backend
  image: swayscan-backend:dev
services:
  migraciones:
    <<: *backend
    command: ["python", "-m", "app.infra.migraciones"]
    environment: {POSTGRES_HOST: postgres, POSTGRES_PORT: 5432, POSTGRES_USER/PASSWORD/DB: ${…:?…}, MONGO_*: (las seis obligatorias de Settings)}
    volumes: ["./backend:/app"]
    depends_on: {postgres: {condition: service_healthy}}
    restart: "no"
  backend:
    <<: *backend    # (+ lo existente) ; depends_on añade: migraciones: {condition: service_completed_successfully}
  simulador:
    <<: *backend
    profiles: ["simulador"]
    command: ["python", "/scripts/simulador_esp32.py", "--url", "ws://backend:8000/ws/dispositivo"]
    volumes: ["./scripts:/scripts:ro"]
    depends_on: [backend]
    restart: "no"
```
`Settings` exige las seis variables de BD aunque la migración solo use Postgres: `migraciones` recibe las mismas variables que `backend`.

### 3.6 Simulador (CLI y API)
`python scripts/simulador_esp32.py --url ws://127.0.0.1:8000/ws/dispositivo [--modo normal] [--hz 10] [--version-contrato 1.0] [--cantidad 20] [--desconecta-tras 10]`
Modos (`MODOS`): `normal`, `sin_presentacion`, `version_incompatible` (declara `"2.0"`), `sin_prueba` (tras presentarse envía `--cantidad` muestras con
`prueba_id` nulo `00000000-0000-0000-0000-000000000000` y luego se queda inactivo), `invalidas` (en prueba, 1 de cada 3 muestras mal formada rotando 4 tipos:
falta `celdas_kg`, valor `"abc"`, valor `NaN`, 3 celdas), `salta_seq` (en `seq`=5 salta 3 números), `duplica` (cada 5 muestras reenvía la última),
`desordena` (cada 10 envía `n+1` antes que `n`), `desconecta` (a las `--desconecta-tras` muestras corta el transporte sin cierre limpio), `rechaza_iniciar`,
`no_responde` (ignora todos los comandos y no envía muestras). `--hz` cambia la frecuencia de emisión.
```python
class Simulador:
    def __init__(self, url: str, modo: str = "normal", hz: float = 10.0, cantidad: int = 20, desconecta_tras: int = 10): ...
    presentado: asyncio.Event      # se activa al enviar la presentación
    terminado: asyncio.Event       # se activa al cerrarse la conexión
    cierre: tuple[int | None, str] | None   # (código, motivo) si el backend cerró
    comandos: list[dict]           # comandos recibidos (con "recibido_en": time.monotonic())
    enviadas: dict[str, int]       # contadores: validas, invalidas, saltadas, duplicadas, fuera_de_orden, sin_prueba
    async def ejecutar(self) -> None
```
Señal SIMULADA: `celdas_kg[Ci] = round(10.0 + 0.5*sin(2π·0.3·t + fase_i), 3)` (fases distintas); se documenta en el archivo y README como **SIMULADA**, no representativa.
Cadencia con planificación absoluta (`proximo += 1/hz`) para no acumular deriva. `tarar`: espera 0.5 s y responde `terminado`.

## 4. Estrategia de pruebas
- **Unitarias (pytest, sin Docker ni hardware; RNF-11)**, escritas antes de la implementación:
  - `test_mensajes_dispositivo.py`: presentación válida/inválida, `contrato_compatible`, muestra válida, campos ausentes, no numéricos, NaN/inf, bool, 3 o 5 celdas,
    claves distintas, origen distinto, `prueba_id` no UUID, valores negativos válidos, respuesta.
  - `test_prueba.py`: `SeguimientoPrueba` (secuencia ok, primera con seq>0, salto, duplicada, fuera de orden, inválida, frecuencia con tiempos controlados).
  - `test_servicio_dispositivo.py`: registrar/duplicado/versión/desconexión, descarte sin prueba, UUID distinto, mensaje desconocido, resumen agregado.
  - `test_servicio_pruebas.py`: iniciar ok, sin dispositivo, PG caída (sin comando), conflicto, concurrencia (`asyncio.gather` de dos `iniciar`), rechazo y no respuesta →
    `fallida`, detener, detener sin prueba/otro id, completada por temporizador (duración 0.2 s), desconexión → `interrumpida`, tarar (ok/con prueba/sin dispositivo/sin respuesta),
    PG caída durante la prueba (sigue contando) y al cerrar (`registro_no_cerrado`), `arrancar()` cierra huérfanas. Usan `asyncio.run(...)` (sin plugins nuevos) y relojes/timeouts reducidos con `monkeypatch`.
  - `test_migraciones.py`: `listar` ordena y rechaza nombres inválidos; `pendientes`.
  - `test_api_pruebas.py` y `test_ws_dispositivo.py`: `with TestClient(app)` con `app.state.servicio` = `ServicioPruebas(RepoMemoria())`; códigos y cuerpos de §3.2; handshake WS, cierres 4001/4002/4003.
- **Integración / E2E (`scripts/verificar_entorno.py`, Docker real):** las comprobaciones `I01..I12` (T16 de la 001) y `F01..F37` de §4.1.
- **Estáticas:** `python -m pytest -q`, `ruff check backend/app backend/tests` y `ruff check --config backend/pyproject.toml scripts`, `python -m py_compile` de los scripts, `yaml.safe_load` de compose.
  **Los agentes no ejecutan `docker compose config` sin `-q`** (imprime los secretos interpolados).
- **Hardware:** nada que probar (el firmware no cambia).

### 4.1 Comprobaciones de `verificar_entorno.py` (cada una = una fila PASA/FALLA con su requisito)
| Id | Qué comprueba | Cubre |
|---|---|---|
| I01 | `docker compose config -q` sin error | RF-02 (001) |
| I02 | Con un `--env-file` temporal sin `POSTGRES_PASSWORD`, compose falla nombrando la variable y sin valores secretos | RF-04 (001) |
| I03 | `down` (sin `-v`) + `up -d` con dato de prueba en PG y Mongo: salud `ok` ≤ 120 s, datos persisten, migraciones no reaplicadas (`aplicada_en` máx. igual), dato borrado después | RNF-01/RF-11/RF-12 (001), RF-28, RNF-10 |
| I04 | `GET /health` < 1 s (máximo de 3 medidas) | RNF-02 (001) |
| I05 | postgres y mongo sin puertos publicados (`docker compose ps --format json`) | RF-05 (001) |
| I06 | backend y frontend publicados solo en `127.0.0.1` | RNF-08 (001) |
| I07 | `stop postgres` → ≤ 3 s `degradado`/`postgres no_disponible`; `start` → vuelve a `ok` sin reiniciar el backend (mismo `StartedAt`) | RF-07/08, RNF-03 (001) |
| I08 | ídem con `mongo` | RF-07/08, RNF-03 (001) |
| I09 | ambas bases caídas: respuesta ≤ 3 s, ambas `no_disponible`; se recuperan | RNF-03 (001) |
| I10 | frontend sirve HTML (`<app-root`) | RF-09 (001) |
| I11 | sin los valores de `POSTGRES_PASSWORD`/`MONGO_PASSWORD` en logs (`docker compose logs`) ni en `/health`: informa solo "no encontrado" | RNF-06 (001), RNF-07 |
| I12 | backend sin Serial: salud `ok` y logs sin `SerialException` | RF-14 (001) |
| F01 | tablas `pruebas` y `schema_migraciones` existen | RF-28 |
| F02 | migración rota (`docker compose run --rm --no-deps -v <tmp>:/app/migrations migraciones` con la 0001 + una `0099_rota.sql` temporal): código ≠ 0, el log nombra `0099_rota` y no se aplica nada | RF-28 |
| F03 | sin dispositivo: `GET /estado` dispositivo no conectado y sin prueba | RF-14 |
| F04 | `POST /pruebas` sin dispositivo → 409 `dispositivo_no_conectado`, nº de registros igual | RF-10 |
| F05 | conexión sin presentación: no aparece conectado | RF-02 |
| F06 | versión `2.0`: cierre 4001 con motivo y estado sin dispositivo | RF-03 |
| F07 | presentación: estado muestra firmware, origen `simulado`, calibración `SIMULADO` | RF-02, RF-29, RF-30 |
| F08 | validación de iniciar (sin condición, condición 0/5/"a", sin duración, 0, -1, "x"): 422 y 0 registros nuevos | RF-08 |
| F09 | iniciar válido: 201, UUID, tiempo < 1 s, comando `iniciar` con el mismo UUID recibido ≤ 500 ms, registro en PG (condición, duración, `activa`, `SIMULADO`, `simulado`, firmware) | RF-05, RF-08, RF-26, RF-27, RNF-02, RNF-03 |
| F10 | segundo iniciar → 409 `prueba_activa` con el id; nº de registros igual | RF-09 |
| F11 | `tarar` con prueba activa → 409 y el simulador no recibe `tarar` | RF-15 |
| F12 | prueba de 10 s con `normal`: frecuencia medida 9.5–10.5 Hz, contadores crecientes en consultas sucesivas, `/health` y `/estado` < 1 s durante la prueba | RF-14, RF-19, RF-20, RNF-01, RNF-06 |
| F13 | `detener` antes de tiempo: 200 `detenida`, simulador recibe `detener`, 0 muestras contadas tras la respuesta, estado sin prueba, registro `detenida` con `fin_en` y contadores = resumen REST | RF-12, RF-26, RNF-03 |
| F14 | `detener` sin prueba activa → 409 `prueba_no_activa` | RF-12 |
| F15 | duración 3 s: tras ~3.5 s sin llamar a detener → `completada`, simulador recibe `detener` | RF-13 |
| F16 | `tarar` sin prueba → 200 `terminado`, `ultima_tara` en el estado, simulador recibió `tarar` | RF-15 |
| F17 | `detener` y `estado`: las respuestas REST llevan origen `simulado` | RF-27 |
| F18 | sin prueba durante 5 s con `normal`: 0 muestras recibidas y `descartadas_sin_prueba` sin cambio | RF-07 |
| F19 | modo `sin_prueba` (20 muestras): `descartadas_sin_prueba` +20, 0 registros nuevos, el log del backend no tiene 20 líneas de descarte | RF-17, RNF-08 |
| F20 | modo `invalidas`: `invalidas` = enviadas inválidas, `validas` = enviadas válidas, conexión abierta | RF-18 |
| F21 | modo `salta_seq`: `perdidas` = 3 | RF-19 |
| F22 | modo `duplica`: `duplicadas` = reenviadas y no cuentan como válidas | RF-19 |
| F23 | modo `desordena`: `fuera_de_orden` = inyectadas | RF-19 |
| F24 | modo `rechaza_iniciar`: 502 `dispositivo_rechazo` con `prueba_id`, registro `fallida`, estado sin prueba | RF-11 |
| F25 | modo `no_responde`: `iniciar` → 504 en ≤ 2.5 s con registro `fallida`; `tarar` → 504 en ≤ 5.5 s | RF-06, RF-11, RNF-04 |
| F26 | dos `POST /pruebas` simultáneos: exactamente un 201 y un 409; 1 registro nuevo | RF-09 |
| F27 | segunda conexión: cierre 4002 con motivo; primer simulador sigue conectado y su prueba intacta | RF-25 |
| F28 | PostgreSQL detenida: iniciar → 503 y el simulador no recibe comando | RF-11 |
| F29 | PostgreSQL detenida durante una prueba: los contadores siguen creciendo; se arranca PG y se detiene la prueba | RF-22 |
| F30 | modo `desconecta`: ≤ 5 s estado sin dispositivo y sin prueba; registro `interrumpida`; el simulador reconectado (`normal`) no envía muestras | RF-23, RF-07, RNF-05 |
| F31 | `docker compose restart backend` con prueba activa: registro `interrumpida`, estado sin prueba | RF-24 |
| F32 | servicio opcional: `up -d` normal no lo arranca; `--profile simulador up -d simulador` se conecta y `estado` lo muestra `simulado`; `docker compose pause simulador` → ≤ 5 s sin dispositivo (caída silenciosa); luego se detiene y elimina | RF-32, RNF-05 |
| F33 | sin series en MongoDB (0 colecciones en la base) y `/ws/stream` no recibe muestras durante una prueba | RF-21 |
| F34 | `/estado` a lo largo de las comprobaciones nunca incluye secretos; tipo desconocido ignorado sin cerrar | RNF-07 |
| F35 | comando con id: los comandos recibidos por el simulador llevan `tipo`, `id` y (iniciar/detener) `prueba_id` | RF-05 |
| F36 | `git status --porcelain` y hash de `.env` iguales antes/después; la salida no contiene secretos | RF-36, RNF-07 |
| F37 | al final: salud `ok`, nº de registros = inicial, registros previos intactos, simulador opcional detenido | RF-37 |
| T | duración total ≤ 10 min | RNF-09 |

**Requieren a la persona:** autorizar `python scripts/verificar_entorno.py` en los permisos de Claude; ejecutar la verificación (o dejar que Claude lo haga);
volumen vacío (RF-28: `docker compose down -v` borra datos, solo si no importan; o en otro proyecto compose); consola del navegador, indicación visual y recarga en
caliente (RF-09/10/11 de la 001); acceso remoto, clon limpio + README y Linux; aprobar D-008.

## 5. Riesgos y mitigaciones
- **Recarga del backend (`--reload`) con el simulador conectado:** editar código cierra el WS; el simulador no reconecta (YAGNI). Mitigación: documentarlo.
- **Ping de uvicorn:** si la implementación WebSocket elegida por uvicorn ignorara `--ws-ping-*`, la caída silenciosa tardaría ~20 s. F32 lo detecta (pausa del contenedor).
  Alternativa si falla: mensaje `latido` del dispositivo cada 1 s (contrato v1.1).
- **`depends_on: service_completed_successfully` + `up -d`:** compose vuelve a ejecutar `migraciones` en cada `up` (idempotente, ≈1 s). `restart backend` no las reejecuta.
- **Imagen compartida con 3 servicios:** `build` repetido con la misma etiqueta usa caché; no hay imagen nueva (disco justo). No usar `--no-cache`.
- **`TestClient` y bucles:** el servicio guarda `Future`/`Task` ligados al bucle; los tests de API/WS deben usar `with TestClient(app)`; los de dominio usan `asyncio.run` y no
  dependen de `TestClient`. `conftest.py` instala por defecto un servicio con repo en memoria (autouse) para que el `lifespan` nunca toque PostgreSQL real en tests.
- **Reloj:** `t_ms` del dispositivo ≠ hora de recepción; la frecuencia usa `time.monotonic()` del backend.
- **Muestra tardía (desordenada):** la pérdida ya contada no se resta (documentado en el contrato).
- **Cierre del registro con PG caída:** la prueba queda `activa` en PG hasta el siguiente arranque, que la pasa a `interrumpida` (RF-24). Si PG está caída también al arrancar, `arrancar()` solo lo registra en el log; las
  huérfanas se cerrarán en el siguiente arranque (no se añade reintento por YAGNI).
- **Verificación y permisos:** la persona debe autorizar el comando; el script no imprime secretos y solo lee `.env` en memoria. No se usa `down -v` en ningún caso.
- **Tiempo de verificación (RNF-09):** `down`/`up` (I03) + reinicios dominan; escenarios con duraciones de 2–5 s salvo F12 (10 s). Presupuesto estimado 6–8 min.
- **Dependencia con la 006/proxy:** el WS del dispositivo escucha en el puerto del backend (127.0.0.1); un ESP32 real no alcanza esa dirección todavía (spec §6).
- **Montaje de la carpeta temporal en F02** (Docker Desktop/Windows): si Docker no puede montarla, la fila falla con detalle y la persona la revisa a mano (`0099_rota.sql` en una rama de prueba).

## 6. Decisiones propuestas (para `docs/contexto/decisiones.md`)
**D-008 — Decisiones técnicas del plan de la spec 002 (adquisición-control)  (propuesta):**
1. **Migraciones:** SQL plano numerado en `backend/migrations/NNNN_nombre.sql` + ejecutor propio mínimo (`python -m app.infra.migraciones`; tabla `schema_migraciones`,
   `pg_advisory_lock`, una transacción por archivo, inmutables). **Se descarta Alembic** (arrastra SQLAlchemy; sin ORM, YAGNI). Reevaluar si se adopta un ORM.
2. **Acceso a PostgreSQL en la app:** `psycopg 3` síncrono con una conexión por operación vía `asyncio.to_thread` (sin pool, sin ORM), coherente con D-007; el servicio de dominio
   recibe un `RepoPruebas` inyectado. UUID de la prueba con `gen_random_uuid()` en PostgreSQL.
3. **Aplicación de migraciones al levantar compose:** servicio de un solo uso `migraciones` (misma imagen del backend) y `backend` con
   `depends_on: migraciones: service_completed_successfully`. Si falla, el backend no arranca. Una sola imagen `swayscan-backend:dev` compartida (ancla YAML).
4. **Canal del dispositivo:** `WS /ws/dispositivo`, tramas de texto JSON con campo `tipo` (`presentacion`, `muestra`, `respuesta`; comandos `iniciar`, `detener`, `tarar` con `id`);
   celdas como objeto `celdas_kg {C1..C4}`; contrato versionado `"MAYOR.MENOR"`; cierres propios `4001/4002/4003`. Detección de caída por ping de uvicorn (2 s + 2 s).
5. **Estado en memoria, una prueba activa:** `ServicioPruebas` único (en `app.state.servicio`), concurrencia resuelta con una bandera síncrona; el dominio es puro y
   se prueba con `asyncio.run` + dobles (sin plugins pytest-asyncio).
6. **REST v1.1:** `POST /pruebas`, `POST /pruebas/{id}/detener`, `POST /dispositivo/tarar`, `GET /estado`; errores de dominio `{"error":{"codigo","mensaje","prueba_id?"}}`;
   `409` para conflictos, `502/504` para fallos del dispositivo, `503` para PostgreSQL.
7. **Simulador y verificación fuera de la imagen:** `scripts/simulador_esp32.py` y `scripts/verificar_entorno.py` (+ `scripts/verificacion/`), usando `websockets`;
   el simulador como servicio opcional de compose con `profiles: ["simulador"]`, montando `./scripts` sobre la imagen del backend.
8. **Verificación como única vía E2E autorizada:** `python scripts/verificar_entorno.py`; los agentes no ejecutan `curl` ni `docker compose config` sin `-q`.
