"""Repositorio PostgreSQL de las calibraciones (spec 003, plan §3.3 y §3.4).

Implementa el Protocol `RepoCalibraciones` de `app.acquisition.calibracion` y `crear_cero`, que
usa el servicio de pruebas como `ContextoCalibracion`. Es síncrono: los servicios lo llaman con
`asyncio.to_thread`. Abre una conexión por operación, con `connect_timeout=2`. No captura
excepciones (las trata el servicio) y todo el SQL va con parámetros `%s`.

Reglas de integridad:
- Una sola calibración vigente por origen: al aceptar una, la anterior se marca como reemplazada
  dentro de la misma transacción (y el índice único parcial lo garantiza en la BD).
- Los registros terminados son inmutables: solo se guardan mientras estén `en_curso`.
- No hay borrados: las calibraciones se retiran, no se eliminan.
"""

from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb

from app.config import Settings

# Columnas de `calibraciones` que se devuelven como dict plano (la ficha se fusiona debajo).
_COLUMNAS_CALIBRACION = (
    "id, version, creada_en, terminada_en, origen, firmware_version, estado, motivo, vigente, "
    "en_duda, reemplazada_en, retirada_en, motivo_retirada, ficha, capturas"
)
# Columnas de `validaciones_rapidas` que se devuelven como dict plano.
_COLUMNAS_VALIDACION = (
    "id, creada_en, terminada_en, calibracion_id, origen, estado, resultado, ficha, capturas"
)


def _plano(columnas: list[str], fila: tuple, ficha_clave: str = "ficha") -> dict:
    """Convierte una fila en dict con la misma forma que el doble `RepoCalibracionesMemoria`.

    La ficha (jsonb) queda anidada bajo `ficha`, como la lee `ServicioCalibracion`. `id` y
    `calibracion_id` se devuelven como `str` y `firmware_version` con el nombre del Protocol
    (`firmware`).
    """
    datos = dict(zip(columnas, fila))
    datos[ficha_clave] = datos.get(ficha_clave) or {}
    if "firmware_version" in datos:
        datos["firmware"] = datos.pop("firmware_version")
    for clave in ("id", "calibracion_id"):
        if datos.get(clave) is not None:
            datos[clave] = str(datos[clave])
    return datos


