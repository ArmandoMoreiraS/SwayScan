"""Orquestador de la verificación automática de SwayScan (spec 002, plan §4.1, tarea T29).

Ejecuta, contra el entorno Docker real, los grupos de comprobaciones I01..I12 (infraestructura),
F01..F37 (flujos A, B y C), C01..C15 (calibración, spec 003) y S01..S09 (stream /ws/stream, spec 005) y deja registrado el resultado en una tabla PASA/FALLA.

**Usa datos SIMULADOS** (`scripts/simulador_esp32.py`, origen `simulado`). No borra volúmenes
(sin opciones de borrado de volúmenes), no imprime valores de `.env` y solo borra los registros
`origen='simulado'` que la propia verificación creó.

Uso:
    python scripts/verificar_entorno.py              # infraestructura + flujos A, B y C + calibración
    python scripts/verificar_entorno.py --solo infra
    python scripts/verificar_entorno.py --solo flujo
    python scripts/verificar_entorno.py --solo calibracion   # C01..C15, S01..S09 (stream, dentro de la calibración) y las finales
    python scripts/verificar_entorno.py --con-puente         # opcional: añade U01..U04 (puente USB con un ESP32 virtual SIMULADO)

La calibración simulada (C01..C15) añade ≈ 10 min y el grupo stream (S01..S09, dentro de la calibración) ≈ 2.5 min:
con el grupo de calibración el límite de duración es de 20 min. `--solo infra` y `--solo flujo` no ejecutan S01..S09.
La bandera `--con-puente` es opcional: sin ella no se ejecuta el grupo del puente y la verificación queda igual.

Devuelve 0 solo si todas las filas pasan.
"""

import argparse
import hashlib
import sys
import time
from pathlib import Path

# Raíz del repositorio: scripts/verificar_entorno.py -> scripts -> raíz.
RAIZ = Path(__file__).resolve().parents[1]
_CARPETA_SCRIPTS = str(RAIZ / "scripts")
if _CARPETA_SCRIPTS not in sys.path:
    sys.path.insert(0, _CARPETA_SCRIPTS)

from verificacion import (
    grupo_calibracion,
    grupo_flujo_a,
    grupo_flujo_b,
    grupo_flujo_c,
    grupo_infra,
    grupo_puente,
    grupo_stream,
)
from verificacion.grupo_flujo_c import servicios_en_ejecucion
from verificacion.nucleo import (
    ErrorVerificacion,
    Tabla,
    comprobar,
    contiene_secreto,
    docker,
    ejecutar,
    es_uuid,
    esperar_salud_ok,
    http,
    ids_registros,
    num_registros,
    psql,
)

# Duración máxima de la verificación completa (RNF-09), en segundos.
DURACION_MAXIMA_S = 600
# Con el grupo de calibración (spec 003, plan §4.1) el límite pasa a 20 min.
DURACION_MAXIMA_CALIBRACION_S = 1200

# Tablas de calibración que se cuentan y se limpian (en orden de claves foráneas al borrar).
TABLAS_CALIBRACION = ("validaciones_rapidas", "calibraciones", "ceros")


def _hash_env() -> str:
    """SHA-256 del `.env`. El contenido nunca se muestra."""
    return hashlib.sha256((RAIZ / ".env").read_bytes()).hexdigest()


def _git(*args: str) -> str:
    rc, salida = ejecutar(["git", *args], timeout=60)
    if rc != 0:
        raise ErrorVerificacion("git falló")
    return salida


def _md5_registros() -> dict[str, str]:
    """Hash MD5 de la fila completa de cada registro de `pruebas`, indexado por UUID."""
    salida = psql("SELECT id || '|' || md5(t::text) FROM pruebas t ORDER BY id")
    resultado: dict[str, str] = {}
    for linea in salida.splitlines():
        id_, sep, digest = linea.partition("|")
        if sep and es_uuid(id_.strip()):
            resultado[id_.strip()] = digest.strip()
    return resultado


def _borrar_simulados_nuevos(ids_antes: set[str]) -> str:
    """Borra los registros `origen='simulado'` que no existían antes de la verificación."""
    if ids_antes:
        lista = ",".join(f"'{i}'" for i in sorted(ids_antes) if es_uuid(i))
        sql = f"DELETE FROM pruebas WHERE origen='simulado' AND id NOT IN ({lista})"
    else:
        sql = "DELETE FROM pruebas WHERE origen='simulado'"
    return psql(sql)


def _ids_de(tabla: str) -> set[str]:
    """UUID de todas las filas de una tabla de calibración (nombre fijo, no viene del usuario)."""
    return {linea.strip() for linea in psql(f"SELECT id FROM {tabla}").splitlines() if es_uuid(linea.strip())}


def _vigente_simulada_previa() -> str | None:
    """Id de la calibración simulada vigente antes de la verificación (o None)."""
    salida = psql("SELECT id FROM calibraciones WHERE origen='simulado' AND vigente").strip()
    return salida if es_uuid(salida) else None


