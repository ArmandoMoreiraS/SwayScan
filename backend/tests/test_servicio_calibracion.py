"""Tests de `ServicioCalibracion`: procedimiento de calibración (spec 003, plan §3.2 y §3.4; T23).

Se escribieron antes que `app/acquisition/calibracion.py` (T23 → T25). Usan `asyncio.run(...)` (no hay
pytest-asyncio), `RepoMemoria`, `RepoCalibracionesMemoria` y `ConexionFalsa` de `falsos.py`.

**SIMULADO:** toda la señal sale de `mecanica_simulada.crudo` (cero, sensibilidades y pérdida en el centro
inventados). Las masas de las pesas son las nominales; la masa de la persona (70 kg) también es SIMULADA.
La duración de cada captura se reduce con `monkeypatch` a `calibracion_mod.CAPTURA_S` para que la suite
sea rápida; las lecturas mínimas se bajan a 10 con `Umbrales(lecturas_minimas=10)`.
"""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from falsos import ConexionFalsa, RepoCalibracionesMemoria, RepoMemoria, presentacion
from mecanica_simulada import crudo

import app.acquisition.calibracion as calibracion_mod
from app.acquisition.calibracion import ServicioCalibracion
from app.acquisition.servicio import ServicioPruebas
from app.analysis.geometria import CELDAS, Umbrales, posicion_por_id
from app.domain.errores import ErrorDominio

AHORA = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
SENS_APROX = {"C1": 21000, "C2": -19500, "C3": 22500, "C4": -20500}  # SIMULADO
PESAS = {"20lb": 9.072, "10lb": 4.536}
UMBRALES_TEST = Umbrales(lecturas_minimas=10)
MASA_PERSONA = 70.0
TOTAL_PASOS = 45


class Reloj:
    """Reloj inyectable compartido por los servicios y el repositorio."""

    def __init__(self, instante: datetime):
        self.instante = instante

    def __call__(self) -> datetime:
        return self.instante

    def avanzar(self, **tiempo) -> None:
        self.instante += timedelta(**tiempo)


class Mecanica:
    """Carga que ve la plataforma simulada (SIMULADO). `situar` la fija según el paso y resetea
    las perturbaciones; el test añade las suyas (ruido, deriva, saturación, factor de celda)."""

    def __init__(self):
        self.masa = 0.0
        self.x = 0.0
        self.y = 0.0
        self.factor = None
        self.deriva: dict[str, float] = {}
        self.ruido = 0
        self.saturar = False

    def crudos(self, seq: int) -> dict[str, int]:
        if self.saturar:
            return {c: 8388607 for c in CELDAS}
        base = crudo(masa_kg=self.masa, x_mm=self.x, y_mm=self.y, factor_celda=self.factor)
        # Ruido alterno por celda: el total en kg varía mucho entre lecturas consecutivas
        return {
            c: base[c] + self.deriva.get(c, 0) + self.ruido * (1 if (seq + k) % 2 == 0 else -1)
            for k, c in enumerate(CELDAS)
        }

    def situar(self, paso_id: str) -> None:
        """Pone la carga del paso: vacío = sin masa; carga = pesa de su posición; persona = 70 kg."""
        posicion, tipo = paso_id.split(":")
        self.deriva = {}
        self.ruido = 0
        self.saturar = False
        self.masa, self.x, self.y = 0.0, 0.0, 0.0
        if tipo != "carga":
            return
        if posicion == "P":
            self.masa, self.x, self.y = MASA_PERSONA, 10.0, -5.0
            return
        pos = posicion_por_id(posicion)
        self.masa, self.x, self.y = PESAS[pos.pesa], pos.x_mm, pos.y_mm


