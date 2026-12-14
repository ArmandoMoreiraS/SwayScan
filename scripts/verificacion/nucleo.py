"""Utilidades compartidas de la verificación automática (spec 002, plan §4.1, tarea T24).

Las usan `grupo_infra.py`, `grupo_flujo_a.py` y `grupo_flujo_b.py` (y `scripts/verificar_entorno.py`).
Solo stdlib más `websockets`, que ya está en `backend/requirements.txt`.

**La verificación usa datos SIMULADOS** (`scripts/simulador_esp32.py`); no hay datos de personas.

Reglas de seguridad:
- Nunca se imprimen valores de `.env`. El fichero se lee solo en memoria (`secretos()`) para buscar
  coincidencias y para sustituir esos valores por `***` antes de imprimir cualquier texto.
- Un fallo registra solo el nombre de la excepción, no su mensaje, salvo `ErrorVerificacion`, cuyos
  mensajes son fijos y nunca contienen salida de Docker.
- Nunca se borran volúmenes: la verificación no usa la opción de borrado de volúmenes de compose. Solo se borran registros `origen='simulado'`.
"""

import asyncio
import contextlib
import http.client as http_client  # alias: la función `http()` de este módulo tapa el nombre `http`
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# Raíz del repositorio: scripts/verificacion/nucleo.py -> scripts/verificacion -> scripts -> raíz.
RAIZ = Path(__file__).resolve().parents[2]

_CARPETA_SCRIPTS = str(RAIZ / "scripts")
if _CARPETA_SCRIPTS not in sys.path:
    sys.path.insert(0, _CARPETA_SCRIPTS)

from simulador_esp32 import Simulador

# Carpeta de binarios de Docker Desktop en Windows (se añade al PATH si `docker` no se encuentra).
# Instalación de Docker Desktop por usuario en Windows (si `docker` no está en el PATH)
DOCKER_BIN_WINDOWS = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "DockerDesktop" / "resources" / "bin"

# Variables de .env cuyo valor nunca debe aparecer en la salida.
CLAVES_SECRETAS = ("POSTGRES_PASSWORD", "MONGO_PASSWORD")

# Marca que sustituye a cualquier valor secreto antes de imprimir.
MARCA_OCULTA = "***"

# Expresión para el objetivo JavaScript de mongosh: base de datos del propio contenedor.
MONGO_BD = "db.getSiblingDB(process.env.MONGO_INITDB_DATABASE)"

RE_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

_CACHE: dict[str, str] = {}


class ErrorVerificacion(Exception):
    """Error de la verificación con mensaje fijo y seguro (nunca contiene salida de Docker)."""


def es_uuid(texto: str) -> bool:
    """Indica si el texto es un UUID válido (se usa antes de interpolar en SQL)."""
    return bool(RE_UUID.match(texto or ""))


# ---------------------------------------------------------------------------
# Tabla de resultados
# ---------------------------------------------------------------------------


def _ocultar(texto: str, valores: list[str]) -> str:
    """Sustituye cada valor secreto por `***` y elimina saltos de línea de la celda."""
    for valor in valores:
        texto = texto.replace(valor, MARCA_OCULTA)
    return texto.replace("\r", " ").replace("\n", " ")