def _borrar_calibracion_simulada_nueva(ctx: dict) -> None:
    """Borra por SQL las validaciones, calibraciones y ceros SIMULADOS nuevos, y restaura la vigente previa.

    El orden respeta las claves foráneas. Solo se borran filas `origen='simulado'` que no estaban antes.
    La restauración va **después** de borrar las nuevas, por el índice único de vigente.
    """
    for tabla in TABLAS_CALIBRACION:
        previos = ctx["ids_calibracion"][tabla]
        actuales = {i for i in psql(f"SELECT id FROM {tabla} WHERE origen='simulado'").splitlines() if es_uuid(i.strip())}
        nuevos = sorted(i.strip() for i in actuales - previos)
        if nuevos:
            lista = ",".join(f"'{i}'" for i in nuevos)
            psql(f"DELETE FROM {tabla} WHERE origen='simulado' AND id IN ({lista})")
    vigente = ctx["vigente_simulada"]
    if vigente:
        # También se deshace la retirada que hizo grupo_calibracion (C03 y el preparado de la verificación).
        psql(
            "UPDATE calibraciones SET vigente=true, reemplazada_en=NULL, en_duda=false, "
            f"retirada_en=NULL, motivo_retirada=NULL WHERE id='{vigente}'"
        )


def _preparar(tabla: Tabla) -> dict | None:
    """Comprueba `.env`, guarda el estado inicial y deja el entorno arriba. Devuelve el contexto o None."""
    ctx: dict = {}

    def fn() -> tuple[bool, str]:
        ctx["hash"] = _hash_env()
        ctx["git"] = _git("status", "--porcelain")
        ctx["head"] = _git("rev-parse", "HEAD").strip()
        rc, _ = docker("up", "-d", timeout=600)
        if rc != 0:
            raise ErrorVerificacion("docker compose up -d falló")
        if not esperar_salud_ok(120):
            raise ErrorVerificacion("el backend no quedó sano en 120 s")
        ctx["ids"] = ids_registros()
        ctx["n"] = num_registros()
        ctx["md5"] = _md5_registros()
        # Spec 003: ids y conteos de calibración y cero antes de la verificación.
        ctx["ids_calibracion"] = {tabla: _ids_de(tabla) for tabla in TABLAS_CALIBRACION}
        ctx["conteos_calibracion"] = {tabla: len(ids) for tabla, ids in ctx["ids_calibracion"].items()}
        ctx["vigente_simulada"] = _vigente_simulada_previa()
        return True, f"HEAD {ctx['head'][:12]}; registros previos: {ctx['n']}"

    comprobar(tabla, "P", "Preparación: .env presente, entorno arriba y sano, estado inicial guardado", "RF-36, RF-37", fn)
    return ctx if tabla.filas[-1][3] else None


def _limpiar(tabla: Tabla, ctx: dict | None) -> None:
    """Restaura PostgreSQL, Mongo y el backend, retira el simulador y borra los registros simulados nuevos.

    Borra las pruebas simuladas nuevas y, después, las validaciones, calibraciones y ceros simulados nuevos
    (spec 003), y restaura la calibración simulada vigente previa. Se ejecuta siempre (en `finally`).
    Sin lista inicial no se borra ningún registro.
    """

    def fn() -> tuple[bool, str]:
        docker("start", "postgres", "mongo", timeout=300)
        docker("up", "-d", timeout=600)
        docker("--profile", "simulador", "rm", "-sf", "simulador", timeout=120)
        if not esperar_salud_ok(120):
            raise ErrorVerificacion("el backend no quedó sano tras la limpieza")
        if ctx is None or ctx.get("ids") is None:
            return True, "sin lista inicial: no se borró ningún registro"
        _borrar_simulados_nuevos(ctx["ids"])
        _borrar_calibracion_simulada_nueva(ctx)
        return True, "servicios arriba y sanos; registros simulados nuevos y calibración simulada nueva borrados"

    comprobar(tabla, "L", "Limpieza: servicios restaurados y registros simulados nuevos borrados", "RNF-09, RF-37", fn)


def _ejecutar_grupos(tabla: Tabla, solo: str | None, con_puente: bool = False) -> None:
    if solo in (None, "infra"):
        grupo_infra.ejecutar(tabla)
    if solo in (None, "flujo"):
        grupo_flujo_a.ejecutar(tabla)
        grupo_flujo_b.ejecutar(tabla)
        grupo_flujo_c.ejecutar(tabla)
    # Después de los flujos: la calibración usa el simulador y deja su propia limpieza (spec 003).
    # Los ganchos ejecutan el grupo stream (S01..S09, spec 005) sin calibración tras C03 y con la calibración SIMULADA tras C12.
    if solo in (None, "calibracion"):
        grupo_calibracion.ejecutar(
            tabla,
            ganchos={"C03": grupo_stream.filas_sin_calibracion, "C12": grupo_stream.filas_con_calibracion},
        )
    # Opcional (spec 004, T17): puente USB con un ESP32 virtual SIMULADO. Sin `--con-puente` no se ejecuta.
    if con_puente:
        grupo_puente.ejecutar(tabla)


