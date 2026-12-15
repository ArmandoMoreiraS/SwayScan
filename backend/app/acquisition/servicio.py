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
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from app.analysis.conversion import Modelo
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
from app.domain.mensajes_stream import (
    ConversionPrueba,
    mensaje_dispositivo,
    mensaje_estado,
    mensaje_prueba_iniciada,
    mensaje_prueba_terminada,
)
from app.domain.prueba import EstadoPrueba, SeguimientoPrueba, calibracion_para

logger = logging.getLogger(__name__)

# Tiempos máximos de espera de la confirmación del dispositivo (segundos)
TIMEOUT_INICIAR_S = 2.0
TIMEOUT_DETENER_S = 2.0
TIMEOUT_TARA_S = 5.0
# Lecturas del vacío que pide el backend; a 10 SPS ≈ 3 s, dentro de los 5 s de RNF-04
LECTURAS_TARA = 30
# Duración por defecto de una captura de calibración (segundos, plan 003 §3.4)
CAPTURA_S = 4.0
# Un cero de tara solo vale para iniciar pruebas reales durante este tiempo (RF-03)
ANTIGUEDAD_CERO_MAX_S = 300
# Una validación rápida `pasa` vale durante estas horas (RF-03)
VALIDEZ_VALIDACION_H = 12


@dataclass
class Captura:
    """Muestras crudas de una captura (plan 003 §3.4). No se guarda en PostgreSQL."""

    id: str
    muestras: list[dict[str, int]]
    t_ms: list[int]
    contadores: dict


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
        calibracion_id: str | None = None,
        cero_id: str | None = None,
        cero_usado: str | None = None,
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

    def obtener(self, prueba_id: str) -> dict | None:
        """Campos `id`, `estado`, `origen`, `cero_id` y `vacio_posterior_id`; `None` si no existe."""
        ...

    def asociar_vacio_posterior(self, prueba_id: str, cero_id: str) -> None:
        """Guarda el vacío posterior de la prueba y marca `cero_usado = "promedio"`."""
        ...


class Publicador(Protocol):
    """Destino de los mensajes del stream (spec 005). `publicar` es síncrono y no espera."""

    def publicar(self, mensaje: dict) -> None: ...


class ContextoCalibracion(Protocol):
    """Lo que `ServicioPruebas` necesita de las calibraciones (plan 003 §3.4). Síncrono."""

    def contexto(self, origen: str) -> dict:
        """`{"vigente", "validacion", "cero"}` del origen; ver `RepoCalibraciones.contexto`."""
        ...

    def crear_cero(
        self, origen: str, fuente: str, valores: dict, lecturas: int, dispersion: dict | None
    ) -> tuple[str, datetime]:
        """Guarda un cero y devuelve (id, creado_en)."""
        ...


async def _enviar_mensaje(conn: ConexionDispositivo, mensaje: dict) -> bool:
    """Envía una trama al dispositivo. Devuelve `False` si la conexión falla (el mensaje no llegó)."""
    try:
        await conn.enviar_json(mensaje)
        return True
    except Exception:  # noqa: BLE001 - conexión rota: el comando no llegó
        return False


async def _esperar_respuesta(futuro: asyncio.Future, timeout: float) -> Respuesta | None:
    """Espera la respuesta sin cancelar el futuro (el reenvío lo reutiliza). `None` si vence."""
    hecho, _ = await asyncio.wait({futuro}, timeout=timeout)
    return futuro.result() if hecho else None


def _confirma_detener(respuesta: Respuesta | None, reenviado: bool) -> bool:
    """Un `detener` cuenta como confirmado si el dispositivo lo aceptó. RF-06b: un `rechazado` con
    motivo `prueba_no_activa` tras un reenvío también cuenta, porque el primer `detener` sí llegó."""
    if respuesta is None:
        return False
    if respuesta.resultado == "aceptado":
        return True
    return reenviado and respuesta.resultado == "rechazado" and respuesta.motivo == "prueba_no_activa"