class Tabla:
    """Acumula filas PASA/FALLA y las imprime como tabla de texto."""

    CABECERA = ("Id", "Comprobación", "Requisitos", "PASA/FALLA", "Detalle")

    def __init__(self):
        self.filas: list[tuple[str, str, str, bool, str]] = []
        # Índices de las filas omitidas (spec 004, T17): se imprimen como OMITIDA y cuentan como ok.
        self.omitidas: set[int] = set()

    def registrar(self, id, descripcion, requisitos, ok, detalle=""):
        """Añade una fila. `ok` indica si la comprobación pasa."""
        self.filas.append((str(id), str(descripcion), str(requisitos), bool(ok), str(detalle)))

    def omitir(self, id, descripcion, requisitos, motivo):
        """Añade una fila OMITIDA (no ejecutada por una causa conocida); no hace fallar `todo_ok`."""
        self.registrar(id, descripcion, requisitos, True, f"OMITIDA: {motivo}")
        self.omitidas.add(len(self.filas) - 1)

    def imprimir(self) -> None:
        """Imprime la tabla. Oculta antes cualquier valor secreto presente en el texto."""
        valores = secretos()
        filas = []
        for n, (i, d, r, ok, det) in enumerate(self.filas):
            estado = "OMITIDA" if n in self.omitidas else ("PASA" if ok else "FALLA")
            filas.append(tuple(_ocultar(celda, valores) for celda in (i, d, r, estado, det)))
        anchos = [max(len(celda[k]) for celda in [self.CABECERA, *filas]) for k in range(5)]

        def linea(celdas) -> str:
            return " | ".join(c.ljust(a) for c, a in zip(celdas, anchos)).rstrip()

        print(linea(self.CABECERA))
        print("-+-".join("-" * a for a in anchos))
        for fila in filas:
            print(linea(fila))

    def todo_ok(self) -> bool:
        """Verdadero solo si hay filas y todas pasan."""
        return bool(self.filas) and all(fila[3] for fila in self.filas)


def comprobar(tabla: Tabla, id: str, descripcion: str, requisitos: str, fn) -> None:
    """Ejecuta `fn() -> (bool, str)` y registra la fila. Una excepción se registra como FALLA."""
    try:
        ok, detalle = fn()
    except ErrorVerificacion as ex:
        ok, detalle = False, str(ex)
    except Exception as ex:  # noqa: BLE001 - la verificación registra la falla y sigue con la siguiente
        ok, detalle = False, f"excepción {type(ex).__name__}"
    tabla.registrar(id, descripcion, requisitos, ok, detalle)


# ---------------------------------------------------------------------------
# Secretos (solo en memoria; nunca se imprimen)
# ---------------------------------------------------------------------------


def secretos() -> list[str]:
    """Devuelve los valores de las claves secretas de `.env` (vacío si no existe el fichero)."""
    ruta = RAIZ / ".env"
    if not ruta.is_file():
        return []
    valores = []
    for linea in ruta.read_text(encoding="utf-8", errors="replace").splitlines():
        clave, sep, valor = linea.partition("=")
        if sep and clave.strip() in CLAVES_SECRETAS:
            limpio = valor.strip().strip('"').strip("'")
            if limpio:
                valores.append(limpio)
    return valores


def contiene_secreto(texto: str) -> bool:
    """Indica si el texto contiene algún valor secreto de `.env`."""
    return any(valor in texto for valor in secretos())


# ---------------------------------------------------------------------------
# Docker y bases de datos
# ---------------------------------------------------------------------------


def _preparar_docker_path() -> None:
    """Añade la carpeta de binarios de Docker Desktop al PATH del proceso si `docker` no está."""
    if shutil.which("docker") is None and DOCKER_BIN_WINDOWS.is_dir():
        os.environ["PATH"] = str(DOCKER_BIN_WINDOWS) + os.pathsep + os.environ.get("PATH", "")


def ejecutar(argv: list[str], timeout: float = 120, entrada: str | None = None) -> tuple[int, str]:
    """Ejecuta un comando desde la raíz del repo. Devuelve (código, salida de stdout y stderr)."""
    _preparar_docker_path()
    extra = {"input": entrada} if entrada is not None else {"stdin": subprocess.DEVNULL}
    try:
        r = subprocess.run(
            argv,
            check=False,
            cwd=RAIZ,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            **extra,
        )
    except subprocess.TimeoutExpired:
        return 124, "tiempo agotado"
    except FileNotFoundError:
        return 127, "ejecutable no encontrado"
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def docker(*args: str, timeout: float = 120, entrada: str | None = None) -> tuple[int, str]:
    """Ejecuta `docker compose <args>` en la raíz del repo. Devuelve (código, salida)."""
    return ejecutar(["docker", "compose", *args], timeout=timeout, entrada=entrada)