def _montar(mec: Mecanica | None = None, con_dispositivo: bool = True):
    """Servicios de prueba. Devuelve (servicio, repo_pruebas, repo_cal, calibracion, conexion, reloj, mec)."""
    reloj = Reloj(AHORA)
    mec = mec or Mecanica()
    repo = RepoMemoria()
    repo_cal = RepoCalibracionesMemoria(ahora=reloj)
    servicio = ServicioPruebas(repo, ahora=reloj, contexto=repo_cal)
    cal = ServicioCalibracion(servicio, repo_cal, ahora=reloj, umbrales=UMBRALES_TEST)
    conn = ConexionFalsa(auto="aceptado")
    conn.servicio = servicio
    conn.generador = mec.crudos
    conn.intervalo_s = 0.005
    if con_dispositivo:
        assert servicio.registrar_dispositivo(conn, presentacion()) is None
    return servicio, repo, repo_cal, cal, conn, reloj, mec


def sembrar_vigente(repo_cal: RepoCalibracionesMemoria, origen: str = "simulado") -> str:
    """Calibración aceptada y vigente ya guardada (para tests que no recorren el procedimiento)."""
    ficha = {
        "pesas": {"20lb": {"masa_verificada_kg": PESAS["20lb"]}, "10lb": {"masa_verificada_kg": PESAS["10lb"]}},
        "modelo": None,
    }
    cal_id, _, _ = repo_cal.crear_calibracion(origen, "simulador-0.1", ficha)
    repo_cal.guardar_calibracion(cal_id, "aceptada", None, ficha, [])
    return cal_id


async def capturar_paso(cal, proc_id: str, paso: str, mec: Mecanica, peso=None, **perturbaciones):
    """Sitúa la carga del paso, aplica las perturbaciones y captura."""
    mec.situar(paso)
    for clave, valor in perturbaciones.items():
        setattr(mec, clave, valor)
    return await cal.capturar(proc_id, paso, peso)


async def recorrer(cal, proc_id: str, mec: Mecanica, siguiente: str, hasta: str | None = None, antes=None):
    """Captura pasos desde `siguiente` hasta completar el procedimiento (o hasta que el siguiente sea `hasta`).

    `antes(paso, mec)` puede modificar la mecánica de cada paso. Devuelve la última respuesta de `capturar`.
    """
    respuesta = None
    paso = siguiente
    while paso is not None and paso != hasta:
        mec.situar(paso)
        if antes is not None:
            antes(paso, mec)
        peso = MASA_PERSONA if paso == "P:carga" else None
        respuesta = await capturar_paso(cal, proc_id, paso, mec, peso=peso)
        sig = respuesta["procedimiento"]["siguiente_paso"]
        paso = None if sig is None else sig["id"]
    return respuesta


def _codigo(error: ErrorDominio) -> str:
    return error.codigo


@pytest.fixture(autouse=True)
def captura_corta(monkeypatch):
    """Capturas de 0.15 s (≈ 30 muestras a 5 ms): la suite es rápida y sigue superando 10 lecturas."""
    monkeypatch.setattr(calibracion_mod, "CAPTURA_S", 0.15)


# ----- Inicio y guardas -----


def test_iniciar_crea_fila_en_curso_bloquea_pruebas_y_describe_45_pasos():
    async def escenario():
        servicio, _, repo_cal, cal, _, _, _ = _montar()
        respuesta = await cal.iniciar_calibracion(SENS_APROX, PESAS)
        proc = respuesta["procedimiento"]

        assert proc["tipo"] == "calibracion"
        assert proc["estado"] == "en_curso"
        assert proc["total"] == TOTAL_PASOS
        assert proc["completados"] == 0
        assert proc["siguiente_paso"]["id"] == "A1:vacio_ant"
        assert proc["siguiente_paso"]["posicion"] == {"id": "A1", "x_mm": -200, "y_mm": 200}
        assert proc["siguiente_paso"]["pesa"] is None
        assert isinstance(proc["siguiente_paso"]["indicacion"], str)

        fila = repo_cal.calibraciones[proc["id"]]
        assert fila["estado"] == "en_curso"
        assert fila["origen"] == "simulado"
        assert fila["vigente"] is False

        # El servicio de pruebas queda bloqueado mientras dura el procedimiento
        with pytest.raises(ErrorDominio) as error:
            await servicio.iniciar(1, 5.0)
        assert _codigo(error.value) == "procedimiento_en_curso"

    asyncio.run(escenario())


