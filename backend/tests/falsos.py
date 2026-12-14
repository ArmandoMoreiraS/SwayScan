"""Dobles de prueba para `ServicioPruebas` (plan 002 §3.4, tareas T08 y T10).

- `RepoMemoria` implementa `RepoPruebas` en memoria (sin PostgreSQL).
- `RepoCalibracionesMemoria` implementa `RepoCalibraciones` (plan 003 §3.4) en memoria.
- `ConexionFalsa` implementa `ConexionDispositivo` y, si se le asigna un servicio, contesta
  a los comandos como lo haría el dispositivo (`auto` decide la respuesta).
"""

import asyncio
import json
import uuid
from datetime import UTC, datetime

from app.domain.mensajes_dispositivo import Presentacion


class RepoMemoria:
    """Repositorio de pruebas en memoria. `falla_crear`/`falla_cerrar` simulan PostgreSQL caído."""

    def __init__(self):
        self.registros: dict[str, dict] = {}
        self.falla_crear = False
        self.falla_cerrar = False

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
        if self.falla_crear:
            raise RuntimeError("pg caida")
        id_prueba = str(uuid.uuid4())
        inicio = datetime.now(UTC)
        self.registros[id_prueba] = {
            "id": id_prueba,
            "condicion": condicion,
            "duracion_s": duracion_s,
            "estado": "activa",
            "inicio": inicio,
            "fin": None,
            "origen": origen,
            "calibracion": calibracion,
            "firmware": firmware,
            "contrato": contrato,
            "contadores": None,
            "frecuencia_hz": None,
            "calibracion_id": calibracion_id,
            "cero_id": cero_id,
            "cero_usado": cero_usado,
            "vacio_posterior_id": None,
        }
        return id_prueba, inicio

    def obtener(self, prueba_id: str) -> dict | None:
        """Campos que lee el servicio al registrar un vacío posterior (plan 003 §3.4)."""
        registro = self.registros.get(prueba_id)
        if registro is None:
            return None
        return {
            "id": registro["id"],
            "estado": registro["estado"],
            "origen": registro["origen"],
            "cero_id": registro["cero_id"],
            "vacio_posterior_id": registro["vacio_posterior_id"],
        }

    def asociar_vacio_posterior(self, prueba_id: str, cero_id: str) -> None:
        """Guarda el vacío posterior y pone `cero_usado = "promedio"` (como el UPDATE de PostgreSQL)."""
        if self.falla_crear:
            raise RuntimeError("pg caida")
        registro = self.registros[prueba_id]
        registro["vacio_posterior_id"] = cero_id
        registro["cero_usado"] = "promedio"

    def cerrar(self, prueba_id, estado, fin, contadores, frecuencia_hz) -> None:
        if self.falla_cerrar:
            raise RuntimeError("pg caida")
        registro = self.registros[prueba_id]
        if registro["estado"] != "activa":
            return
        registro.update(
            estado=estado,
            fin=fin,
            contadores=contadores.a_dict(frecuencia_hz),
            frecuencia_hz=frecuencia_hz,
        )

    def cerrar_huerfanas(self) -> int:
        afectadas = 0
        for registro in self.registros.values():
            if registro["estado"] == "activa":
                registro["estado"] = "interrumpida"
                registro["fin"] = datetime.now(UTC)
                afectadas += 1
        return afectadas