def _escapar_sh_doble(texto: str) -> str:
    """Escapa lo que el shell interpreta dentro de comillas dobles."""
    return texto.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`")


def psql(sql: str) -> str:
    """Ejecuta SQL en el contenedor postgres y devuelve la salida recortada.

    El SQL debe contener solo literales fijos o UUID validados con `es_uuid`.
    """
    comando = 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tA -c "' + _escapar_sh_doble(sql) + '" 2>/dev/null'
    rc, salida = docker("exec", "-T", "postgres", "sh", "-c", comando)
    if rc != 0:
        raise ErrorVerificacion(f"psql devolvió código {rc}")
    return salida.strip()


async def psql_a(sql: str) -> str:
    """Versión asíncrona de `psql` (no bloquea el bucle de eventos)."""
    return await asyncio.to_thread(psql, sql)


def mongo_eval(js: str) -> str:
    """Ejecuta JavaScript con mongosh dentro del contenedor mongo y devuelve la salida recortada."""
    comando = (
        'mongosh -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" '
        '--authenticationDatabase admin --quiet --eval "' + _escapar_sh_doble(js) + '" 2>/dev/null'
    )
    rc, salida = docker("exec", "-T", "mongo", "sh", "-c", comando)
    if rc != 0:
        raise ErrorVerificacion(f"mongosh devolvió código {rc}")
    return salida.strip()


def num_registros() -> int:
    """Número de filas de la tabla `pruebas`."""
    return int(psql("SELECT count(*) FROM pruebas"))


def ids_registros() -> set[str]:
    """UUID de todas las filas de `pruebas`."""
    return {linea.strip() for linea in psql("SELECT id FROM pruebas").splitlines() if es_uuid(linea.strip())}


# ---------------------------------------------------------------------------
# HTTP y WebSocket contra el backend publicado en 127.0.0.1
# ---------------------------------------------------------------------------


def base_url() -> str:
    """URL base del backend (`http://127.0.0.1:<puerto>`), obtenida de `docker compose port`."""
    if "base" not in _CACHE:
        rc, salida = docker("port", "backend", "8000")
        lineas = [linea.strip() for linea in salida.splitlines() if ":" in linea]
        if rc != 0 or not lineas:
            raise ErrorVerificacion("no se pudo obtener el puerto publicado del backend")
        _CACHE["base"] = f"http://127.0.0.1:{lineas[0].rsplit(':', 1)[1]}"
    return _CACHE["base"]


def ws_url() -> str:
    """URL del WebSocket del dispositivo (contrato esp32-backend-v1)."""
    return base_url().replace("http://", "ws://") + "/ws/dispositivo"