@pytest.mark.parametrize(
    "sensibilidad",
    [
        {"C1": 21000, "C2": -19500, "C3": 22500, "C4": 0},
        {"C1": 21000, "C2": -19500, "C3": 22500, "C4": float("nan")},
        {"C1": 21000, "C2": -19500, "C3": 22500},
    ],
)
def test_sensibilidad_invalida_da_422(sensibilidad):
    async def escenario():
        _, _, repo_cal, cal, _, _, _ = _montar()
        with pytest.raises(ErrorDominio) as error:
            await cal.iniciar_calibracion(sensibilidad, PESAS)
        assert error.value.codigo == "sensibilidad_invalida"
        assert error.value.status == 422
        assert repo_cal.calibraciones == {}

    asyncio.run(escenario())


@pytest.mark.parametrize("pesas", [{"20lb": 0.0, "10lb": 4.536}, {"20lb": 9.072}, {"20lb": float("inf"), "10lb": 4.5}])
def test_pesas_invalidas_dan_422(pesas):
    async def escenario():
        _, _, _, cal, _, _, _ = _montar()
        with pytest.raises(ErrorDominio) as error:
            await cal.iniciar_calibracion(SENS_APROX, pesas)
        assert error.value.codigo == "pesas_invalidas"
        assert error.value.status == 422

    asyncio.run(escenario())


def test_iniciar_sin_dispositivo_con_prueba_activa_o_con_otro_procedimiento_da_409():
    async def escenario():
        # Sin dispositivo
        _, _, _, cal, _, _, _ = _montar(con_dispositivo=False)
        with pytest.raises(ErrorDominio) as error:
            await cal.iniciar_calibracion(SENS_APROX, PESAS)
        assert error.value.codigo == "dispositivo_no_conectado"
        assert error.value.status == 409

        # Con una prueba activa
        servicio, _, _, cal, _, _, _ = _montar()
        prueba = await servicio.iniciar(1, 5.0)
        with pytest.raises(ErrorDominio) as error:
            await cal.iniciar_calibracion(SENS_APROX, PESAS)
        assert error.value.codigo == "prueba_activa"
        assert error.value.status == 409
        await servicio.detener(prueba["prueba"]["id"])

        # Con otro procedimiento ya en curso
        await cal.iniciar_calibracion(SENS_APROX, PESAS)
        with pytest.raises(ErrorDominio) as error:
            await cal.iniciar_calibracion(SENS_APROX, PESAS)
        assert error.value.codigo == "procedimiento_en_curso"
        assert error.value.status == 409

    asyncio.run(escenario())


def test_repeticion_de_inicio_no_deja_dos_filas_en_curso():
    async def escenario():
        _, _, repo_cal, cal, _, _, _ = _montar()
        await cal.iniciar_calibracion(SENS_APROX, PESAS)
        with pytest.raises(ErrorDominio):
            await cal.iniciar_calibracion(SENS_APROX, PESAS)
        en_curso = [c for c in repo_cal.calibraciones.values() if c["estado"] == "en_curso"]
        assert len(en_curso) == 1

    asyncio.run(escenario())


# ----- Recorrido completo -----