class RepoCalibracionesMemoria:
    """Repositorio de calibraciones en memoria (plan 003 §3.4, Protocol `RepoCalibraciones`).

    Guarda los registros en diccionarios por id: `ceros`, `calibraciones` y `validaciones`.
    `falla` hace que todas las operaciones lancen `RuntimeError("pg caida")` (PostgreSQL caído);
    `falla_guardar` solo las de guardar calibración y validación. `ahora` es inyectable para
    envejecer ceros y validaciones en los tests.
    """

    def __init__(self, ahora=lambda: datetime.now(UTC)):
        self.ahora = ahora
        self.ceros: dict[str, dict] = {}
        self.calibraciones: dict[str, dict] = {}
        self.validaciones: dict[str, dict] = {}
        self.falla = False
        self.falla_guardar = False
        self._version = 0

    def _comprobar(self, guardar: bool = False) -> None:
        if self.falla or (guardar and self.falla_guardar):
            raise RuntimeError("pg caida")

    def contexto(self, origen: str) -> dict:
        self._comprobar()
        vigente = next(
            (c for c in self.calibraciones.values() if c["origen"] == origen and c["vigente"]),
            None,
        )
        validacion = None
        if vigente is not None:
            terminadas = [
                v
                for v in self.validaciones.values()
                if v["calibracion_id"] == vigente["id"] and v["terminada_en"] is not None
            ]
            if terminadas:
                ultima = max(terminadas, key=lambda v: v["terminada_en"])
                validacion = {
                    "id": ultima["id"],
                    "resultado": ultima["resultado"],
                    "terminada_en": ultima["terminada_en"],
                }
        ceros = [c for c in self.ceros.values() if c["origen"] == origen and c["fuente"] == "tara"]
        cero = max(ceros, key=lambda c: c["creado_en"], default=None)
        return {
            "vigente": None
            if vigente is None
            else {
                "id": vigente["id"],
                "version": vigente["version"],
                "en_duda": vigente["en_duda"],
                "creada_en": vigente["creada_en"],
                "modelo": ((vigente["ficha"] or {}).get("modelo") or {}).get("parametros"),
            },
            "validacion": validacion,
            "cero": None
            if cero is None
            else {
                "id": cero["id"],
                "creado_en": cero["creado_en"],
                "valores": dict(cero["valores"]),
                "lecturas": cero["lecturas"],
            },
        }

    def crear_cero(
        self, origen: str, fuente: str, valores: dict, lecturas: int, dispersion: dict | None
    ) -> tuple[str, datetime]:
        self._comprobar()
        id_cero = str(uuid.uuid4())
        creado = self.ahora()
        self.ceros[id_cero] = {
            "id": id_cero,
            "origen": origen,
            "fuente": fuente,
            "valores": dict(valores),
            "lecturas": lecturas,
            "dispersion": dispersion,
            "creado_en": creado,
        }
        return id_cero, creado

    def crear_calibracion(self, origen: str, firmware: str, ficha: dict) -> tuple[str, int, datetime]:
        self._comprobar()
        self._version += 1
        id_cal = str(uuid.uuid4())
        creada = self.ahora()
        self.calibraciones[id_cal] = {
            "id": id_cal,
            "origen": origen,
            "firmware": firmware,
            "version": self._version,
            "estado": "en_curso",
            "vigente": False,
            "en_duda": False,
            "motivo": None,
            "ficha": dict(ficha),
            "capturas": [],
            "creada_en": creada,
            "reemplazada_en": None,
            "retirada_en": None,
            "motivo_retirada": None,
        }
        return id_cal, self._version, creada

    def guardar_calibracion(
        self, id: str, estado: str, motivo: str | None, ficha: dict, capturas: list[dict]
    ) -> dict:
        self._comprobar(guardar=True)
        cal = self.calibraciones[id]
        if estado == "aceptada":
            # Una sola vigente por origen: la anterior pasa a no vigente (RF-22)
            ahora = self.ahora()
            for otra in self.calibraciones.values():
                if otra["origen"] == cal["origen"] and otra["vigente"] and otra["id"] != id:
                    otra["vigente"] = False
                    otra["reemplazada_en"] = ahora
            cal["vigente"] = True
        cal.update(estado=estado, motivo=motivo, ficha=dict(ficha), capturas=list(capturas))
        return dict(cal)

    def crear_validacion(self, calibracion_id: str, origen: str, ficha: dict) -> tuple[str, datetime]:
        self._comprobar()
        id_val = str(uuid.uuid4())
        creada = self.ahora()
        self.validaciones[id_val] = {
            "id": id_val,
            "calibracion_id": calibracion_id,
            "origen": origen,
            "estado": "en_curso",
            "resultado": None,
            "ficha": dict(ficha),
            "capturas": [],
            "creada_en": creada,
            "terminada_en": None,
        }
        return id_val, creada

    def guardar_validacion(
        self, id: str, estado: str, resultado: str | None, ficha: dict, capturas: list[dict]
    ) -> dict:
        self._comprobar(guardar=True)
        val = self.validaciones[id]
        val.update(
            estado=estado,
            resultado=resultado,
            ficha=dict(ficha),
            capturas=list(capturas),
            terminada_en=self.ahora() if resultado is not None else None,
        )
        if resultado is not None:
            # `falla` deja la calibración en duda; `pasa` la vuelve a dar por buena
            self.calibraciones[val["calibracion_id"]]["en_duda"] = resultado == "falla"
        return dict(val)

    def obtener_calibracion(self, id: str, incluir_crudos: bool) -> dict | None:
        self._comprobar()
        cal = self.calibraciones.get(id)
        if cal is None:
            return None
        copia = dict(cal)
        if not incluir_crudos:
            copia["capturas"] = [
                {k: v for k, v in captura.items() if k != "muestras"} for captura in cal["capturas"]
            ]
        return copia

    def listar_calibraciones(self) -> list[dict]:
        self._comprobar()
        return [dict(c) for c in self.calibraciones.values()]

    def retirar_calibracion(self, id: str, motivo: str) -> dict | None:
        self._comprobar()
        cal = self.calibraciones.get(id)
        if cal is None:
            return None
        cal.update(vigente=False, retirada_en=self.ahora(), motivo_retirada=motivo)
        return dict(cal)

    def obtener_validacion(self, id: str) -> dict | None:
        self._comprobar()
        val = self.validaciones.get(id)
        return None if val is None else dict(val)

    def listar_validaciones(self) -> list[dict]:
        self._comprobar()
        return [dict(v) for v in self.validaciones.values()]

    def cerrar_huerfanas(self) -> tuple[int, int]:
        self._comprobar()
        cal_afectadas = 0
        for cal in self.calibraciones.values():
            if cal["estado"] == "en_curso":
                cal["estado"] = "incompleta"
                cal_afectadas += 1
        val_afectadas = 0
        for val in self.validaciones.values():
            if val["estado"] == "en_curso":
                val["estado"] = "incompleta"
                val_afectadas += 1
        return cal_afectadas, val_afectadas