def peticion(metodo: str, url: str, cuerpo=None, timeout: float = 10) -> tuple[int, object, float]:
    """Hace una petición HTTP. Devuelve (código, cuerpo JSON o texto, segundos).

    Un error HTTP devuelve su código y su cuerpo. Si no hay conexión, devuelve código 0.
    """
    datos = None
    cabeceras = {}
    if cuerpo is not None:
        datos = json.dumps(cuerpo).encode("utf-8")
        cabeceras["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=datos, method=metodo, headers=cabeceras)
    inicio = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            estado = resp.status
            bruto = resp.read()
    except urllib.error.HTTPError as ex:
        estado = ex.code
        bruto = ex.read()
    except (urllib.error.URLError, http_client.HTTPException, OSError):
        return 0, "sin conexión", time.monotonic() - inicio
    segundos = time.monotonic() - inicio
    texto = bruto.decode("utf-8", errors="replace")
    try:
        return estado, json.loads(texto), segundos
    except ValueError:
        return estado, texto, segundos


def http(metodo: str, ruta: str, cuerpo=None, timeout: float = 10) -> tuple[int, object, float]:
    """Petición al backend (`ruta` empieza por `/`)."""
    return peticion(metodo, base_url() + ruta, cuerpo, timeout)


async def http_a(metodo: str, ruta: str, cuerpo=None, timeout: float = 10) -> tuple[int, object, float]:
    """Versión asíncrona de `http`."""
    return await asyncio.to_thread(http, metodo, ruta, cuerpo, timeout)


def esperar(cond, timeout: float, intervalo: float = 0.25) -> bool:
    """Repite `cond()` hasta que sea verdadera o pasen `timeout` segundos."""
    limite = time.monotonic() + timeout
    while True:
        if cond():
            return True
        if time.monotonic() >= limite:
            return False
        time.sleep(intervalo)


async def esperar_a(cond, timeout: float, intervalo: float = 0.25) -> bool:
    """Repite `await cond()` hasta que sea verdadera o pasen `timeout` segundos."""
    limite = time.monotonic() + timeout
    while True:
        if await cond():
            return True
        if time.monotonic() >= limite:
            return False
        await asyncio.sleep(intervalo)


def _salud_ok() -> bool:
    estado, cuerpo, _ = http("GET", "/health", timeout=3)
    return estado == 200 and isinstance(cuerpo, dict) and cuerpo.get("estado") == "ok"


def esperar_salud_ok(timeout: float) -> bool:
    """Espera a que `/health` devuelva `estado` = `ok`."""
    return esperar(_salud_ok, timeout)


def estado() -> dict:
    """Cuerpo de `GET /estado` (vacío si no responde con 200)."""
    codigo, cuerpo, _ = http("GET", "/estado")
    return cuerpo if codigo == 200 and isinstance(cuerpo, dict) else {}


async def estado_a() -> dict:
    """Versión asíncrona de `estado`."""
    return await asyncio.to_thread(estado)


async def conectado_a() -> bool:
    """Indica si `/estado` muestra el dispositivo conectado."""
    return (await estado_a()).get("dispositivo", {}).get("conectado") is True


async def detener_prueba(prueba_id: str | None) -> None:
    """Pide detener la prueba indicada (ignora el resultado; se usa en `finally`)."""
    if prueba_id and es_uuid(prueba_id):
        await http_a("POST", f"/pruebas/{prueba_id}/detener")


# ---------------------------------------------------------------------------
# Simulador del ESP32 como contexto asíncrono
# ---------------------------------------------------------------------------


@contextlib.asynccontextmanager
async def con_simulador(modo: str = "normal", espera_presentacion: bool = True, **kw):
    """Conecta un `Simulador` al backend en una tarea y lo cancela al salir. Entrega el simulador.

    Con `espera_presentacion`, espera hasta 5 s a que el simulador envíe su presentación.
    """
    sim = Simulador(ws_url(), modo, **kw)
    tarea = asyncio.create_task(sim.ejecutar())
    try:
        if espera_presentacion:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(sim.presentado.wait(), 5)
        yield sim
    finally:
        tarea.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await tarea


# ---------------------------------------------------------------------------
# Inspección de contenedores
# ---------------------------------------------------------------------------


def arranque_contenedor(servicio: str) -> str:
    """Fecha de arranque (`StartedAt`) del contenedor de un servicio de compose."""
    rc, salida = docker("ps", "-q", servicio)
    ids = salida.split()
    if rc != 0 or not ids:
        raise ErrorVerificacion(f"no hay contenedor en ejecución para {servicio}")
    rc, salida = ejecutar(["docker", "inspect", "-f", "{{.State.StartedAt}}", ids[0]], timeout=30)
    if rc != 0:
        raise ErrorVerificacion(f"docker inspect falló para {servicio}")
    return salida.strip()