def test_procedimiento_completo_sin_perturbaciones_queda_aceptado_y_vigente():
    async def escenario():
        servicio, _, repo_cal, cal, _, _, mec = _montar()
        proc_id = (await cal.iniciar_calibracion(SENS_APROX, PESAS))["procedimiento"]["id"]
        ultima = await recorrer(cal, proc_id, mec, "A1:vacio_ant")

        resultado = ultima["resultado"]
        assert resultado is not None
        assert resultado["id"] == proc_id
        assert resultado["estado"] == "aceptada"
        assert resultado["vigente"] is True
        assert resultado["origen"] == "simulado"
        assert resultado["modelo"]["tipo"] == "polinomio_posicion_v1"
        assert resultado["modelo"]["software_ajuste"] == "ajuste-1.0"
        assert resultado["umbrales"]["cop_mm"] == 8.0
        assert resultado["umbrales"]["peso_pct"] == 2.0
        assert len(resultado["metricas"]["ajuste"]) == 9
        assert len(resultado["metricas"]["validacion"]) == 5
        assert resultado["criterios_fallidos"] == []

        persona = resultado["persona"]
        assert persona["peso_referencia_kg"] == MASA_PERSONA
        assert persona["incertidumbre_kg"] == 0.1
        for clave_identidad in ("nombre", "id_persona", "paciente_id", "identidad"):
            assert clave_identidad not in persona

        fila = repo_cal.calibraciones[proc_id]
        assert fila["estado"] == "aceptada"
        assert fila["vigente"] is True
        capturas = {c["paso"]: c for c in fila["capturas"]}
        assert capturas["A1:carga"]["pesa"] == "20lb"
        assert capturas["A1:carga"]["masa_verificada_kg"] == PESAS["20lb"]
        assert capturas["P:carga"]["peso_referencia_kg"] == MASA_PERSONA
        assert capturas["P:carga"]["incertidumbre_kg"] == 0.1

        # El servicio de pruebas vuelve a estar libre
        prueba = await servicio.iniciar(1, 5.0)
        await servicio.detener(prueba["prueba"]["id"])

    asyncio.run(escenario())


def test_segunda_calibracion_aceptada_reemplaza_a_la_vigente():
    async def escenario():
        _, _, repo_cal, cal, _, _, mec = _montar()
        anterior = sembrar_vigente(repo_cal)
        proc_id = (await cal.iniciar_calibracion(SENS_APROX, PESAS))["procedimiento"]["id"]
        await recorrer(cal, proc_id, mec, "A1:vacio_ant")

        assert repo_cal.calibraciones[proc_id]["vigente"] is True
        assert repo_cal.calibraciones[anterior]["vigente"] is False
        assert repo_cal.calibraciones[anterior]["reemplazada_en"] is not None
        vigentes = [c for c in repo_cal.calibraciones.values() if c["origen"] == "simulado" and c["vigente"]]
        assert len(vigentes) == 1

    asyncio.run(escenario())


def test_cambio_de_mecanica_rechaza_y_conserva_la_vigente_anterior():
    async def escenario():
        _, _, repo_cal, cal, _, _, mec = _montar()
        anterior = sembrar_vigente(repo_cal)
        proc_id = (await cal.iniciar_calibracion(SENS_APROX, PESAS))["procedimiento"]["id"]

        # La celda C1 cambia de sensibilidad tras la malla de ajuste: la validación V1..V5 falla
        def cambiar_mecanica(paso, m):
            if paso.startswith(("V", "P")):
                m.factor = {"C1": 1.25, "C2": 1.0, "C3": 1.0, "C4": 1.0}

        ultima = await recorrer(cal, proc_id, mec, "A1:vacio_ant", antes=cambiar_mecanica)

        resultado = ultima["resultado"]
        assert resultado["estado"] == "rechazada"
        assert resultado["vigente"] is False
        assert len(resultado["criterios_fallidos"]) > 0
        assert repo_cal.calibraciones[proc_id]["vigente"] is False
        assert repo_cal.calibraciones[anterior]["vigente"] is True
        assert repo_cal.calibraciones[anterior]["reemplazada_en"] is None

    asyncio.run(escenario())


def test_celda_muerta_rechaza_sin_modelo_y_no_se_puede_hacer_vigente():
    async def escenario():
        _, _, _, cal, _, _, mec = _montar()
        proc_id = (await cal.iniciar_calibracion(SENS_APROX, PESAS))["procedimiento"]["id"]

        # C3 no responde: su lectura no depende de la carga
        def celda_muerta(paso, m):
            m.factor = {"C1": 1.0, "C2": 1.0, "C3": 0.0, "C4": 1.0}

        ultima = await recorrer(cal, proc_id, mec, "A1:vacio_ant", antes=celda_muerta)

        resultado = ultima["resultado"]
        assert resultado["estado"] == "rechazada"
        assert resultado["modelo"] is None
        criterio = resultado["criterios_fallidos"][0]
        assert criterio["criterio"] == "celda_no_responde"
        assert criterio["celda"] == "C3"

        with pytest.raises(ErrorDominio) as error:
            await cal.hacer_vigente(proc_id)
        assert error.value.codigo == "calibracion_no_aceptada"
        assert error.value.status == 409

    asyncio.run(escenario())


