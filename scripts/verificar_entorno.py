"""Orquestador de la verificación automática de SwayScan (spec 002, plan §4.1, tarea T29).

Ejecuta, contra el entorno Docker real, los grupos de comprobaciones I01..I12 (infraestructura),
F01..F37 (flujos A, B y C) y deja registrado el resultado en una tabla PASA/FALLA.

**Usa datos SIMULADOS** (`scripts/simulador_esp32.py`, origen `simulado`). No borra volúmenes
(sin opciones de borrado de volúmenes), no imprime valores de `.env` y solo borra los registros
`origen='simulado'` que la propia verificación creó.

Uso:
    python scripts/verificar_entorno.py              # infraestructura + flujos A, B y C
    python scripts/verificar_entorno.py --solo infra
    python scripts/verificar_entorno.py --solo flujo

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

from verificacion import grupo_flujo_a, grupo_flujo_b, grupo_flujo_c, grupo_infra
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
        return True, f"HEAD {ctx['head'][:12]}; registros previos: {ctx['n']}"

    comprobar(tabla, "P", "Preparación: .env presente, entorno arriba y sano, estado inicial guardado", "RF-36, RF-37", fn)
    return ctx if tabla.filas[-1][3] else None


def _limpiar(tabla: Tabla, ids_antes: set[str] | None) -> None:
    """Restaura PostgreSQL, Mongo y el backend, retira el simulador y borra los registros simulados nuevos.

    Se ejecuta siempre (en `finally`). Sin lista inicial no se borra ningún registro.
    """

    def fn() -> tuple[bool, str]:
        docker("start", "postgres", "mongo", timeout=300)
        docker("up", "-d", timeout=600)
        docker("--profile", "simulador", "rm", "-sf", "simulador", timeout=120)
        if not esperar_salud_ok(120):
            raise ErrorVerificacion("el backend no quedó sano tras la limpieza")
        if ids_antes is None:
            return True, "sin lista inicial: no se borró ningún registro"
        _borrar_simulados_nuevos(ids_antes)
        return True, "servicios arriba y sanos; registros simulados nuevos borrados"

    comprobar(tabla, "L", "Limpieza: servicios restaurados y registros simulados nuevos borrados", "RNF-09, RF-37", fn)


def _ejecutar_grupos(tabla: Tabla, solo: str | None) -> None:
    if solo in (None, "infra"):
        grupo_infra.ejecutar(tabla)
    if solo in (None, "flujo"):
        grupo_flujo_a.ejecutar(tabla)
        grupo_flujo_b.ejecutar(tabla)
        grupo_flujo_c.ejecutar(tabla)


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

    comprobar(tabla, "F36", ".env y git status iguales que antes; la salida no contiene secretos", "RF-36, RNF-07", f36)
    comprobar(tabla, "F37", "Estado final: salud ok, registros iguales, registros previos intactos, simulador detenido", "RF-37", f37)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verificación automática de SwayScan (spec 002). Usa datos SIMULADOS; no borra volúmenes."
    )
    parser.add_argument(
        "--solo",
        choices=("infra", "flujo"),
        help="Ejecuta solo las comprobaciones de infraestructura (I01..I12) o de flujo (F01..F37)",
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
            _ejecutar_grupos(tabla, args.solo)
    finally:
        _limpiar(tabla, ctx.get("ids") if ctx else None)
    if ctx is not None:
        _comprobaciones_finales(tabla, ctx)
    duracion = time.monotonic() - inicio
    tabla.registrar("T", "Duración total de la verificación", "RNF-09", duracion <= DURACION_MAXIMA_S, f"{duracion:.0f} s (máx. {DURACION_MAXIMA_S})")
    tabla.imprimir()
    return 0 if tabla.todo_ok() else 1


if __name__ == "__main__":
    raise SystemExit(main())