class ConexionFalsa:
    """Conexión WebSocket de mentira que guarda lo enviado.

    Si `servicio` está definido y `auto` no es None, responde a cada comando llamando a
    `servicio.procesar_mensaje` (como haría el dispositivo). `auto` puede ser `"aceptado"`,
    `"rechazado"` (con `motivo`) o `None` (no responde). El `tarar` responde `tara_resultado`
    (por defecto `"terminado"`); si es `"terminado"` y `tara_con_vacio`, añade el vacío `vacio`
    y las `lecturas` pedidas (`msg.get("lecturas", 1)`).

    Si `generador` está definido y `auto` es `"aceptado"`, tras responder a `iniciar` emite
    muestras crudas `generador(seq)` cada `intervalo_s` hasta que llegue `detener`.
    """

    def __init__(self, auto: str | None = "aceptado"):
        self.enviados: list[dict] = []
        self.cerrada: tuple | None = None
        self.servicio = None
        self.auto = auto
        self.tara_resultado: str = "terminado"
        self.tara_con_vacio: bool = True
        self.vacio: dict[str, float] = {
            "C1": 120000.4,
            "C2": -84999.6,
            "C3": 40000.2,
            "C4": -15000.1,
        }
        self.generador = None
        self.intervalo_s: float = 0.005
        self._emisores: dict[str, asyncio.Task] = {}

    async def enviar_json(self, msg: dict) -> None:
        self.enviados.append(msg)
        if msg["tipo"] == "detener":
            self._parar_emision(msg.get("prueba_id"))
        if self.servicio is not None and self.auto is not None:
            if msg["tipo"] == "tarar":
                respuesta = {
                    "tipo": "respuesta",
                    "id": msg["id"],
                    "resultado": self.tara_resultado,
                }
                if self.tara_resultado == "terminado" and self.tara_con_vacio:
                    respuesta["vacio_crudo"] = dict(self.vacio)
                    respuesta["lecturas"] = msg.get("lecturas", 1)
            else:
                respuesta = {"tipo": "respuesta", "id": msg["id"], "resultado": self.auto}
                if self.auto == "rechazado":
                    respuesta["motivo"] = "x"
            self.servicio.procesar_mensaje(json.dumps(respuesta))
            if msg["tipo"] == "iniciar" and self.auto == "aceptado" and self.generador is not None:
                prueba_id = msg["prueba_id"]
                self._emisores[prueba_id] = asyncio.create_task(self._emitir(prueba_id))

    async def _emitir(self, prueba_id: str) -> None:
        """Entrega al servicio muestras crudas hasta que la tarea se cancela (al llegar `detener`)."""
        seq = 0
        while True:
            celdas = self.generador(seq)
            self.servicio.procesar_mensaje(muestra_json_crudos(prueba_id, seq, celdas, seq * 100))
            seq += 1
            await asyncio.sleep(self.intervalo_s)

    def _parar_emision(self, prueba_id: str | None) -> None:
        tarea = self._emisores.pop(prueba_id, None)
        if tarea is not None:
            tarea.cancel()

    async def cerrar(self, codigo: int, motivo: str) -> None:
        self.cerrada = (codigo, motivo)
        for prueba_id in list(self._emisores):
            self._parar_emision(prueba_id)


def presentacion(origen: str = "simulado", contrato: str = "1.0") -> Presentacion:
    """Presentación de un dispositivo de prueba (firmware simulado, sin calibración)."""
    return Presentacion(
        contrato=contrato,
        firmware="simulador-0.1",
        origen=origen,
    )


def muestra_json_crudos(prueba_id: str, seq: int, celdas: dict, t_ms: int = 0) -> str:
    """Trama `muestra` del contrato v1.0 con las celdas crudas dadas (enteros, o decimales para
    probar que el servicio los descarta)."""
    return json.dumps(
        {
            "tipo": "muestra",
            "prueba_id": prueba_id,
            "seq": seq,
            "t_ms": t_ms,
            "origen": "simulado",
            "celdas_crudo": dict(celdas),
        }
    )


def muestra_json(prueba_id: str, seq: int, t_ms: int = 0, origen: str = "simulado") -> str:
    """Trama `muestra` del contrato v1.0 con enteros crudos constantes en las 4 celdas."""
    return json.dumps(
        {
            "tipo": "muestra",
            "prueba_id": prueba_id,
            "seq": seq,
            "t_ms": t_ms,
            "origen": origen,
            "celdas_crudo": {"C1": 1000, "C2": -1000, "C3": 2000, "C4": -2000},
        }
    )


class PublicadorFalso:
    """Publicador en memoria del stream (spec 005, T07): guarda los mensajes que recibe el servicio."""

    def __init__(self):
        self.mensajes: list[dict] = []

    def publicar(self, mensaje: dict) -> None:
        self.mensajes.append(mensaje)

    def tipos(self) -> list[str]:
        return [m["tipo"] for m in self.mensajes]
