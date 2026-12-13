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
        calibracion_id: str | None = None,
        cero_id: str | None = None,
        cero_usado: str | None = None,
    ) -> tuple[str, datetime]:
        """Inserta la prueba en estado `activa` y devuelve (uuid, inicio_en)."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "INSERT INTO pruebas "
                "(condicion, duracion_s, calibracion, firmware_version, contrato_dispositivo, origen, "
                "calibracion_id, cero_id, cero_usado) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, inicio_en",
                (
                    condicion,
                    duracion_s,
                    calibracion,
                    firmware,
                    contrato,
                    origen,
                    calibracion_id,
                    cero_id,
                    cero_usado,
                ),
            )
            id_prueba, inicio_en = cursor.fetchone()
        return str(id_prueba), inicio_en

    def obtener(self, prueba_id: str) -> dict | None:
        """Campos que necesita el vacío posterior. `None` si la prueba no existe."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "SELECT id, estado, origen, cero_id, vacio_posterior_id FROM pruebas WHERE id=%s",
                (prueba_id,),
            )
            fila = cursor.fetchone()
        if fila is None:
            return None
        id_prueba, estado, origen, cero_id, vacio_id = fila
        return {
            "id": str(id_prueba),
            "estado": estado,
            "origen": origen,
            "cero_id": None if cero_id is None else str(cero_id),
            "vacio_posterior_id": None if vacio_id is None else str(vacio_id),
        }

    def asociar_vacio_posterior(self, prueba_id: str, cero_id: str) -> None:
        """Guarda el vacío posterior de la prueba y marca el cero usado como `promedio`."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "UPDATE pruebas SET vacio_posterior_id=%s, cero_usado='promedio' WHERE id=%s",
                (cero_id, prueba_id),
            )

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
