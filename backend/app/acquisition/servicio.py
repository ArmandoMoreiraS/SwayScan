"""Servicio de control de pruebas de SwayScan (plan 002 §1, §3.2 y §3.4).

Guarda en memoria el dispositivo conectado y la prueba activa (como mucho una). Es lógica
pura + `asyncio`: el acceso a PostgreSQL entra por un `RepoPruebas` inyectado y la conexión
del dispositivo por un `ConexionDispositivo` inyectado. No importa FastAPI.

Las muestras se procesan de forma síncrona (`procesar_mensaje`): sin `await`, sin escritura a
disco y sin reenvío (RF-21). Solo se cuentan.
"""

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import Protocol

from app.domain.errores import ErrorDominio
from app.domain.mensajes_dispositivo import (
    Presentacion,
    Respuesta,
    comando,
    contrato_compatible,
    decodificar,
    parsear_respuesta,
    validar_muestra,
)
from app.domain.prueba import EstadoPrueba, SeguimientoPrueba, calibracion_para

logger = logging.getLogger(__name__)

# Tiempos máximos de espera de la confirmación del dispositivo (segundos)
TIMEOUT_INICIAR_S = 2.0
TIMEOUT_DETENER_S = 2.0
TIMEOUT_TARA_S = 5.0
# Lecturas del vacío que pide el backend; a 10 SPS ≈ 3 s, dentro de los 5 s de RNF-04
LECTURAS_TARA = 30


class ConexionDispositivo(Protocol):
    """Lo que el servicio necesita de la conexión WebSocket del dispositivo."""

    async def enviar_json(self, msg: dict) -> None: ...

    async def cerrar(self, codigo: int, motivo: str) -> None: ...


class RepoPruebas(Protocol):
    """Repositorio de pruebas. Es síncrono: el servicio lo llama con `asyncio.to_thread`."""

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
        ...

    def cerrar(
        self,
        prueba_id: str,
        estado: str,
        fin: datetime,
        contadores,
        frecuencia_hz: float | None,
    ) -> None: ...

    def cerrar_huerfanas(self) -> int:
        """Pasa las pruebas `activa` a `interrumpida` y devuelve cuántas fueron."""
        ...


