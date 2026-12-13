"""Servicio de calibración de SwayScan (spec 003, plan §3.2, §3.4; RF-09 a RF-31).

Orquesta el procedimiento (`Procedimiento`) sobre `ServicioPruebas.capturar`, aplica las reglas de
captura y de aceptación de `app.analysis` y guarda la calibración con `RepoCalibraciones`. Lo puro
(ajuste, métricas, criterios) vive en `app.analysis`; aquí solo hay guardas, I/O y estado.

Mientras hay un procedimiento, `ServicioPruebas` bloquea `iniciar`, `tarar` y `vacio_posterior`
(plan §3.4). Solo se guardan el peso de referencia y la incertidumbre de la persona, nunca su identidad.
"""

import asyncio
import logging
import math
import time
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Protocol

from app.acquisition.servicio import CAPTURA_S, Captura, ServicioPruebas
from app.analysis.ajuste import ErrorAjuste, PuntoAjuste, ajustar
from app.analysis.capturas import (
    celdas_sin_respuesta,
    deriva_kg,
    dispersion_total_kg,
    motivos_captura,
    resumir_captura,
)
from app.analysis.cero import cero_efectivo
from app.analysis.conversion import Modelo
from app.analysis.evaluacion import (
    PuntoMedida,
    evaluar_criterios,
    metricas_persona,
    metricas_posicion,
    resumen_grupo,
)
from app.analysis.geometria import (
    CELDAS,
    POSICIONES_AJUSTE,
    POSICIONES_RAPIDA,
    POSICIONES_VALIDACION,
    SEMILADO_MM,
    SOFTWARE_AJUSTE,
    TIPO_MODELO,
    Posicion,
    Umbrales,
    posicion_por_id,
)
from app.domain.errores import ErrorDominio
from app.domain.procedimiento import (
    POSICION_PERSONA,
    Paso,
    Procedimiento,
    pasos_calibracion,
    pasos_validacion_rapida,
)

logger = logging.getLogger(__name__)

ORIGENES = ("real", "simulado")
PESAS = ("20lb", "10lb")
COORDENADAS = {
    "texto": "Origen en el centro de los 4 apoyos; +x hacia C1/C2, +y hacia C2/C3 (AP = y, ML = x).",
    "semilado_mm": SEMILADO_MM,
    "apoyos": {"C1": [SEMILADO_MM, -SEMILADO_MM], "C2": [SEMILADO_MM, SEMILADO_MM],
               "C3": [-SEMILADO_MM, SEMILADO_MM], "C4": [-SEMILADO_MM, -SEMILADO_MM]},
}
# Campos de la ficha que se muestran en el detalle de la calibración (plan §3.2 "Ficha")
CAMPOS_FICHA = (
    "coordenadas",
    "posiciones",
    "pesas",
    "sensibilidad_aprox",
    "modelo",
    "umbrales",
    "metricas",
    "criterios_fallidos",
    "persona",
    "rechazos",
    "duracion_ajuste_s",
)


class RepoCalibraciones(Protocol):
    """Repositorio de calibraciones (plan 003 §3.4). Síncrono: se llama con `asyncio.to_thread`."""

    def contexto(self, origen: str) -> dict:
        """`{"vigente", "validacion", "cero"}` del origen; ver plan §3.4."""
        ...

    def crear_cero(
        self, origen: str, fuente: str, valores: dict, lecturas: int, dispersion: dict | None
    ) -> tuple[str, datetime]: ...

    def crear_calibracion(self, origen: str, firmware: str, ficha: dict) -> tuple[str, int, datetime]:
        """Inserta la calibración `en_curso` y devuelve (id, versión, creada_en)."""
        ...

    def guardar_calibracion(
        self, id: str, estado: str, motivo: str | None, ficha: dict, capturas: list[dict]
    ) -> dict:
        """Una transacción; si `aceptada`, pasa a ser la vigente del origen. Devuelve la fila."""
        ...

    def crear_validacion(self, calibracion_id: str, origen: str, ficha: dict) -> tuple[str, datetime]: ...

    def guardar_validacion(
        self, id: str, estado: str, resultado: str | None, ficha: dict, capturas: list[dict]
    ) -> dict:
        """Guarda la validación; si hay resultado, fija `en_duda` de la calibración. Devuelve la fila."""
        ...

    def obtener_calibracion(self, id: str, incluir_crudos: bool) -> dict | None: ...

    def listar_calibraciones(self) -> list[dict]: ...

    def retirar_calibracion(self, id: str, motivo: str) -> dict | None: ...

    def obtener_validacion(self, id: str) -> dict | None: ...

    def listar_validaciones(self) -> list[dict]: ...

    def cerrar_huerfanas(self) -> tuple[int, int]:
        """Pasa las calibraciones y validaciones `en_curso` a `incompleta`; devuelve cuántas fueron."""
        ...