# ----- Capturas rechazadas y pasos -----


def test_capturas_rechazadas_no_avanzan_y_se_anotan():
    async def escenario():
        _, _, repo_cal, cal, _, _, mec = _montar()
        proc_id = (await cal.iniciar_calibracion(SENS_APROX, PESAS))["procedimiento"]["id"]

        # Ruido: dispersión excesiva, el paso no avanza
        ruidosa = await capturar_paso(cal, proc_id, "A1:vacio_ant", mec, ruido=300000)
        assert ruidosa["captura"]["valida"] is False
        assert "dispersion_excesiva" in ruidosa["captura"]["motivos"]
        assert ruidosa["procedimiento"]["siguiente_paso"]["id"] == "A1:vacio_ant"
        assert ruidosa["resultado"] is None

        # Sin perturbaciones el paso se acepta y avanza
        limpia = await capturar_paso(cal, proc_id, "A1:vacio_ant", mec)
        assert limpia["captura"]["valida"] is True
        assert limpia["captura"]["motivos"] == []
        assert limpia["procedimiento"]["siguiente_paso"]["id"] == "A1:carga"

        # Saturación del crudo en el máximo del HX711
        saturada = await capturar_paso(cal, proc_id, "A1:carga", mec, saturar=True)
        assert saturada["captura"]["valida"] is False
        assert "saturacion" in saturada["captura"]["motivos"]
        assert saturada["procedimiento"]["siguiente_paso"]["id"] == "A1:carga"

        await capturar_paso(cal, proc_id, "A1:carga", mec)

        # Deriva del vacío entre el anterior y el posterior: la posición vuelve a su vacío anterior
        deriva = {c: 300000 for c in CELDAS}
        derivada = await capturar_paso(cal, proc_id, "A1:vacio_post", mec, deriva=deriva)
        assert derivada["captura"]["valida"] is False
        assert derivada["captura"]["motivos"] == ["deriva_excesiva"]
        assert derivada["captura"]["deriva_kg"] is not None
        assert derivada["procedimiento"]["siguiente_paso"]["id"] == "A1:vacio_ant"

        # Al abandonar, la ficha guarda los rechazos
        abandonada = await cal.abandonar(proc_id, "prueba de rechazos")
        assert abandonada["calibracion"]["estado"] == "incompleta"
        fila = repo_cal.calibraciones[proc_id]
        assert len(fila["ficha"]["rechazos"]) == 3

    asyncio.run(escenario())


def test_paso_inesperado_y_peso_de_persona_requerido():
    async def escenario():
        _, _, _, cal, _, _, mec = _montar()
        proc_id = (await cal.iniciar_calibracion(SENS_APROX, PESAS))["procedimiento"]["id"]

        with pytest.raises(ErrorDominio) as error:
            await cal.capturar(proc_id, "A2:vacio_ant", None)
        assert error.value.codigo == "paso_inesperado"
        assert error.value.status == 409
        assert "A1:vacio_ant" in str(error.value)

        # Llegar al paso de la persona sin peso de referencia: 422 antes de adquirir nada
        await recorrer(cal, proc_id, mec, "A1:vacio_ant", hasta="P:carga")
        with pytest.raises(ErrorDominio) as error:
            await cal.capturar(proc_id, "P:carga", None)
        assert error.value.codigo == "peso_referencia_requerido"
        assert error.value.status == 422

    asyncio.run(escenario())


# ----- Abandono, desconexión y persistencia -----