class ServicioPruebas:
    """Control del dispositivo y de la prueba activa. Ver el plan 002 §3.4 para las reglas."""

    def __init__(
        self,
        repo: RepoPruebas,
        reloj=time.monotonic,
        ahora=lambda: datetime.now(UTC),
    ):
        self._repo = repo
        self._reloj = reloj
        self._ahora = ahora
        # Sin objetos asyncio aquí: el servicio se construye fuera del bucle de eventos
        self._dispositivo: ConexionDispositivo | None = None
        self._info: Presentacion | None = None
        self._conectado_desde: datetime | None = None
        self._activa: SeguimientoPrueba | None = None
        self._ocupado = False
        self._pendientes: dict[str, asyncio.Future] = {}
        self._contador_cmd = 0
        self._ultima_tara: datetime | None = None
        self._ultimo_vacio: dict | None = None
        self._descartadas_sin_prueba = 0
        self._ult_resumen = 0
        self._tarea: asyncio.Task | None = None

    # ----- Dispositivo -----

    def registrar_dispositivo(self, conn: ConexionDispositivo, p: Presentacion) -> str | None:
        """Acepta la presentación del dispositivo. Devuelve `None` o el código del rechazo."""
        if not contrato_compatible(p.contrato):
            return "version_contrato_incompatible"
        if self._dispositivo is not None:
            return "dispositivo_ya_conectado"
        self._dispositivo = conn
        self._info = p
        self._conectado_desde = self._ahora()
        return None

    async def dispositivo_desconectado(self, conn: ConexionDispositivo) -> None:
        """Libera el dispositivo si `conn` es la conexión actual; ignora cualquier otra."""
        if conn is not self._dispositivo:
            return
        # Las confirmaciones pendientes se dan por no recibidas (sin respuesta)
        for futuro in self._pendientes.values():
            if not futuro.done():
                futuro.set_result(None)
        self._pendientes.clear()
        self._dispositivo = None
        self._info = None
        self._conectado_desde = None
        if self._activa is not None:
            await self._finalizar(self._activa, EstadoPrueba.INTERRUMPIDA, enviar_detener=False)

    # ----- Mensajes entrantes -----

    def _contar_invalida(self) -> None:
        """Cuenta un mensaje inválido: en la prueba activa si la hay, si no como descartado."""
        if self._activa is not None:
            self._activa.registrar_invalida()
        else:
            self._descartadas_sin_prueba += 1

    def procesar_mensaje(self, texto: str) -> None:
        """Procesa un mensaje del dispositivo. Síncrono: no hace `await` ni escribe a disco."""
        msg = decodificar(texto)
        if msg is None:
            self._contar_invalida()
            return

        tipo = msg["tipo"]
        if tipo == "muestra":
            self._procesar_muestra(msg)
        elif tipo == "respuesta":
            self._procesar_respuesta(msg)
        else:
            # `presentacion` repetida o tipo desconocido
            self._contar_invalida()

    def _procesar_muestra(self, msg: dict) -> None:
        if self._activa is None or msg.get("prueba_id") != self._activa.id:
            self._descartadas_sin_prueba += 1
            return
        muestra = validar_muestra(msg, self._info.origen)
        if isinstance(muestra, str):
            self._activa.registrar_invalida()
            return
        self._activa.registrar_valida(muestra.seq, self._reloj())

    def _procesar_respuesta(self, msg: dict) -> None:
        respuesta = parsear_respuesta(msg)
        if isinstance(respuesta, str):
            self._contar_invalida()
            return
        futuro = self._pendientes.get(respuesta.id)
        if futuro is None or futuro.done():
            self._contar_invalida()
            return
        futuro.set_result(respuesta)

    # ----- Consulta -----

    def estado(self) -> dict:
        """Objeto de `GET /estado` (plan 002 §3.2) con los contadores en vivo."""
        conectado = self._dispositivo is not None
        info = self._info
        return {
            "dispositivo": {
                "conectado": conectado,
                "firmware": info.firmware if conectado else None,
                "origen": info.origen if conectado else None,
                "contrato": info.contrato if conectado else None,
                "conectado_desde": self._conectado_desde.isoformat() if conectado else None,
                "ultima_tara": self._ultima_tara.isoformat() if self._ultima_tara else None,
                "ultimo_vacio": self._ultimo_vacio,
            },
            "prueba_activa": (
                self._activa.a_dict(EstadoPrueba.ACTIVA, None) if self._activa else None
            ),
            "descartadas_sin_prueba": self._descartadas_sin_prueba,
        }

    def resumen_descartes(self) -> str | None:
        """Aviso agregado de los descartes sin prueba desde la última llamada (`None` si no hubo)."""
        nuevas = self._descartadas_sin_prueba - self._ult_resumen
        self._ult_resumen = self._descartadas_sin_prueba
        if nuevas <= 0:
            return None
        return f"Descartadas sin prueba activa: {nuevas} en el último intervalo"

    # ----- Control de la prueba -----

    async def _enviar_comando(
        self,
        tipo: str,
        timeout: float,
        prueba_id: str | None = None,
        lecturas: int | None = None,
    ) -> Respuesta | None:
        """Envía un comando y espera su respuesta. Devuelve `None` si no hay dispositivo,
        si no llega a tiempo o si la conexión falla. Siempre limpia `_pendientes`."""
        conn = self._dispositivo
        if conn is None:
            return None
        self._contador_cmd += 1
        id_cmd = f"c{self._contador_cmd}"
        # El futuro se registra ANTES de enviar: la respuesta puede llegar en cualquier momento
        futuro = asyncio.get_running_loop().create_future()
        self._pendientes[id_cmd] = futuro
        try:
            try:
                await conn.enviar_json(comando(tipo, id_cmd, prueba_id, lecturas))
            except Exception:  # noqa: BLE001 - conexión rota: el comando no llegó, sin respuesta
                return None
            try:
                return await asyncio.wait_for(futuro, timeout)
            except TimeoutError:
                return None
        finally:
            self._pendientes.pop(id_cmd, None)

    async def _cerrar_en_repo(self, prueba: SeguimientoPrueba, estado: str, fin: datetime) -> bool:
        """Cierra el registro en PostgreSQL. Devuelve `False` si falla (solo se registra en el log)."""
        try:
            await asyncio.to_thread(
                self._repo.cerrar, prueba.id, estado, fin, prueba.contadores, prueba.frecuencia_hz()
            )
            return True
        except Exception as error:  # noqa: BLE001 - el fallo se informa, no se propaga
            logger.warning(
                "No se pudo cerrar el registro de la prueba %s (%s)",
                prueba.id,
                type(error).__name__,
            )
            return False

    async def iniciar(self, condicion: int, duracion_s: float) -> dict:
        """Crea la prueba, envía `iniciar` al dispositivo y arranca el temporizador."""
        if self._activa is not None:
            raise ErrorDominio(
                "prueba_activa", "Ya hay una prueba en curso", 409, self._activa.id
            )
        if self._ocupado:
            raise ErrorDominio("operacion_en_curso", "Hay otra operación en curso", 409)
        if self._dispositivo is None:
            raise ErrorDominio("dispositivo_no_conectado", "El dispositivo no está conectado", 409)

        # Se marca ocupado antes de cualquier `await`: con dos peticiones, solo una avanza
        self._ocupado = True
        try:
            info = self._info
            calibracion = calibracion_para(info.origen)
            try:
                prueba_id, inicio = await asyncio.to_thread(
                    self._repo.crear,
                    condicion,
                    duracion_s,
                    info.origen,
                    calibracion,
                    info.firmware,
                    info.contrato,
                )
            except Exception as error:  # noqa: BLE001 - se traduce a un error de dominio
                logger.warning("No se pudo crear el registro de la prueba (%s)", type(error).__name__)
                raise ErrorDominio(
                    "postgres_no_disponible",
                    "No se pudo registrar la prueba en la base de datos",
                    503,
                ) from None

            prueba = SeguimientoPrueba(
                id=prueba_id,
                condicion=condicion,
                duracion_s=duracion_s,
                inicio=inicio,
                origen=info.origen,
                calibracion=calibracion,
                firmware=info.firmware,
                contrato=info.contrato,
            )
            # La prueba se registra en memoria antes de enviar `iniciar`
            self._activa = prueba
            respuesta = await self._enviar_comando("iniciar", TIMEOUT_INICIAR_S, prueba_id)
            if respuesta is None or respuesta.resultado != "aceptado":
                self._activa = None
                await self._cerrar_en_repo(prueba, EstadoPrueba.FALLIDA.value, self._ahora())
                if respuesta is None:
                    raise ErrorDominio(
                        "dispositivo_sin_respuesta",
                        "El dispositivo no confirmó el inicio de la prueba",
                        504,
                        prueba_id,
                    )
                raise ErrorDominio(
                    "dispositivo_rechazo", "El dispositivo rechazó el inicio de la prueba", 502, prueba_id
                )

            self._tarea = asyncio.create_task(self._temporizador(prueba))
            return {"prueba": prueba.a_dict(EstadoPrueba.ACTIVA, None)}
        finally:
            self._ocupado = False

    async def _temporizador(self, prueba: SeguimientoPrueba) -> None:
        """Cierra la prueba como `completada` cuando se cumple su duración."""
        await asyncio.sleep(prueba.duracion_s)
        await self._finalizar(prueba, EstadoPrueba.COMPLETADA, enviar_detener=True)

    async def _finalizar(
        self,
        prueba: SeguimientoPrueba,
        estado: EstadoPrueba,
        enviar_detener: bool,
        fin: datetime | None = None,
    ) -> list[str]:
        """Cierra la prueba y devuelve las advertencias. Es idempotente.

        Primero deja `_activa = None` (así las muestras en vuelo se descartan) y después
        envía `detener` (si `enviar_detener`) y cierra el registro. `fin` permite al llamador
        usar el mismo instante que se guarda en PostgreSQL.
        """
        if self._activa is not prueba:
            return []
        self._activa = None
        if fin is None:
            fin = self._ahora()

        tarea = self._tarea
        self._tarea = None
        if tarea is not None and tarea is not asyncio.current_task() and not tarea.done():
            tarea.cancel()

        advertencias: list[str] = []
        if enviar_detener:
            respuesta = await self._enviar_comando("detener", TIMEOUT_DETENER_S, prueba.id)
            if respuesta is None or respuesta.resultado != "aceptado":
                advertencias.append("dispositivo_sin_confirmar_detener")
        if not await self._cerrar_en_repo(prueba, estado.value, fin):
            advertencias.append("registro_no_cerrado")
        return advertencias

    async def detener(self, prueba_id: str) -> dict:
        """Detiene la prueba activa si `prueba_id` es la suya."""
        prueba = self._activa
        if prueba is None or str(prueba_id) != prueba.id:
            raise ErrorDominio("prueba_no_activa", "No hay una prueba activa con ese id", 409)
        fin = self._ahora()
        advertencias = await self._finalizar(
            prueba, EstadoPrueba.DETENIDA, enviar_detener=True, fin=fin
        )
        return {
            "prueba": prueba.a_dict(EstadoPrueba.DETENIDA, fin),
            "advertencias": advertencias,
        }

    async def tarar(self) -> dict:
        """Pide al dispositivo que tare las celdas con `LECTURAS_TARA` lecturas del vacío.

        Solo una respuesta `terminado` con vacío y `lecturas` válidos cuenta como tara: se
        guarda como `ultimo_vacio` y se devuelve. Cualquier otra respuesta es `dispositivo_rechazo`
        y no cambia el último vacío ni la última tara. No se permite con una prueba activa.
        """
        if self._activa is not None:
            raise ErrorDominio(
                "prueba_activa", "No se puede tarar durante una prueba", 409, self._activa.id
            )
        if self._ocupado:
            raise ErrorDominio("operacion_en_curso", "Hay otra operación en curso", 409)
        if self._dispositivo is None:
            raise ErrorDominio("dispositivo_no_conectado", "El dispositivo no está conectado", 409)

        self._ocupado = True
        try:
            respuesta = await self._enviar_comando(
                "tarar", TIMEOUT_TARA_S, lecturas=LECTURAS_TARA
            )
            if respuesta is None:
                raise ErrorDominio(
                    "dispositivo_sin_respuesta", "El dispositivo no confirmó la tara", 504
                )
            if (
                respuesta.resultado != "terminado"
                or respuesta.vacio_crudo is None
                or respuesta.lecturas is None
            ):
                raise ErrorDominio(
                    "dispositivo_rechazo",
                    "El dispositivo rechazó la tara o no devolvió un vacío válido",
                    502,
                )
            self._ultima_tara = self._ahora()
            self._ultimo_vacio = {
                "vacio_crudo": dict(respuesta.vacio_crudo),
                "lecturas": respuesta.lecturas,
            }
            return {
                "resultado": "terminado",
                "ultima_tara": self._ultima_tara.isoformat(),
                "vacio_crudo": dict(respuesta.vacio_crudo),
                "lecturas": respuesta.lecturas,
            }
        finally:
            self._ocupado = False

    async def arrancar(self) -> None:
        """Marca como `interrumpida` las pruebas que quedaron `activa` por un reinicio."""
        try:
            n = await asyncio.to_thread(self._repo.cerrar_huerfanas)
            logger.info("Pruebas huérfanas marcadas como interrumpidas: %s", n)
        except Exception:  # noqa: BLE001 - el arranque no debe fallar por la base de datos
            logger.warning("No se pudieron revisar las pruebas huérfanas al arrancar")