def _comprobaciones_finales(tabla: Tabla, ctx: dict) -> None:
    """F36 (`.env` y git sin cambios, salida sin secretos) y F37 (estado final)."""

    def f36() -> tuple[bool, str]:
        hash_ok = _hash_env() == ctx["hash"]
        git_ok = _git("status", "--porcelain") == ctx["git"]
        sin_secretos = not any(contiene_secreto(str(celda)) for fila in tabla.filas for celda in fila[1:])
        ok = hash_ok and git_ok and sin_secretos
        return ok, (
            f".env sin cambios: {'sí' if hash_ok else 'NO'}; git status sin cambios: {'sí' if git_ok else 'NO'}; "
            f"salida sin secretos: {'sí' if sin_secretos else 'NO'}"
        )

    def f37() -> tuple[bool, str]:
        codigo, cuerpo, _ = http("GET", "/health", timeout=5)
        salud = codigo == 200 and isinstance(cuerpo, dict) and cuerpo.get("estado") == "ok"
        registros_ok = num_registros() == ctx["n"]
        md5_ahora = _md5_registros()
        intactos = all(md5_ahora.get(id_) == digest for id_, digest in ctx["md5"].items())
        sin_simulador = "simulador" not in servicios_en_ejecucion()
        ok = salud and registros_ok and intactos and sin_simulador
        return ok, (
            f"/health ok: {'sí' if salud else 'no'}; registros = inicial ({ctx['n']}): "
            f"{'sí' if registros_ok else 'no'}; registros previos intactos: {'sí' if intactos else 'NO'}; "
            f"simulador detenido: {'sí' if sin_simulador else 'NO'}"
        )

    def c15() -> tuple[bool, str]:
        """Spec 003: conteos de calibración iguales a los iniciales, vigente simulada previa restaurada y sin secretos."""
        conteos = {tabla_: int(psql(f"SELECT count(*) FROM {tabla_}")) for tabla_ in TABLAS_CALIBRACION}
        conteos_ok = conteos == ctx["conteos_calibracion"]
        vigente = ctx["vigente_simulada"]
        vigente_ok = vigente is None or psql(f"SELECT vigente FROM calibraciones WHERE id='{vigente}'") == "t"
        sin_secretos = not any(contiene_secreto(texto) for texto in grupo_calibracion.RESPUESTAS)
        ok = conteos_ok and vigente_ok and sin_secretos
        return ok, (
            f"conteos iguales a los iniciales: {'sí' if conteos_ok else 'NO'}; vigente simulada previa restaurada: "
            f"{'sí' if vigente_ok else 'NO'}; respuestas de calibración sin secretos: {'sí' if sin_secretos else 'NO'}"
        )

    comprobar(tabla, "F36", ".env y git status iguales que antes; la salida no contiene secretos", "RF-36, RNF-07", f36)
    comprobar(tabla, "C15", "Calibración: conteos iguales a los iniciales, vigente simulada previa restaurada, sin secretos", "RF-34", c15)
    comprobar(tabla, "F37", "Estado final: salud ok, registros iguales, registros previos intactos, simulador detenido", "RF-37", f37)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verificación automática de SwayScan (spec 002). Usa datos SIMULADOS; no borra volúmenes."
    )
    parser.add_argument(
        "--solo",
        choices=("infra", "flujo", "calibracion"),
        help=(
            "Ejecuta solo las comprobaciones de infraestructura (I01..I12), de flujo (F01..F37) "
            "o de calibración (C01..C15, con S01..S09 y las finales); sin esta opción, todas"
        ),
    )
    parser.add_argument(
        "--con-puente",
        action="store_true",
        help="añade la comprobación opcional del puente USB con un ESP32 virtual SIMULADO (U01..U04)",
    )
    args = parser.parse_args(argv)

    print("Verificación de SwayScan: usa datos SIMULADOS. No borra volúmenes ni muestra valores de .env.")
    if not (RAIZ / ".env").is_file():
        print("Falta el archivo .env en la raíz del repositorio (copiar .env.example). No se ejecuta nada.")
        return 1

    inicio = time.monotonic()
    tabla = Tabla()
    ctx = None
    try:
        ctx = _preparar(tabla)
        if ctx is not None:
            _ejecutar_grupos(tabla, args.solo, args.con_puente)
    finally:
        _limpiar(tabla, ctx)
    if ctx is not None:
        _comprobaciones_finales(tabla, ctx)
    duracion = time.monotonic() - inicio
    # Con el grupo de calibración (ejecución completa o --solo calibracion) el límite es de 20 min (spec 003).
    con_calibracion = args.solo in (None, "calibracion")
    limite = DURACION_MAXIMA_CALIBRACION_S if con_calibracion else DURACION_MAXIMA_S
    etiqueta = "con calibración" if con_calibracion else "sin calibración"
    tabla.registrar("T", f"Duración total de la verificación ({etiqueta})", "RNF-09", duracion <= limite, f"{duracion:.0f} s (máx. {limite})")
    tabla.imprimir()
    return 0 if tabla.todo_ok() else 1


if __name__ == "__main__":
    # La consola de Windows (cp1252) no codifica caracteres como «≈»: la salida va siempre en UTF-8.
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