class ServicioPruebas:
    """Control del dispositivo y de la prueba activa. Ver el plan 002 §3.4 para las reglas."""

    def __init__(
        self,
        repo: RepoPruebas,
        reloj=time.monotonic,
        ahora=lambda: datetime.now(UTC),
        contexto: ContextoCalibracion | None = None,
        publicador: Publicador | None = None,
    ):
        # `contexto` None = comportamiento de la 002 (sin calibración asociada ni ceros)
        self._repo = repo
        self._reloj = reloj
        self._ahora = ahora
        self._contexto = contexto
        # Sin objetos asyncio aquí: el servicio se construye fuera del bucle de eventos
        self._dispositivo: ConexionDispositivo | None = None
        self._info: Presentacion | None = None
        self._conectado_desde: datetime | None = None
        self._activa: SeguimientoPrueba | None = None
        self._ocupado = False
        self._pendientes: dict[str, asyncio.Future] = {}
        self._contador_cmd = 0
        # Reenvíos de comandos sin confirmación (RF-06a), expuestos en `GET /estado`
        self._reenvios = 0
        self._ultima_tara: datetime | None = None
        self._ultimo_vacio: dict | None = None
        self._descartadas_sin_prueba = 0
        self._ult_resumen = 0
        self._tarea: asyncio.Task | None = None
        # Calibración (plan 003): procedimiento que bloquea iniciar/tarar, y captura en curso
        self._procedimiento = None
        self._captura: SeguimientoPrueba | None = None
        self._captura_muestras: list[dict[str, int]] = []
        self._captura_t_ms: list[int] = []
        # Stream (spec 005): publicador opcional y conversión de la prueba en curso
        self._publicador = publicador
        self._conversion: ConversionPrueba | None = None
        self._anuncio: dict | None = None
        self._anunciada = False
        self._retenidas: list[dict] = []
        self._errores_conversion = 0
        self._ult_errores = 0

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
        self._publicar(mensaje_dispositivo(True, p.origen, p.firmware))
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
        self._captura = None
        if self._activa is not None:
            await self._finalizar(self._activa, EstadoPrueba.INTERRUMPIDA, enviar_detener=False)
        self._publicar(mensaje_dispositivo(False, None, None))
        if self._procedimiento is not None:
            try:
                await self._procedimiento.interrumpir("dispositivo_desconectado")
            except Exception:  # noqa: BLE001 - un fallo del procedimiento no impide la desconexión
                logger.warning("No se pudo interrumpir el procedimiento de calibración")

    # ----- Procedimiento de calibración (plan 003 §3.4) -----

    def bloquear(self, procedimiento) -> None:
        """Marca un procedimiento en curso: `iniciar`, `tarar` y `vacio_posterior` se rechazan."""
        self._procedimiento = procedimiento

    def liberar(self, procedimiento) -> None:
        """Quita el bloqueo si `procedimiento` es el que lo tiene."""
        if self._procedimiento is procedimiento:
            self._procedimiento = None

    def _comprobar_procedimiento(self) -> None:
        if self._procedimiento is not None:
            raise ErrorDominio(
                "procedimiento_en_curso", "Hay un procedimiento de calibración en curso", 409
            )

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
        if self._captura is not None and msg.get("prueba_id") == self._captura.id:
            self._procesar_muestra_captura(msg)
            return
        if self._activa is None or msg.get("prueba_id") != self._activa.id:
            self._descartadas_sin_prueba += 1
            return
        muestra = validar_muestra(msg, self._info.origen)
        if isinstance(muestra, str):
            self._activa.registrar_invalida()
            return
        if self._activa.registrar_valida(muestra.seq, self._reloj()) == "valida":
            self._publicar_muestra(muestra)

    def _publicar_muestra(self, muestra) -> None:
        """Convierte una muestra válida y la publica, o la retiene hasta el anuncio. Sin `await`."""
        if self._publicador is None or self._conversion is None:
            return
        try:
            msg = self._conversion.muestra(muestra.seq, muestra.t_ms, muestra.celdas_crudo)
        except Exception:  # noqa: BLE001 - un fallo de conversión no descuenta la muestra
            self._errores_conversion += 1
            return
        if self._anunciada:
            self._publicar(msg)
        else:
            self._retenidas.append(msg)

    def _publicar(self, mensaje: dict) -> None:
        """Entrega un mensaje al publicador; un fallo se cuenta y no afecta a la adquisición."""
        if self._publicador is None:
            return
        try:
            self._publicador.publicar(mensaje)
        except Exception:  # noqa: BLE001 - un publicador roto no para la adquisición
            self._errores_conversion += 1

    def _limpiar_conversion(self) -> None:
        self._conversion = None
        self._anuncio = None
        self._anunciada = False
        self._retenidas = []

    def _procesar_muestra_captura(self, msg: dict) -> None:
        """Muestra de una captura: solo se guardan las válidas. Sin `await` (RNF-01)."""
        muestra = validar_muestra(msg, self._info.origen)
        if isinstance(muestra, str):
            self._captura.registrar_invalida()
            return
        if self._captura.registrar_valida(muestra.seq, self._reloj()) == "valida":
            self._captura_muestras.append(dict(muestra.celdas_crudo))
            self._captura_t_ms.append(muestra.t_ms)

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
                "reenvios": self._reenvios,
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

    def mensaje_estado(self) -> dict:
        """Primer mensaje `estado` de un cliente nuevo del stream (spec 005, RF-09)."""
        conectado = self._dispositivo is not None
        info = self._info
        dispositivo = {
            "conectado": conectado,
            "origen": info.origen if conectado else None,
            "firmware": info.firmware if conectado else None,
        }
        return mensaje_estado(dispositivo, self._anuncio if self._anunciada else None)

    def resumen_publicacion(self) -> str | None:
        """Aviso agregado de errores de conversión o publicación desde la última llamada."""
        nuevos = self._errores_conversion - self._ult_errores
        self._ult_errores = self._errores_conversion
        if nuevos <= 0:
            return None
        return f"Errores de conversión/publicación del stream: {nuevos} en el último intervalo"

    # ----- Control de la prueba -----

    async def _enviar_comando(
        self,
        tipo: str,
        timeout: float,
        prueba_id: str | None = None,
        lecturas: int | None = None,
    ) -> tuple[Respuesta | None, bool]:
        """Envía un comando y espera su respuesta (RF-06a). Devuelve `(respuesta, reenviado)`.

        Si no llega confirmación en `timeout`, reenvía **el mismo JSON con el mismo id** y espera
        otra vez; el futuro sigue registrado, así que vale también una respuesta tardía del primer
        envío. `respuesta` es `None` si no hay dispositivo, si la conexión falla o si ninguna de las
        dos esperas recibe respuesta. `reenviado` indica si se llegó a reenviar. Siempre limpia
        `_pendientes`."""
        conn = self._dispositivo
        if conn is None:
            return None, False
        self._contador_cmd += 1
        id_cmd = f"c{self._contador_cmd}"
        mensaje = comando(tipo, id_cmd, prueba_id, lecturas)
        # El futuro se registra ANTES de enviar: la respuesta puede llegar en cualquier momento
        futuro = asyncio.get_running_loop().create_future()
        self._pendientes[id_cmd] = futuro
        try:
            if not await _enviar_mensaje(conn, mensaje):
                return None, False
            respuesta = await _esperar_respuesta(futuro, timeout)
            # Con respuesta, o con la conexión cambiada (dispositivo_desconectado da `None`): sin reenvío
            if respuesta is not None or self._dispositivo is not conn:
                return respuesta, False
            self._reenvios += 1
            logger.warning("Sin confirmación de %s (id %s): se reenvía el comando", tipo, id_cmd)
            if not await _enviar_mensaje(conn, mensaje):
                return None, True
            return await _esperar_respuesta(futuro, timeout), True
        finally:
            self._pendientes.pop(id_cmd, None)

    async def _detener_sin_esperar(self, prueba_id: str) -> None:
        """RF-06c: envía `detener` con el id de un `iniciar` sin confirmación, sin esperar ni reenviar.

        Es best-effort: no lanza excepciones. El futuro queda registrado solo hasta `TIMEOUT_DETENER_S`
        para que una respuesta tardía no se cuente como descarte.
        """
        conn = self._dispositivo
        if conn is None:
            return
        self._contador_cmd += 1
        id_cmd = f"c{self._contador_cmd}"
        futuro = asyncio.get_running_loop().create_future()
        self._pendientes[id_cmd] = futuro
        if not await _enviar_mensaje(conn, comando("detener", id_cmd, prueba_id)):
            self._pendientes.pop(id_cmd, None)
            return
        asyncio.get_running_loop().call_later(TIMEOUT_DETENER_S, self._pendientes.pop, id_cmd, None)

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

    async def _asociar_calibracion(self, origen: str) -> dict:
        """Calibración y cero que usará la prueba (plan 003 §3.4, RF-02, RF-03, RF-28).

        Devuelve `{}` si no hay contexto o no se asocia nada (la etiqueta sale de `calibracion_para`).
        Origen `real`: exige calibración vigente sana, validación rápida reciente y cero reciente
        (409 si no se cumple). Origen `simulado`: se asocia solo si hay vigente y cero.
        """
        if self._contexto is None:
            return {}
        try:
            ctx = await asyncio.to_thread(self._contexto.contexto, origen)
        except Exception as error:  # noqa: BLE001 - se traduce a un error de dominio
            logger.warning("No se pudo consultar la calibración (%s)", type(error).__name__)
            raise ErrorDominio(
                "postgres_no_disponible",
                "No se pudo consultar la calibración en la base de datos",
                503,
            ) from None

        vigente = ctx["vigente"]
        cero = ctx["cero"]
        if origen == "real":
            self._validar_contexto_real(ctx, vigente, cero)
        elif vigente is None or cero is None:
            return {}
        modelo = None
        if vigente.get("modelo"):
            modelo = Modelo.desde_dict(vigente["modelo"])
        else:
            logger.warning(
                "La calibración vigente no trae modelo: la prueba se convierte sin calibración"
            )
        return {
            "calibracion": f"cal-{vigente['version']}",
            "calibracion_id": vigente["id"],
            "cero_id": cero["id"],
            "cero_usado": "anterior",
            "modelo": modelo,
            "cero_valores": dict(cero["valores"]),
        }

    def _validar_contexto_real(self, ctx: dict, vigente, cero) -> None:
        """Controles de RF-03 para iniciar una prueba con el dispositivo real, en este orden."""
        if vigente is None:
            raise ErrorDominio(
                "sin_calibracion_vigente",
                "No hay una calibración vigente para el dispositivo real",
                409,
            )
        validacion = ctx["validacion"]
        if vigente["en_duda"] or (validacion is not None and validacion["resultado"] == "falla"):
            raise ErrorDominio(
                "calibracion_en_duda",
                "La calibración vigente está en duda: repetir la validación rápida",
                409,
            )
        ahora = self._ahora()
        limite = ahora - timedelta(hours=VALIDEZ_VALIDACION_H)
        if (
            validacion is None
            or validacion["resultado"] != "pasa"
            or validacion["terminada_en"] < limite
        ):
            raise ErrorDominio(
                "validacion_rapida_requerida",
                "Hace falta una validación rápida reciente que pase",
                409,
            )
        if cero is None or (ahora - cero["creado_en"]).total_seconds() > ANTIGUEDAD_CERO_MAX_S:
            raise ErrorDominio(
                "cero_desactualizado",
                "El cero del dispositivo es antiguo o no existe: volver a tarar",
                409,
            )

    async def _guardar_cero(self, origen: str, fuente: str, respuesta: Respuesta) -> str:
        """Registra el vacío medido como cero y devuelve su id. Fallo → 503 (sin cambiar estado)."""
        try:
            cero_id, _ = await asyncio.to_thread(
                self._contexto.crear_cero,
                origen,
                fuente,
                dict(respuesta.vacio_crudo),
                respuesta.lecturas,
                None,
            )
        except Exception as error:  # noqa: BLE001 - se traduce a un error de dominio
            logger.warning("No se pudo registrar el cero (%s)", type(error).__name__)
            raise ErrorDominio(
                "postgres_no_disponible",
                "No se pudo registrar el vacío en la base de datos",
                503,
            ) from None
        return cero_id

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
        self._comprobar_procedimiento()

        # Se marca ocupado antes de cualquier `await`: con dos peticiones, solo una avanza
        self._ocupado = True
        try:
            info = self._info
            # Con contexto, la calibración y el cero se resuelven antes de crear el registro
            asociacion = await self._asociar_calibracion(info.origen)
            calibracion = asociacion.get("calibracion", calibracion_para(info.origen))
            try:
                prueba_id, inicio = await asyncio.to_thread(
                    self._repo.crear,
                    condicion,
                    duracion_s,
                    info.origen,
                    calibracion,
                    info.firmware,
                    info.contrato,
                    calibracion_id=asociacion.get("calibracion_id"),
                    cero_id=asociacion.get("cero_id"),
                    cero_usado=asociacion.get("cero_usado"),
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
                calibracion_id=asociacion.get("calibracion_id"),
                cero_id=asociacion.get("cero_id"),
                cero_usado=asociacion.get("cero_usado"),
            )
            # Conversión del stream: se fija antes de activar la prueba (spec 005, RF-01 a RF-07)
            if self._publicador is not None:
                self._conversion = ConversionPrueba(
                    prueba_id,
                    info.origen,
                    asociacion.get("modelo"),
                    asociacion.get("cero_valores"),
                    (self._ultimo_vacio or {}).get("vacio_crudo"),
                )
                self._anunciada = False
                self._retenidas = []
            # La prueba se registra en memoria antes de enviar `iniciar`
            self._activa = prueba
            respuesta, _ = await self._enviar_comando("iniciar", TIMEOUT_INICIAR_S, prueba_id)
            if respuesta is None or respuesta.resultado != "aceptado":
                self._activa = None
                self._limpiar_conversion()
                if respuesta is None:
                    # RF-06c: el dispositivo pudo aceptar el inicio; se le manda `detener` sin esperar
                    await self._detener_sin_esperar(prueba_id)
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

            if self._conversion is not None:
                # Anuncio: primero `prueba_iniciada`, luego las muestras que llegaron antes
                self._anuncio = mensaje_prueba_iniciada(
                    prueba.a_dict(EstadoPrueba.ACTIVA, None), self._conversion.tipo
                )
                self._anunciada = True
                self._publicar(self._anuncio)
                for retenida in self._retenidas:
                    self._publicar(retenida)
                self._retenidas = []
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
        if self._anunciada:
            self._publicar(mensaje_prueba_terminada(prueba.a_dict(estado, fin)))
        self._limpiar_conversion()

        tarea = self._tarea
        self._tarea = None
        if tarea is not None and tarea is not asyncio.current_task() and not tarea.done():
            tarea.cancel()

        advertencias: list[str] = []
        if enviar_detener:
            respuesta, reenviado = await self._enviar_comando("detener", TIMEOUT_DETENER_S, prueba.id)
            if not _confirma_detener(respuesta, reenviado):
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
        self._comprobar_procedimiento()

        self._ocupado = True
        try:
            origen = self._info.origen
            respuesta = await self._medir_vacio()
            # Con contexto, el vacío se guarda como cero antes de tocar el estado (503 si falla)
            cero_id = None
            if self._contexto is not None:
                cero_id = await self._guardar_cero(origen, "tara", respuesta)
            self._ultima_tara = self._ahora()
            self._ultimo_vacio = {
                "vacio_crudo": dict(respuesta.vacio_crudo),
                "lecturas": respuesta.lecturas,
            }
            resultado = {
                "resultado": "terminado",
                "ultima_tara": self._ultima_tara.isoformat(),
                "vacio_crudo": dict(respuesta.vacio_crudo),
                "lecturas": respuesta.lecturas,
            }
            # Siempre presente (REST v1.2): `None` si no hay contexto de calibración
            resultado["cero_id"] = cero_id
            return resultado
        finally:
            self._ocupado = False

    async def _medir_vacio(self) -> Respuesta:
        """Pide al dispositivo el vacío (`LECTURAS_TARA` lecturas). Devuelve la respuesta validada
        o lanza 504 (sin confirmación) o 502 (rechazo o vacío inválido). No cambia el estado."""
        respuesta, _ = await self._enviar_comando("tarar", TIMEOUT_TARA_S, lecturas=LECTURAS_TARA)
        if respuesta is None:
            raise ErrorDominio("dispositivo_sin_respuesta", "El dispositivo no confirmó la tara", 504)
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
        return respuesta

    async def vacio_posterior(self, prueba_id: str) -> dict:
        """Mide el vacío al terminar una prueba y lo guarda como cero `posterior_prueba` (RF-04).

        No cambia la última tara ni el último vacío. Una prueba solo admite un vacío posterior.
        """
        if self._activa is not None:
            raise ErrorDominio(
                "prueba_activa", "No se puede tarar durante una prueba", 409, self._activa.id
            )
        if self._ocupado:
            raise ErrorDominio("operacion_en_curso", "Hay otra operación en curso", 409)
        if self._dispositivo is None:
            raise ErrorDominio("dispositivo_no_conectado", "El dispositivo no está conectado", 409)
        self._comprobar_procedimiento()

        self._ocupado = True
        try:
            try:
                prueba = await asyncio.to_thread(self._repo.obtener, prueba_id)
            except Exception as error:  # noqa: BLE001 - se traduce a un error de dominio
                logger.warning("No se pudo consultar la prueba (%s)", type(error).__name__)
                raise ErrorDominio(
                    "postgres_no_disponible",
                    "No se pudo consultar la prueba en la base de datos",
                    503,
                ) from None
            if prueba is None:
                raise ErrorDominio("prueba_no_encontrada", "No existe una prueba con ese id", 404)
            if prueba["estado"] == EstadoPrueba.ACTIVA.value:
                raise ErrorDominio(
                    "prueba_activa", "La prueba aún está en curso", 409, prueba["id"]
                )
            if prueba["cero_id"] is None:
                raise ErrorDominio(
                    "prueba_sin_cero", "La prueba no tiene un cero de referencia", 409
                )
            if prueba["vacio_posterior_id"] is not None:
                raise ErrorDominio(
                    "vacio_ya_registrado", "La prueba ya tiene su vacío posterior", 409
                )
            # El cero se guarda siempre con el contexto de calibración (main.py lo pasa siempre)
            if self._contexto is None:
                raise RuntimeError("vacio_posterior necesita el contexto de calibración")

            respuesta = await self._medir_vacio()
            cero_id = await self._guardar_cero(prueba["origen"], "posterior_prueba", respuesta)
            try:
                await asyncio.to_thread(self._repo.asociar_vacio_posterior, prueba["id"], cero_id)
            except Exception as error:  # noqa: BLE001 - se traduce a un error de dominio
                logger.warning("No se pudo asociar el vacío posterior (%s)", type(error).__name__)
                raise ErrorDominio(
                    "postgres_no_disponible",
                    "No se pudo asociar el vacío posterior a la prueba",
                    503,
                ) from None
            return {
                "prueba": {
                    "id": prueba["id"],
                    "cero_id": prueba["cero_id"],
                    "cero_usado": "promedio",
                    "vacio_posterior_id": cero_id,
                },
                "cero_id": cero_id,
                "vacio_crudo": dict(respuesta.vacio_crudo),
                "lecturas": respuesta.lecturas,
            }
        finally:
            self._ocupado = False

    async def capturar(self, duracion_s: float = CAPTURA_S) -> Captura:
        """Adquiere muestras crudas durante `duracion_s` segundos sin crear registro (RF-10, RF-11).

        Usa las mismas guardas que `tarar`. Envía `iniciar` con un UUID propio, espera la
        duración, deja la captura cerrada **antes** de enviar `detener` y comprueba que el
        dispositivo siga conectado (si se desconectó, `dispositivo_no_conectado`).
        """
        if self._activa is not None:
            raise ErrorDominio(
                "prueba_activa", "No se puede capturar durante una prueba", 409, self._activa.id
            )
        if self._ocupado:
            raise ErrorDominio("operacion_en_curso", "Hay otra operación en curso", 409)
        conn = self._dispositivo
        if conn is None:
            raise ErrorDominio("dispositivo_no_conectado", "El dispositivo no está conectado", 409)

        self._ocupado = True
        try:
            info = self._info
            captura_id = str(uuid.uuid4())
            # Seguimiento solo para contar: una captura no tiene condición ni registro
            seguimiento = SeguimientoPrueba(
                id=captura_id,
                condicion=0,
                duracion_s=duracion_s,
                inicio=self._ahora(),
                origen=info.origen,
                calibracion=calibracion_para(info.origen),
                firmware=info.firmware,
                contrato=info.contrato,
            )
            self._captura_muestras = []
            self._captura_t_ms = []
            self._captura = seguimiento
            respuesta, _ = await self._enviar_comando("iniciar", TIMEOUT_INICIAR_S, captura_id)
            if respuesta is None or respuesta.resultado != "aceptado":
                self._captura = None
                if respuesta is None:
                    # RF-06c: igual que en una prueba, `detener` sin esperar
                    await self._detener_sin_esperar(captura_id)
                    raise ErrorDominio(
                        "dispositivo_sin_respuesta",
                        "El dispositivo no confirmó el inicio de la captura",
                        504,
                    )
                raise ErrorDominio(
                    "dispositivo_rechazo",
                    "El dispositivo rechazó el inicio de la captura",
                    502,
                )

            await asyncio.sleep(duracion_s)
            self._captura = None
            if self._dispositivo is not conn:
                raise ErrorDominio(
                    "dispositivo_no_conectado",
                    "El dispositivo se desconectó durante la captura",
                    409,
                )
            respuesta, reenviado = await self._enviar_comando("detener", TIMEOUT_DETENER_S, captura_id)
            if not _confirma_detener(respuesta, reenviado):
                logger.warning("El dispositivo no confirmó el fin de la captura")

            return Captura(
                id=captura_id,
                muestras=self._captura_muestras,
                t_ms=self._captura_t_ms,
                contadores=seguimiento.contadores.a_dict(seguimiento.frecuencia_hz()),
            )
        finally:
            self._captura = None
            self._ocupado = False

    async def arrancar(self) -> None:
        """Marca como `interrumpida` las pruebas que quedaron `activa` por un reinicio."""
        try:
            n = await asyncio.to_thread(self._repo.cerrar_huerfanas)
            logger.info("Pruebas huérfanas marcadas como interrumpidas: %s", n)
        except Exception:  # noqa: BLE001 - el arranque no debe fallar por la base de datos
            logger.warning("No se pudieron revisar las pruebas huérfanas al arrancar")