class _Sesion:
    """Procedimiento en curso. `ServicioPruebas` lo usa como procedimiento bloqueante (`interrumpir`)."""

    def __init__(
        self,
        owner: "ServicioCalibracion",
        tipo: str,
        id: str,
        procedimiento: Procedimiento,
        origen: str,
        firmware: str,
        ficha: dict,
        sensibilidad: dict[str, float],
        masas: dict[str, float],
        inicio_s: float,
        modelo: Modelo | None = None,
        calibracion_id: str | None = None,
    ):
        self._owner = owner
        self.tipo = tipo  # "calibracion" | "validacion_rapida"
        self.id = id
        self.procedimiento = procedimiento
        self.origen = origen
        self.firmware = firmware
        self.ficha = ficha  # ficha base; los rechazos se añaden al guardar
        self.sensibilidad = sensibilidad  # sensibilidad para dispersión y deriva
        self.masas = masas  # masa verificada por pesa
        self.inicio_s = inicio_s
        self.modelo = modelo
        self.calibracion_id = calibracion_id
        self.rechazos: list[dict] = []

    @property
    def tipo_repo(self) -> str:
        return "calibracion" if self.tipo == "calibracion" else "validacion"

    async def interrumpir(self, motivo: str) -> None:
        """Llamado por `ServicioPruebas` al desconectarse el dispositivo. Idempotente."""
        await self._owner._terminar_incompleta(self, motivo)


def _numero_finito(valor) -> bool:
    return isinstance(valor, (int, float)) and not isinstance(valor, bool) and math.isfinite(valor)


def _validar_sensibilidad(sensibilidad) -> dict[str, float]:
    """Sensibilidad aproximada: C1..C4 finitas y distintas de 0 (RF-02, 422 si no)."""
    if not isinstance(sensibilidad, Mapping) or set(sensibilidad) != set(CELDAS):
        raise ErrorDominio("sensibilidad_invalida", "La sensibilidad debe tener C1..C4", 422)
    valores: dict[str, float] = {}
    for celda in CELDAS:
        valor = sensibilidad[celda]
        if not _numero_finito(valor) or valor == 0:
            raise ErrorDominio("sensibilidad_invalida", f"Sensibilidad de {celda} no válida", 422)
        valores[celda] = float(valor)
    return valores


def _validar_pesas(pesas) -> dict[str, float]:
    """Masas verificadas de `20lb` y `10lb`: finitas y mayores que 0 (422 si no)."""
    if not isinstance(pesas, Mapping) or set(pesas) != set(PESAS):
        raise ErrorDominio("pesas_invalidas", "Hacen falta las pesas 20lb y 10lb", 422)
    masas: dict[str, float] = {}
    for pesa in PESAS:
        masa = pesas[pesa]
        if not _numero_finito(masa) or masa <= 0:
            raise ErrorDominio("pesas_invalidas", f"Masa de {pesa} no válida", 422)
        masas[pesa] = float(masa)
    return masas


def _posicion_json(posicion: str | None) -> dict | None:
    """Posición como objeto REST (`null` para la persona)."""
    if posicion is None or posicion == POSICION_PERSONA:
        return None
    pos = posicion_por_id(posicion)
    return {"id": pos.id, "x_mm": pos.x_mm, "y_mm": pos.y_mm}


def _indicacion(paso: Paso) -> str:
    """Texto en español que se muestra a la persona para cada paso."""
    if paso.posicion == POSICION_PERSONA:
        if paso.tipo == "carga":
            return "Persona de pie, quieta sobre la plataforma"
        return "Plataforma vacía, sin persona"
    pos = posicion_por_id(paso.posicion)
    if paso.tipo == "carga":
        return f"Coloque la pesa {paso.pesa} en {pos.id} (x={pos.x_mm:.0f} mm, y={pos.y_mm:.0f} mm)"
    if paso.tipo == "vacio_post":
        return f"Retire la pesa y deje la plataforma vacía (tras {pos.id})"
    return f"Deje la plataforma vacía (antes de {pos.id})"


def _posiciones_ficha(posiciones: tuple[Posicion, ...]) -> list[dict]:
    return [{"id": p.id, "x_mm": p.x_mm, "y_mm": p.y_mm, "pesa": p.pesa, "grupo": p.grupo} for p in posiciones]


def _iso(valor) -> str | None:
    return valor.isoformat() if isinstance(valor, datetime) else None


def _muestras_por_celda(captura: Captura) -> dict[str, list[int]]:
    return {c: [muestra[c] for muestra in captura.muestras] for c in CELDAS}


def _registro_captura(
    paso: Paso,
    captura: Captura,
    resumen,
    dispersion: float,
    masa: float | None,
    deriva: float | None,
    peso_referencia_kg: float | None,
    incertidumbre_kg: float,
) -> dict:
    """Captura válida tal como se guarda en la ficha (con las muestras crudas, RF-01)."""
    registro = {
        "id": captura.id,
        "paso": paso.id,
        "posicion": paso.posicion,
        "pesa": paso.pesa,
        "masa_verificada_kg": masa,
        "media": dict(resumen.media),
        "desviacion": dict(resumen.desviacion),
        "lecturas": resumen.n,
        "dispersion_kg": dispersion,
        "deriva_kg": deriva,
        "muestras": _muestras_por_celda(captura),
    }
    if peso_referencia_kg is not None:
        registro["peso_referencia_kg"] = peso_referencia_kg
        registro["incertidumbre_kg"] = incertidumbre_kg
    return registro