class RepoCalibracionesPostgres:
    """Tablas `ceros`, `calibraciones` y `validaciones_rapidas`. Ver `migrations/0002_*.sql`."""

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

    # --- Ceros -----------------------------------------------------------------------------

    def crear_cero(
        self,
        origen: str,
        fuente: str,
        valores: dict,
        lecturas: int,
        dispersion: dict | None,
    ) -> tuple[str, datetime]:
        """Inserta un cero (`tara` o `posterior_prueba`) y devuelve (uuid, creado_en)."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "INSERT INTO ceros (origen, fuente, valores, lecturas, dispersion) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id, creado_en",
                (
                    origen,
                    fuente,
                    Jsonb(valores),
                    lecturas,
                    None if dispersion is None else Jsonb(dispersion),
                ),
            )
            id_cero, creado_en = cursor.fetchone()
        return str(id_cero), creado_en

    def _contexto_origen(self, cursor, origen: str) -> dict:
        """Contexto de un único origen (vigente, última validación y último cero `tara`)."""
        cursor.execute(
            "SELECT id, version, en_duda, creada_en, ficha FROM calibraciones "
            "WHERE origen=%s AND vigente",
            (origen,),
        )
        fila = cursor.fetchone()
        vigente = None
        validacion = None
        if fila is not None:
            id_cal, version, en_duda, creada_en, ficha = fila
            vigente = {
                "id": str(id_cal),
                "version": version,
                "en_duda": en_duda,
                "creada_en": creada_en,
                # Modelo de conversión de la ficha (`Modelo.a_dict()`); `None` si la ficha no lo trae
                "modelo": (ficha.get("modelo") or {}).get("parametros")
                if isinstance(ficha, dict)
                else None,
            }
            cursor.execute(
                "SELECT id, resultado, terminada_en FROM validaciones_rapidas "
                "WHERE calibracion_id=%s AND estado='terminada' "
                "ORDER BY terminada_en DESC LIMIT 1",
                (id_cal,),
            )
            fila_val = cursor.fetchone()
            if fila_val is not None:
                id_val, resultado, terminada_en = fila_val
                validacion = {
                    "id": str(id_val),
                    "resultado": resultado,
                    "terminada_en": terminada_en,
                }
        cursor.execute(
            "SELECT id, creado_en, valores, lecturas FROM ceros "
            "WHERE origen=%s AND fuente='tara' ORDER BY creado_en DESC LIMIT 1",
            (origen,),
        )
        fila_cero = cursor.fetchone()
        cero = None
        if fila_cero is not None:
            id_cero, creado_en, valores, lecturas = fila_cero
            cero = {
                "id": str(id_cero),
                "creado_en": creado_en,
                "valores": valores,
                "lecturas": lecturas,
            }
        return {"vigente": vigente, "validacion": validacion, "cero": cero}

    def contexto(self, origen: str | None) -> dict:
        """Contexto del origen indicado. Con `origen=None` devuelve `{"real": {...}, "simulado": {...}}`."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            if origen is None:
                return {
                    "real": self._contexto_origen(cursor, "real"),
                    "simulado": self._contexto_origen(cursor, "simulado"),
                }
            return self._contexto_origen(cursor, origen)

    # --- Calibraciones ---------------------------------------------------------------------

    def crear_calibracion(
        self, origen: str, firmware: str, ficha: dict
    ) -> tuple[str, int, datetime]:
        """Inserta la calibración en estado `en_curso` y devuelve (id, version, creada_en)."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "INSERT INTO calibraciones (origen, firmware_version, ficha) "
                "VALUES (%s, %s, %s) RETURNING id, version, creada_en",
                (origen, firmware, Jsonb(ficha)),
            )
            id_cal, version, creada_en = cursor.fetchone()
        return str(id_cal), version, creada_en

    def guardar_calibracion(
        self,
        id: str,
        estado: str,
        motivo: str | None,
        ficha: dict,
        capturas: list[dict],
    ) -> dict:
        """Guarda el resultado final. Una transacción; solo si la calibración sigue `en_curso`.

        Si `estado == 'aceptada'`, la vigente anterior del origen pasa a no vigente y la nueva
        pasa a vigente en la misma transacción.
        """
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "UPDATE calibraciones SET estado=%s, motivo=%s, ficha=%s, capturas=%s, "
                "terminada_en=now() WHERE id=%s AND estado='en_curso' RETURNING origen",
                (estado, motivo, Jsonb(ficha), Jsonb(capturas), id),
            )
            fila = cursor.fetchone()
            if fila is None:
                raise RuntimeError("calibracion_no_en_curso")
            (origen,) = fila
            if estado == "aceptada":
                # Primero se desmarca la anterior y después se marca la nueva (RF-24)
                cursor.execute(
                    "UPDATE calibraciones SET vigente=false, reemplazada_en=now() "
                    "WHERE origen=%s AND vigente",
                    (origen,),
                )
                cursor.execute(
                    "UPDATE calibraciones SET vigente=true WHERE id=%s",
                    (id,),
                )
            cursor.execute(
                "SELECT id, version, creada_en, terminada_en, origen, firmware_version, estado, motivo, vigente, en_duda, reemplazada_en, retirada_en, motivo_retirada, ficha, capturas FROM calibraciones WHERE id=%s",
                (id,),
            )
            fila_completa = cursor.fetchone()
        return _plano(_COLUMNAS_CALIBRACION.split(", "), fila_completa)

    def obtener_calibracion(self, id: str, incluir_crudos: bool) -> dict | None:
        """Calibración con su ficha anidada. Sin `incluir_crudos` se quitan las `muestras`."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "SELECT id, version, creada_en, terminada_en, origen, firmware_version, estado, motivo, vigente, en_duda, reemplazada_en, retirada_en, motivo_retirada, ficha, capturas FROM calibraciones WHERE id=%s",
                (id,),
            )
            fila = cursor.fetchone()
        if fila is None:
            return None
        cal = _plano(_COLUMNAS_CALIBRACION.split(", "), fila)
        if not incluir_crudos:
            cal["capturas"] = [
                {k: v for k, v in captura.items() if k != "muestras"} for captura in cal["capturas"]
            ]
        return cal

    def listar_calibraciones(self) -> list[dict]:
        """Todas las calibraciones, de la más antigua a la más reciente."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "SELECT id, version, creada_en, terminada_en, origen, firmware_version, estado, motivo, vigente, en_duda, reemplazada_en, retirada_en, motivo_retirada, ficha, capturas FROM calibraciones ORDER BY version"
            )
            filas = cursor.fetchall()
        return [_plano(_COLUMNAS_CALIBRACION.split(", "), fila) for fila in filas]

    def retirar_calibracion(self, id: str, motivo: str) -> dict | None:
        """Retira la calibración vigente. `None` si no hay fila vigente con ese id."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "UPDATE calibraciones SET vigente=false, retirada_en=now(), "
                "motivo_retirada=%s WHERE id=%s AND vigente RETURNING id, version, creada_en, terminada_en, origen, firmware_version, estado, motivo, vigente, en_duda, reemplazada_en, retirada_en, motivo_retirada, ficha, capturas",
                (motivo, id),
            )
            fila = cursor.fetchone()
        return None if fila is None else _plano(_COLUMNAS_CALIBRACION.split(", "), fila)

    # --- Validaciones rápidas --------------------------------------------------------------

    def crear_validacion(
        self, calibracion_id: str, origen: str, ficha: dict
    ) -> tuple[str, datetime]:
        """Inserta la validación en estado `en_curso` y devuelve (id, creada_en)."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "INSERT INTO validaciones_rapidas (calibracion_id, origen, ficha) "
                "VALUES (%s, %s, %s) RETURNING id, creada_en",
                (calibracion_id, origen, Jsonb(ficha)),
            )
            id_val, creada_en = cursor.fetchone()
        return str(id_val), creada_en

    def guardar_validacion(
        self,
        id: str,
        estado: str,
        resultado: str | None,
        ficha: dict,
        capturas: list[dict],
    ) -> dict:
        """Guarda el resultado de la validación. Solo si sigue `en_curso`.

        Si hay `resultado`, marca `en_duda` de su calibración (`falla` la deja en duda).
        """
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "UPDATE validaciones_rapidas SET estado=%s, resultado=%s, ficha=%s, capturas=%s, "
                "terminada_en=now() WHERE id=%s AND estado='en_curso' RETURNING calibracion_id",
                (estado, resultado, Jsonb(ficha), Jsonb(capturas), id),
            )
            fila = cursor.fetchone()
            if fila is None:
                raise RuntimeError("validacion_no_en_curso")
            (calibracion_id,) = fila
            if resultado is not None:
                cursor.execute(
                    "UPDATE calibraciones SET en_duda = (%s = 'falla') WHERE id = %s",
                    (resultado, calibracion_id),
                )
            cursor.execute(
                "SELECT id, creada_en, terminada_en, calibracion_id, origen, estado, resultado, ficha, capturas FROM validaciones_rapidas WHERE id=%s",
                (id,),
            )
            fila_completa = cursor.fetchone()
        return _plano(_COLUMNAS_VALIDACION.split(", "), fila_completa)

    def obtener_validacion(self, id: str) -> dict | None:
        """Ficha plana de la validación. `None` si no existe."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "SELECT id, creada_en, terminada_en, calibracion_id, origen, estado, resultado, ficha, capturas FROM validaciones_rapidas WHERE id=%s",
                (id,),
            )
            fila = cursor.fetchone()
        return None if fila is None else _plano(_COLUMNAS_VALIDACION.split(", "), fila)

    def listar_validaciones(self) -> list[dict]:
        """Todas las validaciones, de la más antigua a la más reciente."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "SELECT id, creada_en, terminada_en, calibracion_id, origen, estado, resultado, ficha, capturas FROM validaciones_rapidas ORDER BY creada_en"
            )
            filas = cursor.fetchall()
        return [_plano(_COLUMNAS_VALIDACION.split(", "), fila) for fila in filas]

    # --- Arranque --------------------------------------------------------------------------

    def cerrar_huerfanas(self) -> tuple[int, int]:
        """Pasa las calibraciones y validaciones `en_curso` (de un arranque anterior) a `incompleta`."""
        with self._conectar() as conexion, conexion.cursor() as cursor:
            cursor.execute(
                "UPDATE calibraciones SET estado='incompleta', terminada_en=now() "
                "WHERE estado='en_curso'"
            )
            n_calibraciones = cursor.rowcount
            cursor.execute(
                "UPDATE validaciones_rapidas SET estado='incompleta', terminada_en=now() "
                "WHERE estado='en_curso'"
            )
            n_validaciones = cursor.rowcount
        return n_calibraciones, n_validaciones
