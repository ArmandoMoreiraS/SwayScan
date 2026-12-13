"""Ejecutor de migraciones SQL de PostgreSQL (spec 002, RF-28).

Aplica en orden los ficheros `backend/migrations/NNNN_nombre.sql` que aún no constan en la
tabla `schema_migraciones`. Cada migración corre en su propia transacción y un bloqueo
asesor de sesión evita que dos procesos migren a la vez.

Uso: `python -m app.infra.migraciones` desde `backend/`. Nunca imprime credenciales ni el SQL.
"""

import re
import sys
from pathlib import Path

import psycopg

from app.config import Settings

MIGRACIONES_DIR = Path(__file__).resolve().parents[2] / "migrations"

# Clave del bloqueo asesor de sesión (evita migraciones concurrentes)
BLOQUEO_MIGRACIONES = 80020002

_PATRON_NOMBRE = re.compile(r"[0-9]{4}_[a-z0-9_]+\.sql")

_SQL_TABLA_CONTROL = """
CREATE TABLE IF NOT EXISTS schema_migraciones (
  version text PRIMARY KEY,
  aplicada_en timestamptz NOT NULL DEFAULT now()
)
"""


def listar(directorio: Path) -> list[tuple[str, Path]]:
    """Devuelve (versión, ruta) de cada migración del directorio, ordenadas por nombre.

    La versión es el nombre sin extensión (`0001_pruebas`). Un `.sql` con nombre inválido
    lanza ValueError; el resto de ficheros se ignoran.
    """
    migraciones = []
    for ruta in directorio.iterdir():
        if not ruta.is_file() or ruta.suffix != ".sql":
            continue
        if not _PATRON_NOMBRE.fullmatch(ruta.name):
            raise ValueError(f"Nombre de migración inválido: {ruta.name}")
        migraciones.append((ruta.stem, ruta))
    return sorted(migraciones, key=lambda migracion: migracion[0])


def pendientes(
    todas: list[tuple[str, Path]], aplicadas: set[str]
) -> list[tuple[str, Path]]:
    """Filtra las migraciones cuya versión aún no consta como aplicada."""
    return [(version, ruta) for version, ruta in todas if version not in aplicadas]


def aplicar(s: Settings, directorio: Path = MIGRACIONES_DIR) -> list[str]:
    """Aplica las migraciones pendientes y devuelve los nombres aplicados en esta ejecución.

    Si una migración falla, su transacción hace rollback y se lanza RuntimeError sin
    el SQL ni la excepción original (que podría contener datos sensibles).
    """
    aplicadas_ahora: list[str] = []
    with psycopg.connect(
        host=s.postgres_host,
        port=s.postgres_port,
        user=s.postgres_user,
        password=s.postgres_password,
        dbname=s.postgres_db,
        connect_timeout=5,
        autocommit=True,
    ) as conexion:
        with conexion.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_lock(%s)", (BLOQUEO_MIGRACIONES,))
            cursor.execute(_SQL_TABLA_CONTROL)
            cursor.execute("SELECT version FROM schema_migraciones")
            aplicadas = {fila[0] for fila in cursor.fetchall()}

        for version, ruta in pendientes(listar(directorio), aplicadas):
            texto = ruta.read_text(encoding="utf-8")
            with conexion.transaction(), conexion.cursor() as cursor:
                try:
                    cursor.execute(texto)
                    cursor.execute(
                        "INSERT INTO schema_migraciones(version) VALUES (%s)", (version,)
                    )
                except Exception as error:  # noqa: BLE001 - se relanza sin detalles sensibles
                    raise RuntimeError(
                        f"Migración fallida: {version} ({type(error).__name__})"
                    ) from None
            aplicadas_ahora.append(version)
    return aplicadas_ahora


def main() -> int:
    """Punto de entrada: aplica las migraciones y devuelve el código de salida."""
    try:
        from app.config import settings

        aplicadas = aplicar(settings)
    except RuntimeError as error:
        # Mensaje propio de `aplicar`: solo versión y tipo de error, sin SQL ni credenciales (RF-28)
        print(f"Error al aplicar migraciones: {error}", file=sys.stderr)
        return 1
    except Exception as error:  # noqa: BLE001 - solo se muestra un mensaje seguro
        print(
            f"Error al aplicar migraciones ({type(error).__name__}). "
            "Revisa que PostgreSQL esté disponible y la configuración de .env.",
            file=sys.stderr,
        )
        return 1
    if aplicadas:
        print(f"Migraciones aplicadas: {len(aplicadas)} ({', '.join(aplicadas)})")
    else:
        print("Migraciones al día (0 pendientes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