def _vista_captura(captura: dict, incluir_crudos: bool) -> dict:
    """Captura para la API: sin `muestras` salvo que se pidan los crudos."""
    vista = {clave: valor for clave, valor in captura.items() if clave != "muestras"}
    if incluir_crudos:
        vista["muestras"] = captura.get("muestras", {})
    return vista


class ServicioCalibracion:
    """Calibración y validación rápida: guardas, procedimiento, cálculo y persistencia (plan 003 §3.2)."""

    def __init__(
        self,
        servicio: ServicioPruebas,
        repo: RepoCalibraciones,
        reloj=time.monotonic,
        ahora=lambda: datetime.now(UTC),
        umbrales: Umbrales | None = None,
    ):
        self._servicio = servicio
        self._repo = repo
        self._reloj = reloj
        self._ahora = ahora
        self._umbrales = umbrales if umbrales is not None else Umbrales()
        self._sesion: _Sesion | None = None
        self._reservado = False  # un inicio en curso (antes del primer await) también cuenta
        self._cerrados: set[str] = set()  # ids de procedimientos terminados (RF-15: no se reanudan)
        self._pendientes: dict[str, tuple] = {}  # id -> (tipo, id, estado, extra, ficha, capturas)

    # ----- Utilidades de acceso -----

    async def _consultar(self, funcion, *args):
        """Lee del repositorio. Cualquier fallo es `postgres_no_disponible` (503)."""
        try:
            return await asyncio.to_thread(funcion, *args)
        except ErrorDominio:
            raise
        except Exception as error:  # noqa: BLE001 - se traduce a error de dominio
            logger.warning("Fallo de PostgreSQL en calibración (%s)", type(error).__name__)
            raise ErrorDominio(
                "postgres_no_disponible", "No se pudo consultar la base de datos", 503
            ) from None

    def _comprobar_dispositivo(self) -> dict:
        """Dispositivo conectado y sin prueba activa. Devuelve la parte `dispositivo` del estado."""
        estado = self._servicio.estado()
        if not estado["dispositivo"]["conectado"]:
            raise ErrorDominio("dispositivo_no_conectado", "El dispositivo no está conectado", 409)
        activa = estado["prueba_activa"]
        if activa is not None:
            raise ErrorDominio("prueba_activa", "Ya hay una prueba en curso", 409, activa["id"])
        return estado["dispositivo"]

    def _comprobar_libre(self) -> None:
        if self._sesion is not None or self._reservado:
            raise ErrorDominio(
                "procedimiento_en_curso", "Hay un procedimiento de calibración en curso", 409
            )

    def _sesion_activa(self, procedimiento_id: str, tipo: str | None = None) -> _Sesion:
        """Sesión activa con ese id (y, si se indica, de ese `tipo`); 409 si ya terminó y 404 si no existe."""
        if (
            self._sesion is not None
            and self._sesion.id == procedimiento_id
            and (tipo is None or self._sesion.tipo == tipo)
        ):
            return self._sesion
        if procedimiento_id in self._cerrados:
            raise ErrorDominio("procedimiento_no_activo", "El procedimiento ya no está activo", 409)
        raise ErrorDominio("procedimiento_no_encontrado", "No existe un procedimiento con ese id", 404)

    def _liberar(self, sesion: _Sesion) -> None:
        """Cierra la sesión en memoria: libera el servicio de pruebas y recuerda su id."""
        if self._sesion is sesion:
            self._sesion = None
        self._servicio.liberar(sesion)
        self._cerrados.add(sesion.id)

    def _escribir(self, sesion_tipo: str, id: str, estado: str, extra, ficha: dict, capturas: list[dict]) -> dict:
        """Escribe el resultado final en el repositorio (síncrono)."""
        if sesion_tipo == "calibracion":
            return self._repo.guardar_calibracion(id, estado, extra, ficha, capturas)
        return self._repo.guardar_validacion(id, estado, extra, ficha, capturas)

    async def _guardar_final(self, sesion: _Sesion, estado: str, extra, ficha: dict) -> dict:
        """Guarda una calibración o validación terminada. Si PostgreSQL falla, queda pendiente (503)."""
        ficha = {**ficha, "rechazos": list(sesion.rechazos)}
        capturas = [dict(c) for c in sesion.procedimiento.capturas.values()]
        try:
            fila = await asyncio.to_thread(
                self._escribir, sesion.tipo_repo, sesion.id, estado, extra, ficha, capturas
            )
        except Exception as error:  # noqa: BLE001 - el resultado se conserva para reintentarlo
            logger.warning("No se pudo guardar el resultado de la calibración (%s)", type(error).__name__)
            self._pendientes[sesion.id] = (sesion.tipo_repo, estado, extra, ficha, capturas)
            self._liberar(sesion)
            raise ErrorDominio(
                "calibracion_no_guardada", "El resultado no se pudo guardar en la base de datos", 503
            ) from None
        self._liberar(sesion)
        return fila

    async def _terminar_incompleta(self, sesion: _Sesion, motivo: str | None) -> dict | None:
        """Cierra un procedimiento a mitad (abandono o desconexión) guardando lo capturado. Idempotente."""
        if self._sesion is not sesion:
            return None
        ficha = {**sesion.ficha, "rechazos": list(sesion.rechazos)}
        capturas = [dict(c) for c in sesion.procedimiento.capturas.values()]
        extra = motivo if sesion.tipo == "calibracion" else None
        self._liberar(sesion)
        try:
            return await asyncio.to_thread(
                self._escribir, sesion.tipo_repo, sesion.id, "incompleta", extra, ficha, capturas
            )
        except Exception as error:  # noqa: BLE001 - al cerrar no se propaga el fallo
            logger.warning("No se pudo guardar la calibración incompleta (%s)", type(error).__name__)
            return None

    # ----- Descripción del procedimiento -----

    def procedimiento_descripcion(self) -> dict:
        """Coordenadas, posiciones, umbrales y modelo de la calibración (GET /calibraciones/procedimiento)."""
        return {
            "coordenadas": COORDENADAS,
            "captura_s": CAPTURA_S,
            "posiciones": {
                "ajuste": _posiciones_ficha(POSICIONES_AJUSTE),
                "validacion": _posiciones_ficha(POSICIONES_VALIDACION),
                "rapida": ["A5", "A3", "A7"],
            },
            "pesas": list(PESAS),
            "umbrales": self._umbrales.a_dict(),
            "modelo": TIPO_MODELO,
        }

    def _vista_procedimiento(self, sesion: _Sesion) -> dict:
        """Objeto `procedimiento` de la API (plan §3.2)."""
        p = sesion.procedimiento
        sig = p.siguiente()
        return {
            "id": sesion.id,
            "tipo": sesion.tipo,
            "estado": "terminado" if p.completo else "en_curso",
            "completados": p.completados,
            "total": p.total,
            "siguiente_paso": None
            if sig is None
            else {
                "id": sig.id,
                "tipo": sig.tipo,
                "posicion": _posicion_json(sig.posicion),
                "pesa": sig.pesa,
                "indicacion": _indicacion(sig),
            },
        }

    # ----- Calibración -----

    async def iniciar_calibracion(self, sensibilidad_aprox: dict, pesas: dict) -> dict:
        """Empieza la calibración: fila `en_curso`, procedimiento de 45 pasos y bloqueo del servicio."""
        sens = _validar_sensibilidad(sensibilidad_aprox)
        masas = _validar_pesas(pesas)
        dispositivo = self._comprobar_dispositivo()
        self._comprobar_libre()

        self._reservado = True
        try:
            origen, firmware = dispositivo["origen"], dispositivo["firmware"]
            ficha = {
                "coordenadas": COORDENADAS,
                "posiciones": _posiciones_ficha(POSICIONES_AJUSTE + POSICIONES_VALIDACION),
                "pesas": {pesa: {"masa_verificada_kg": masas[pesa]} for pesa in PESAS},
                "sensibilidad_aprox": sens,
                "umbrales": self._umbrales.a_dict(),
                "modelo": None,
                "metricas": None,
                "criterios_fallidos": [],
                "persona": None,
                "rechazos": [],
                "duracion_ajuste_s": None,
            }
            cal_id, _, _ = await self._consultar(self._repo.crear_calibracion, origen, firmware, ficha)
            sesion = _Sesion(
                self, "calibracion", cal_id, Procedimiento("calibracion", pasos_calibracion()),
                origen, firmware, ficha, sens, masas, self._reloj(),
            )
            self._sesion = sesion
            self._servicio.bloquear(sesion)
        finally:
            self._reservado = False
        return {"procedimiento": self._vista_procedimiento(sesion)}

    async def capturar(
        self,
        procedimiento_id: str,
        paso_id: str,
        peso_referencia_kg: float | None = None,
        incertidumbre_kg: float = 0.1,
        tipo: str | None = None,
    ) -> dict:
        """Adquiere el paso siguiente, aplica las reglas de captura y, al completarse, calcula y guarda."""
        sesion = self._sesion_activa(procedimiento_id, tipo)
        paso = sesion.procedimiento.siguiente()
        if paso is None or paso.id != paso_id:
            esperado = None if paso is None else paso.id
            raise ErrorDominio("paso_inesperado", f"Se esperaba el paso {esperado}", 409)
        es_persona_carga = paso.posicion == POSICION_PERSONA and paso.tipo == "carga"
        if es_persona_carga and (
            peso_referencia_kg is None or not _numero_finito(peso_referencia_kg) or peso_referencia_kg <= 0
        ):
            raise ErrorDominio("peso_referencia_requerido", "Hace falta el peso de referencia de la persona", 422)

        try:
            captura = await self._servicio.capturar(CAPTURA_S)
        except ErrorDominio as error:
            if error.codigo == "dispositivo_no_conectado":
                await sesion.interrumpir("dispositivo_no_conectado")
            raise
        if self._sesion is not sesion:
            raise ErrorDominio("procedimiento_no_activo", "El procedimiento ya no está activo", 409)

        resumen = resumir_captura(captura.muestras)
        dispersion = dispersion_total_kg(captura.muestras, sesion.sensibilidad)
        limite_dispersion = None
        if es_persona_carga and peso_referencia_kg is not None:
            # D-010: una persona de pie se balancea; su estabilidad se mide en % de su peso de referencia
            limite_dispersion = self._umbrales.persona_dispersion_pct / 100 * peso_referencia_kg
        motivos = motivos_captura(resumen, dispersion, self._umbrales, limite_dispersion)
        deriva = None
        if paso.tipo == "vacio_post":
            ant = sesion.procedimiento.capturas[f"{paso.posicion}:vacio_ant"]["media"]
            deriva = deriva_kg(ant, resumen.media, sesion.sensibilidad)
            if abs(deriva) > self._umbrales.deriva_kg:
                motivos.append("deriva_excesiva")

        vista = {
            "paso": paso.id,
            "valida": not motivos,
            "motivos": motivos,
            "lecturas": resumen.n,
            "media": dict(resumen.media),
            "desviacion": dict(resumen.desviacion),
            "dispersion_kg": dispersion,
            "deriva_kg": deriva,
        }
        if motivos:
            sesion.rechazos.append({"paso": paso.id, "motivos": motivos, "en": self._ahora().isoformat()})
            if deriva is not None and abs(deriva) > self._umbrales.deriva_kg:
                # El vacío posterior no es fiable: la posición se repite desde su vacío anterior
                sesion.procedimiento.reiniciar_posicion(paso.posicion)
            return {"captura": vista, "procedimiento": self._vista_procedimiento(sesion), "resultado": None}

        masa = sesion.masas.get(paso.pesa) if paso.pesa else None
        registro = _registro_captura(
            paso, captura, resumen, dispersion, masa, deriva,
            peso_referencia_kg if es_persona_carga else None, incertidumbre_kg,
        )
        sesion.procedimiento.registrar(paso.id, registro)

        resultado = None
        if sesion.procedimiento.completo:
            if sesion.tipo == "calibracion":
                resultado = await self._finalizar_calibracion(sesion)
            else:
                resultado = await self._finalizar_validacion(sesion)
        return {"captura": vista, "procedimiento": self._vista_procedimiento(sesion), "resultado": resultado}

    def _cero_y_carga(self, caps: dict, posicion: str) -> tuple[dict, dict]:
        """Cero efectivo de la posición (media de sus dos vacíos) y media de su carga."""
        cero, _ = cero_efectivo(caps[f"{posicion}:vacio_ant"]["media"], caps[f"{posicion}:vacio_post"]["media"])
        return cero, caps[f"{posicion}:carga"]["media"]

    def _fila_medida(self, caps: dict, pos: Posicion, masa: float, modelo: Modelo) -> dict:
        cero, carga = self._cero_y_carga(caps, pos.id)
        punto = PuntoMedida(pos.id, pos.x_mm, pos.y_mm, masa, carga, cero)
        return metricas_posicion(punto, modelo, self._umbrales)

    async def _finalizar_calibracion(self, sesion: _Sesion) -> dict:
        """Ajusta el modelo, calcula métricas y criterios, y guarda la calibración terminada."""
        inicio_ajuste = self._reloj()  # RNF-02: solo ajuste y métricas, no el procedimiento
        caps = sesion.procedimiento.capturas
        umbr = self._umbrales
        sens = sesion.sensibilidad
        puntos: list[PuntoAjuste] = []
        deltas: list[dict[str, float]] = []
        for pos in POSICIONES_AJUSTE:
            cero, carga = self._cero_y_carga(caps, pos.id)
            delta = {c: carga[c] - cero[c] for c in CELDAS}
            deltas.append(delta)
            puntos.append(PuntoAjuste(pos.id, pos.x_mm, pos.y_mm, sesion.masas[pos.pesa], delta))

        base = dict(sesion.ficha)
        sin_respuesta = celdas_sin_respuesta(deltas, sens, umbr.celda_sin_respuesta_kg)
        modelo: Modelo | None = None
        metricas = None
        persona = None
        if sin_respuesta:
            criterios = [
                {
                    "criterio": "celda_no_responde",
                    "posicion": None,
                    "celda": celda,
                    "valor": max(abs(d[celda] / sens[celda]) for d in deltas),
                    "umbral": umbr.celda_sin_respuesta_kg,
                    "exceso": None,
                }
                for celda in sin_respuesta
            ]
            for criterio in criterios:
                criterio["exceso"] = criterio["valor"] - criterio["umbral"]
        else:
            try:
                modelo = ajustar(puntos)
            except ErrorAjuste:
                criterios = [
                    {"criterio": "ajuste_no_posible", "posicion": None, "celda": None,
                     "valor": None, "umbral": None, "exceso": None}
                ]
            else:
                filas_ajuste = [self._fila_medida(caps, p, sesion.masas[p.pesa], modelo) for p in POSICIONES_AJUSTE]
                filas_validacion = [
                    self._fila_medida(caps, p, sesion.masas[p.pesa], modelo) for p in POSICIONES_VALIDACION
                ]
                cero_p, carga_p = self._cero_y_carga(caps, POSICION_PERSONA)
                cap_p = caps[f"{POSICION_PERSONA}:carga"]
                persona = metricas_persona(
                    carga_p,
                    cero_p,
                    caps[f"{POSICION_PERSONA}:vacio_ant"]["media"],
                    caps[f"{POSICION_PERSONA}:vacio_post"]["media"],
                    cap_p["peso_referencia_kg"],
                    cap_p["incertidumbre_kg"],
                    modelo,
                    umbr,
                )
                metricas = {
                    "ajuste": filas_ajuste,
                    "validacion": filas_validacion,
                    "resumen": {
                        "ajuste": resumen_grupo(filas_ajuste),
                        "validacion": resumen_grupo(filas_validacion),
                    },
                }
                criterios = evaluar_criterios(filas_validacion, persona, umbr)

        estado = "rechazada" if criterios else "aceptada"
        motivo = criterios[0]["criterio"] if criterios else None
        ficha = {
            **base,
            "duracion_ajuste_s": self._reloj() - inicio_ajuste,
            "modelo": None
            if modelo is None
            else {"tipo": TIPO_MODELO, "parametros": modelo.a_dict(), "software_ajuste": SOFTWARE_AJUSTE},
            "metricas": metricas,
            "criterios_fallidos": criterios,
            "persona": persona,
        }
        fila = await self._guardar_final(sesion, estado, motivo, ficha)
        return self._vista_calibracion(fila, incluir_crudos=False)

    def _vista_calibracion(self, fila: dict, incluir_crudos: bool) -> dict:
        """Calibración para la API: columnas de la fila más campos de la ficha (plan §3.2)."""
        ficha = fila.get("ficha") or {}
        vista = {
            "id": fila["id"],
            "version": fila.get("version"),
            "creada_en": _iso(fila.get("creada_en")),
            "terminada_en": _iso(fila.get("terminada_en")),
            "origen": fila["origen"],
            "firmware": fila.get("firmware"),
            "estado": fila["estado"],
            "motivo": fila.get("motivo"),
            "vigente": bool(fila.get("vigente")),
            "en_duda": bool(fila.get("en_duda")),
            "reemplazada": fila.get("reemplazada_en") is not None,
            "reemplazada_en": _iso(fila.get("reemplazada_en")),
            "retirada_en": _iso(fila.get("retirada_en")),
            "motivo_retirada": fila.get("motivo_retirada"),
            "capturas": [_vista_captura(c, incluir_crudos) for c in fila.get("capturas", [])],
        }
        for campo in CAMPOS_FICHA:
            vista[campo] = ficha.get(campo)
        return vista

    # ----- Consulta -----

    async def listar(self) -> dict:
        """Calibraciones, más reciente primero (GET /calibraciones)."""
        filas = await self._consultar(self._repo.listar_calibraciones)
        filas = sorted(filas, key=lambda f: f["version"], reverse=True)
        return {"calibraciones": [self._resumen_calibracion(f) for f in filas]}

    def _resumen_calibracion(self, fila: dict) -> dict:
        metricas = (fila.get("ficha") or {}).get("metricas") or {}
        return {
            "id": fila["id"],
            "version": fila["version"],
            "creada_en": _iso(fila.get("creada_en")),
            "origen": fila["origen"],
            "estado": fila["estado"],
            "vigente": bool(fila.get("vigente")),
            "en_duda": bool(fila.get("en_duda")),
            "reemplazada": fila.get("reemplazada_en") is not None,
            "metricas_resumen": (metricas.get("resumen") or {}).get("validacion"),
        }

    async def detalle(self, id: str, incluir_crudos: bool) -> dict:
        """Ficha completa de una calibración (GET /calibraciones/{id}). Sin crudos salvo que se pidan."""
        fila = await self._consultar(self._repo.obtener_calibracion, id, incluir_crudos)
        if fila is None:
            raise ErrorDominio("calibracion_no_encontrada", "No existe una calibración con ese id", 404)
        return {"calibracion": self._vista_calibracion(fila, incluir_crudos)}

    async def hacer_vigente(self, calibracion_id: str) -> dict:
        """Solo una calibración `aceptada` puede ser vigente (RF-22). Lo es al guardarse como aceptada."""
        fila = await self._consultar(self._repo.obtener_calibracion, calibracion_id, False)
        if fila is None:
            raise ErrorDominio("calibracion_no_encontrada", "No existe una calibración con ese id", 404)
        if fila["estado"] != "aceptada":
            raise ErrorDominio("calibracion_no_aceptada", "Solo una calibración aceptada puede ser vigente", 409)
        return {"calibracion": self._vista_calibracion(fila, incluir_crudos=False)}

    async def estado(self) -> dict:
        """Bloque `calibracion` y `cero` de GET /estado (plan §3.2). Si PostgreSQL no responde en 1 s, degrada."""
        ahora = self._ahora()
        try:
            # Los dos orígenes en paralelo y con un único tope de 1 s (F12: GET /estado < 1 s)
            contextos = await asyncio.wait_for(
                asyncio.gather(*(asyncio.to_thread(self._repo.contexto, origen) for origen in ORIGENES)),
                1.0,
            )
            vigentes = {}
            ceros = {}
            for origen, ctx in zip(ORIGENES, contextos, strict=True):
                vigentes[origen] = self._vista_vigente(origen, ctx, ahora)
                ceros[origen] = self._vista_cero(ctx, ahora)
        except Exception:  # noqa: BLE001 - la consulta degradada no tumba GET /estado
            return {"calibracion": {"disponible": False}, "cero": None}
        return {
            "calibracion": {
                "disponible": True,
                "vigente": vigentes,
                "en_curso": self._en_curso(),
                "pendientes_de_guardar": list(self._pendientes),
            },
            "cero": ceros,
        }

    def _vista_vigente(self, origen: str, ctx: dict, ahora: datetime) -> dict | None:
        vigente = ctx["vigente"]
        if vigente is None:
            return None
        validacion = None
        if ctx["validacion"] is not None:
            val = ctx["validacion"]
            valida_hasta = val["terminada_en"] + timedelta(hours=self._umbrales.validez_validacion_h)
            validacion = {
                "id": val["id"],
                "resultado": val["resultado"],
                "fecha": _iso(val["terminada_en"]),
                "valida_hasta": _iso(valida_hasta),
                "vigente": val["resultado"] == "pasa" and ahora <= valida_hasta,
            }
        return {
            "id": vigente["id"],
            "version": vigente["version"],
            "origen": origen,
            "creada_en": _iso(vigente["creada_en"]),
            "en_duda": vigente["en_duda"],
            "validacion_rapida": validacion,
        }

    def _vista_cero(self, ctx: dict, ahora: datetime) -> dict | None:
        cero = ctx["cero"]
        if cero is None:
            return None
        return {
            "id": cero["id"],
            "creado_en": _iso(cero["creado_en"]),
            "antiguedad_s": (ahora - cero["creado_en"]).total_seconds(),
            "fuente": "tara",
        }

    def _en_curso(self) -> dict | None:
        sesion = self._sesion
        if sesion is None:
            return None
        sig = sesion.procedimiento.siguiente()
        return {"tipo": sesion.tipo, "id": sesion.id, "siguiente_paso": None if sig is None else sig.id}

    # ----- Validación rápida (RF-29 a RF-31, D-010.3) -----

    async def iniciar_validacion_rapida(self) -> dict:
        """Empieza la validación rápida (centro y diagonal C2–C4) con la vigente del origen del dispositivo."""
        dispositivo = self._comprobar_dispositivo()
        origen, firmware = dispositivo["origen"], dispositivo["firmware"]
        ctx = await self._consultar(self._repo.contexto, origen)
        vigente = ctx["vigente"]
        if vigente is None:
            raise ErrorDominio(
                "sin_calibracion_vigente", "No hay una calibración vigente para este origen", 409
            )
        self._comprobar_libre()
        cal = await self._consultar(self._repo.obtener_calibracion, vigente["id"], False)
        modelo = Modelo.desde_dict(cal["ficha"]["modelo"]["parametros"])
        masa = cal["ficha"]["pesas"]["20lb"]["masa_verificada_kg"]

        self._reservado = True
        try:
            posiciones = tuple(p for p in POSICIONES_AJUSTE if p.id in POSICIONES_RAPIDA)
            ficha = {
                "posiciones": _posiciones_ficha(posiciones),
                "pesas": {"20lb": {"masa_verificada_kg": masa}},
                "umbrales": self._umbrales.a_dict(),
                "errores": None,
                "criterios_fallidos": [],
            }
            val_id, _ = await self._consultar(self._repo.crear_validacion, vigente["id"], origen, ficha)
            sesion = _Sesion(
                self, "validacion_rapida", val_id, Procedimiento("validacion_rapida", pasos_validacion_rapida()),
                origen, firmware, ficha, modelo.sensibilidad, {"20lb": masa}, self._reloj(),
                modelo=modelo, calibracion_id=vigente["id"],
            )
            self._sesion = sesion
            self._servicio.bloquear(sesion)
        finally:
            self._reservado = False
        return {"procedimiento": self._vista_procedimiento(sesion)}

    async def _finalizar_validacion(self, sesion: _Sesion) -> dict:
        """Mide la malla rápida, aplica los criterios de validación (RF-29) y guarda el resultado."""
        filas = []
        for pid in POSICIONES_RAPIDA:
            pos = posicion_por_id(pid)
            filas.append(self._fila_medida(sesion.procedimiento.capturas, pos, sesion.masas[pos.pesa], sesion.modelo))
        criterios = evaluar_criterios(filas, None, self._umbrales)
        resultado = "falla" if criterios else "pasa"
        ficha = {
            **sesion.ficha,
            "errores": filas,
            "criterios_fallidos": criterios,
            "duracion_s": self._reloj() - sesion.inicio_s,
        }
        fila = await self._guardar_final(sesion, "terminada", resultado, ficha)
        return self._vista_validacion(fila)

    async def listar_validaciones(self) -> dict:
        """Validaciones rápidas, más recientes primero (GET /validaciones-rapidas)."""
        filas = await self._consultar(self._repo.listar_validaciones)
        filas = sorted(filas, key=lambda f: f["creada_en"], reverse=True)
        return {"validaciones": [self._vista_validacion(f) for f in filas]}

    async def detalle_validacion(self, id: str) -> dict:
        """Una validación rápida con su detalle (GET /validaciones-rapidas/{id})."""
        fila = await self._consultar(self._repo.obtener_validacion, id)
        if fila is None:
            raise ErrorDominio("validacion_no_encontrada", "No existe una validación con ese id", 404)
        return {"validacion": self._vista_validacion(fila)}

    # ----- Retirada -----

    async def retirar(self, calibracion_id: str, motivo: str) -> dict:
        """Retira una calibración vigente (RF-25). El motivo es obligatorio y no puede estar vacío."""
        if not isinstance(motivo, str) or not motivo.strip():
            raise ErrorDominio("motivo_requerido", "Hay que indicar el motivo de la retirada", 422)
        fila = await self._consultar(self._repo.obtener_calibracion, calibracion_id, False)
        if fila is None:
            raise ErrorDominio("calibracion_no_encontrada", "No existe una calibración con ese id", 404)
        if not fila["vigente"]:
            raise ErrorDominio("calibracion_no_vigente", "La calibración no está vigente", 409)
        retirada = await self._consultar(self._repo.retirar_calibracion, calibracion_id, motivo.strip())
        if retirada is None:
            raise ErrorDominio("calibracion_no_vigente", "La calibración no está vigente", 409)
        return {"calibracion": self._vista_calibracion(retirada, incluir_crudos=False)}

    # ----- Abandono e interrupción -----

    async def abandonar(
        self, procedimiento_id: str, motivo: str | None = None, tipo: str | None = None
    ) -> dict:
        """Deja el procedimiento `incompleta` y lo guarda con lo capturado. No se reanuda (RF-15)."""
        sesion = self._sesion_activa(procedimiento_id, tipo)
        fila = await self._terminar_incompleta(sesion, motivo)
        if fila is None:
            fila = {"id": sesion.id, "origen": sesion.origen, "estado": "incompleta", "motivo": motivo,
                    "ficha": sesion.ficha, "capturas": list(sesion.procedimiento.capturas.values())}
        if sesion.tipo == "calibracion":
            return {"calibracion": self._vista_calibracion(fila, incluir_crudos=False)}
        return {"validacion": self._vista_validacion(fila)}

    async def interrumpir(self, motivo: str) -> None:
        """Interrumpe el procedimiento activo (si lo hay). El servicio de pruebas lo llama al desconectarse."""
        if self._sesion is not None:
            await self._sesion.interrumpir(motivo)

    def _vista_validacion(self, fila: dict) -> dict:
        """Validación para la API (plan §3.2): `valida_hasta` solo si pasa (RF-31)."""
        ficha = fila.get("ficha") or {}
        umbrales = ficha.get("umbrales") or self._umbrales.a_dict()
        terminada = fila.get("terminada_en")
        valida_hasta = None
        if fila.get("resultado") == "pasa" and terminada is not None:
            valida_hasta = terminada + timedelta(hours=self._umbrales.validez_validacion_h)
        return {
            "id": fila["id"],
            "calibracion_id": fila.get("calibracion_id"),
            "origen": fila.get("origen"),
            "estado": fila["estado"],
            "resultado": fila.get("resultado"),
            "creada_en": _iso(fila.get("creada_en")),
            "terminada_en": _iso(terminada),
            "posiciones": ficha.get("posiciones"),
            "capturas": [_vista_captura(c, incluir_crudos=False) for c in fila.get("capturas", [])],
            "errores": ficha.get("errores"),
            "criterios_fallidos": ficha.get("criterios_fallidos"),
            "umbrales": {"peso_pct": umbrales["peso_pct"], "cop_mm": umbrales["cop_mm"]},
            "valida_hasta": _iso(valida_hasta),
        }

    # ----- Recuperación -----

    async def reintentar_pendientes(self) -> int:
        """Guarda los resultados que no pudieron guardarse. Devuelve cuántos se guardaron."""
        guardados = 0
        for id_pendiente, (tipo, estado, extra, ficha, capturas) in list(self._pendientes.items()):
            try:
                await asyncio.to_thread(self._escribir, tipo, id_pendiente, estado, extra, ficha, capturas)
            except Exception:  # noqa: BLE001 - seguirá pendiente hasta el siguiente intento
                logger.warning("Sigue sin poder guardarse la calibración %s", id_pendiente)
                continue
            del self._pendientes[id_pendiente]
            guardados += 1
        return guardados

    async def arrancar(self) -> None:
        """Al arrancar, las calibraciones y validaciones que quedaron `en_curso` pasan a `incompleta`."""
        try:
            cal, val = await asyncio.to_thread(self._repo.cerrar_huerfanas)
            logger.info("Procedimientos huérfanos marcados como incompletos: %s y %s", cal, val)
        except Exception:  # noqa: BLE001 - el arranque no debe fallar por la base de datos
            logger.warning("No se pudieron revisar los procedimientos huérfanos al arrancar")