def test_abandonar_deja_incompleta_sin_tocar_la_vigente_y_no_se_reanuda():
    async def escenario():
        servicio, _, repo_cal, cal, _, _, mec = _montar()
        vigente = sembrar_vigente(repo_cal)
        proc_id = (await cal.iniciar_calibracion(SENS_APROX, PESAS))["procedimiento"]["id"]
        await capturar_paso(cal, proc_id, "A1:vacio_ant", mec)

        respuesta = await cal.abandonar(proc_id, "usuario cancela")
        assert respuesta["calibracion"]["estado"] == "incompleta"
        assert repo_cal.calibraciones[proc_id]["estado"] == "incompleta"
        assert repo_cal.calibraciones[vigente]["vigente"] is True

        # No se reanuda: capturar y abandonar de nuevo dan procedimiento_no_activo
        with pytest.raises(ErrorDominio) as error:
            await cal.capturar(proc_id, "A1:carga", None)
        assert error.value.codigo == "procedimiento_no_activo"
        assert error.value.status == 409
        with pytest.raises(ErrorDominio) as error:
            await cal.abandonar(proc_id)
        assert error.value.codigo == "procedimiento_no_activo"

        # El servicio de pruebas queda desbloqueado
        prueba = await servicio.iniciar(1, 5.0)
        await servicio.detener(prueba["prueba"]["id"])

        # El detalle no cambia entre dos consultas, aunque haya otras de por medio
        d1 = await cal.detalle(proc_id, False)
        await cal.listar()
        d2 = await cal.detalle(proc_id, False)
        assert d1 == d2

    asyncio.run(escenario())


def test_detalle_sin_crudos_no_trae_muestras_y_con_crudos_si():
    async def escenario():
        _, _, _, cal, _, _, mec = _montar()
        proc_id = (await cal.iniciar_calibracion(SENS_APROX, PESAS))["procedimiento"]["id"]
        await capturar_paso(cal, proc_id, "A1:vacio_ant", mec)
        await cal.abandonar(proc_id)

        sin = await cal.detalle(proc_id, incluir_crudos=False)
        assert "muestras" not in sin["calibracion"]["capturas"][0]
        con = await cal.detalle(proc_id, incluir_crudos=True)
        muestras = con["calibracion"]["capturas"][0]["muestras"]
        assert set(muestras) == set(CELDAS)
        assert len(muestras["C1"]) == con["calibracion"]["capturas"][0]["lecturas"]

    asyncio.run(escenario())


def test_desconexion_a_mitad_deja_la_calibracion_incompleta():
    async def escenario():
        servicio, _, repo_cal, cal, conn, _, mec = _montar()
        proc_id = (await cal.iniciar_calibracion(SENS_APROX, PESAS))["procedimiento"]["id"]
        await capturar_paso(cal, proc_id, "A1:vacio_ant", mec)

        await servicio.dispositivo_desconectado(conn)

        assert repo_cal.calibraciones[proc_id]["estado"] == "incompleta"
        assert repo_cal.calibraciones[proc_id]["vigente"] is False

    asyncio.run(escenario())


def test_postgres_caido_al_terminar_deja_pendiente_y_se_reintenta():
    async def escenario():
        _, _, repo_cal, cal, _, _, mec = _montar()
        proc_id = (await cal.iniciar_calibracion(SENS_APROX, PESAS))["procedimiento"]["id"]
        await recorrer(cal, proc_id, mec, "A1:vacio_ant", hasta="P:vacio_post")

        repo_cal.falla_guardar = True
        with pytest.raises(ErrorDominio) as error:
            await capturar_paso(cal, proc_id, "P:vacio_post", mec)
        assert error.value.codigo == "calibracion_no_guardada"
        assert error.value.status == 503
        assert repo_cal.calibraciones[proc_id]["vigente"] is False

        estado = await cal.estado()
        assert estado["calibracion"]["pendientes_de_guardar"] == [proc_id]

        repo_cal.falla_guardar = False
        assert await cal.reintentar_pendientes() == 1
        assert repo_cal.calibraciones[proc_id]["vigente"] is True
        assert (await cal.estado())["calibracion"]["pendientes_de_guardar"] == []

    asyncio.run(escenario())
