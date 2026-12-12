"""Repositorio PostgreSQL de las pruebas (spec 002, plan §3.3 y §3.4).

Implementa `RepoPruebas` del servicio. Es síncrono: el servicio lo llama con `asyncio.to_thread`.
Abre una conexión por operación, con `connect_timeout=2`. No captura excepciones (las trata
el servicio) y todo el SQL va con parámetros `%s`.
"""

from datetime import datetime

import psycopg

from app.config import Settings


class RepoPostgres:
    """Tabla `pruebas` de PostgreSQL. Ver `migrations/0001_pruebas.sql`."""

    def __init__(self, s: Settings):
        self._s = s

    def _conectar(self):
        return psycopg.connect(
            host=self._s.postgres_host,
            port=self._s.postgres_port,
            user=self._s.postgres_user,
            password=self._s.postgres_password,
            dbname=self._s.postgres_db,
            connect_timeout=2,
        )

    def crear(
        self,
        condicion: int,
        duracion_s: float,
        origen: str,
        calibracion: str,
        firmware: str,
        contrato: str,
    ) -> tuple[str, datetime]:
        """Inserta la prueba en estado `activa` y devuelve (uuid, inicio_en)."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "INSERT INTO pruebas "
                "(condicion, duracion_s, calibracion, firmware_version, contrato_dispositivo, origen) "
                "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id, inicio_en",
                (condicion, duracion_s, calibracion, firmware, contrato, origen),
            )
            id_prueba, inicio_en = cursor.fetchone()
        return str(id_prueba), inicio_en

    def cerrar(
        self,
        prueba_id: str,
        estado: str,
        fin: datetime,
        contadores,
        frecuencia_hz: float | None,
    ) -> None:
        """Guarda el estado final y los contadores. Solo actúa si la prueba sigue `activa`."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "UPDATE pruebas SET estado=%s, fin_en=%s, recibidas=%s, validas=%s, invalidas=%s, "
                "fuera_de_orden=%s, duplicadas=%s, perdidas=%s, frecuencia_hz=%s "
                "WHERE id=%s AND estado='activa'",
                (
                    estado,
                    fin,
                    contadores.recibidas,
                    contadores.validas,
                    contadores.invalidas,
                    contadores.fuera_de_orden,
                    contadores.duplicadas,
                    contadores.perdidas,
                    frecuencia_hz,
                    prueba_id,
                ),
            )

    def cerrar_huerfanas(self) -> int:
        """Pasa las pruebas `activa` (de un arranque anterior) a `interrumpida`."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "UPDATE pruebas SET estado='interrumpida', fin_en=now() WHERE estado='activa'"
            )
            return cursor.rowcount
