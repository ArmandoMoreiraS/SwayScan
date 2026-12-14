"""Tests del contexto de calibración de `ServicioPruebas` (plan 003 §3.4, RF-02, RF-03, RF-04, RF-28, RF-31).

Se escribieron antes que la implementación del contexto (T20 → T22). Usan `asyncio.run(...)`,
`RepoMemoria`, `RepoCalibracionesMemoria` y `ConexionFalsa` de `falsos.py`, y un reloj
inyectable (`Reloj`) compartido por el servicio y por el repositorio de calibraciones para
envejecer ceros y validaciones. Los valores de vacío son SIMULADOS.
"""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from falsos import ConexionFalsa, RepoCalibracionesMemoria, RepoMemoria, presentacion

from app.acquisition.servicio import ServicioPruebas
from app.analysis.conversion import Modelo
from app.domain.errores import ErrorDominio

AHORA = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)


class Reloj:
    """Reloj inyectable: se llama para obtener la hora y se avanza a mano."""

    def __init__(self, instante: datetime):
        self.instante = instante

    def __call__(self) -> datetime:
        return self.instante

    def avanzar(self, **tiempo) -> None:
        self.instante += timedelta(**tiempo)


def _listo(origen: str = "real", con_contexto: bool = True):
    """Servicio con un dispositivo de `origen`. Devuelve (servicio, repo, repo_cal, conn, reloj)."""
    reloj = Reloj(AHORA)
    repo = RepoMemoria()
    repo_cal = RepoCalibracionesMemoria(ahora=reloj)
    servicio = ServicioPruebas(
        repo,
        reloj=lambda: 0.0,
        ahora=reloj,
        contexto=repo_cal if con_contexto else None,
    )
    conn = ConexionFalsa(auto="aceptado")
    conn.servicio = servicio
    assert servicio.registrar_dispositivo(conn, presentacion(origen=origen)) is None
    return servicio, repo, repo_cal, conn, reloj


def _sembrar_calibracion(repo_cal: RepoCalibracionesMemoria, origen: str, en_duda: bool = False):
    """Calibración `aceptada` y vigente del origen. Devuelve (id, version)."""
    id_cal, version, _ = repo_cal.crear_calibracion(origen, "fw-SIMULADO", {})
    repo_cal.guardar_calibracion(id_cal, "aceptada", None, {}, [])
    if en_duda:
        repo_cal.calibraciones[id_cal]["en_duda"] = True
    return id_cal, version


def _sembrar_validacion(
    repo_cal: RepoCalibracionesMemoria, id_cal: str, origen: str, resultado: str, hace=None
) -> str:
    """Validación rápida terminada. `hace` (timedelta) la envejece respecto al reloj."""
    id_val, _ = repo_cal.crear_validacion(id_cal, origen, {})
    repo_cal.guardar_validacion(id_val, "terminada", resultado, {}, [])
    if hace is not None:
        repo_cal.validaciones[id_val]["terminada_en"] = repo_cal.ahora() - hace
    return id_val


def _sembrar_cero(repo_cal: RepoCalibracionesMemoria, origen: str, fuente: str = "tara") -> str:
    """Cero SIMULADO de la fuente indicada, creado en el instante actual del reloj."""
    valores = {"C1": 120000.4, "C2": -84999.6, "C3": 40000.2, "C4": -15000.1}
    id_cero, _ = repo_cal.crear_cero(origen, fuente, valores, 30, None)
    return id_cero


def _contexto_valido(repo_cal: RepoCalibracionesMemoria, origen: str = "real"):
    """Calibración vigente + validación `pasa` reciente + cero reciente. Devuelve sus ids."""
    id_cal, version = _sembrar_calibracion(repo_cal, origen)
    _sembrar_validacion(repo_cal, id_cal, origen, "pasa")
    id_cero = _sembrar_cero(repo_cal, origen)
    return id_cal, version, id_cero


# ----- origen real: controles antes de iniciar -----


def test_real_sin_calibracion_vigente_falla_con_409_sin_crear_ni_iniciar():
    async def escenario():
        servicio, repo, repo_cal, conn, _ = _listo("real")
        _sembrar_cero(repo_cal, "real")
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "sin_calibracion_vigente"
        assert info.value.status == 409
        assert repo.registros == {}
        assert conn.enviados == []

    asyncio.run(escenario())


def test_real_con_vigente_en_duda_falla_con_calibracion_en_duda():
    async def escenario():
        servicio, repo, repo_cal, conn, _ = _listo("real")
        id_cal, _ = _sembrar_calibracion(repo_cal, "real")
        _sembrar_validacion(repo_cal, id_cal, "real", "pasa")
        # Se marca después de la validación: una `pasa` guardada quita la duda
        repo_cal.calibraciones[id_cal]["en_duda"] = True
        _sembrar_cero(repo_cal, "real")
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "calibracion_en_duda"
        assert info.value.status == 409
        assert repo.registros == {}
        assert conn.enviados == []

    asyncio.run(escenario())


def test_real_sin_validacion_pasa_falla_con_validacion_rapida_requerida():
    async def escenario():
        servicio, repo, repo_cal, conn, _ = _listo("real")
        _id_cal, _ = _sembrar_calibracion(repo_cal, "real")
        _sembrar_cero(repo_cal, "real")
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "validacion_rapida_requerida"
        assert info.value.status == 409
        assert repo.registros == {}
        assert conn.enviados == []

    asyncio.run(escenario())


def test_real_validacion_pasa_de_hace_13_horas_ya_no_vale():
    async def escenario():
        servicio, repo, repo_cal, _conn, _ = _listo("real")
        id_cal, _ = _sembrar_calibracion(repo_cal, "real")
        _sembrar_validacion(repo_cal, id_cal, "real", "pasa", hace=timedelta(hours=13))
        _sembrar_cero(repo_cal, "real")
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "validacion_rapida_requerida"
        assert repo.registros == {}

    asyncio.run(escenario())


def test_real_validacion_falla_mas_reciente_da_calibracion_en_duda():
    async def escenario():
        servicio, repo, repo_cal, _conn, reloj = _listo("real")
        id_cal, _ = _sembrar_calibracion(repo_cal, "real")
        _sembrar_validacion(repo_cal, id_cal, "real", "pasa", hace=timedelta(hours=1))
        reloj.avanzar(minutes=5)
        _sembrar_validacion(repo_cal, id_cal, "real", "falla")
        _sembrar_cero(repo_cal, "real")
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "calibracion_en_duda"
        assert repo.registros == {}

    asyncio.run(escenario())


def test_real_sin_cero_falla_con_cero_desactualizado():
    async def escenario():
        servicio, repo, repo_cal, conn, _ = _listo("real")
        id_cal, _ = _sembrar_calibracion(repo_cal, "real")
        _sembrar_validacion(repo_cal, id_cal, "real", "pasa")
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "cero_desactualizado"
        assert info.value.status == 409
        assert repo.registros == {}
        assert conn.enviados == []

    asyncio.run(escenario())


def test_real_cero_de_301_segundos_falla_con_cero_desactualizado():
    async def escenario():
        servicio, repo, repo_cal, _conn, reloj = _listo("real")
        id_cal, _ = _sembrar_calibracion(repo_cal, "real")
        _sembrar_validacion(repo_cal, id_cal, "real", "pasa")
        _sembrar_cero(repo_cal, "real")
        reloj.avanzar(seconds=301)
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "cero_desactualizado"
        assert repo.registros == {}

    asyncio.run(escenario())


def test_real_cero_de_299_segundos_es_valido_y_registra_la_calibracion():
    async def escenario():
        servicio, repo, repo_cal, _conn, reloj = _listo("real")
        id_cal, version, id_cero = _contexto_valido(repo_cal, "real")
        reloj.avanzar(seconds=299)

        prueba = (await servicio.iniciar(1, 30))["prueba"]
        registro = repo.registros[prueba["id"]]

        assert registro["calibracion"] == f"cal-{version}"
        assert registro["calibracion_id"] == id_cal
        assert registro["cero_id"] == id_cero
        assert registro["cero_usado"] == "anterior"
        # El objeto REST de la prueba lleva los mismos ids
        assert prueba["calibracion"] == f"cal-{version}"
        assert prueba["calibracion_id"] == id_cal
        assert prueba["cero_id"] == id_cero
        assert prueba["cero_usado"] == "anterior"
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


def test_sin_vigente_ni_cero_el_primer_error_es_sin_calibracion_vigente():
    async def escenario():
        servicio, _repo, _repo_cal, _conn, _ = _listo("real")
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "sin_calibracion_vigente"

    asyncio.run(escenario())


def test_real_con_postgres_caido_falla_con_503_sin_registro():
    async def escenario():
        servicio, repo, repo_cal, conn, _ = _listo("real")
        _contexto_valido(repo_cal, "real")
        repo_cal.falla = True
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "postgres_no_disponible"
        assert info.value.status == 503
        assert repo.registros == {}
        assert conn.enviados == []

    asyncio.run(escenario())


# ----- origen simulado: asociación opcional -----


def test_simulado_con_vigente_y_cero_asocia_la_calibracion():
    async def escenario():
        servicio, repo, repo_cal, _conn, _ = _listo("simulado")
        id_cal, version, id_cero = _contexto_valido(repo_cal, "simulado")

        prueba = (await servicio.iniciar(1, 30))["prueba"]
        registro = repo.registros[prueba["id"]]

        assert registro["calibracion"] == f"cal-{version}"
        assert registro["calibracion_id"] == id_cal
        assert registro["cero_id"] == id_cero
        assert registro["cero_usado"] == "anterior"
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


@pytest.mark.parametrize("con_vigente, con_cero", [(False, True), (True, False)])
def test_simulado_sin_vigente_o_sin_cero_usa_la_etiqueta_simulado(con_vigente, con_cero):
    async def escenario():
        servicio, repo, repo_cal, _conn, _ = _listo("simulado")
        if con_vigente:
            _sembrar_calibracion(repo_cal, "simulado")
        if con_cero:
            _sembrar_cero(repo_cal, "simulado")

        prueba = (await servicio.iniciar(1, 30))["prueba"]
        registro = repo.registros[prueba["id"]]

        assert registro["calibracion"] == "SIMULADO"
        assert registro["calibracion_id"] is None
        assert registro["cero_id"] is None
        assert registro["cero_usado"] is None
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


def test_calibracion_real_no_se_asocia_a_un_dispositivo_simulado():
    async def escenario():
        servicio, repo, repo_cal, _conn, _ = _listo("simulado")
        _contexto_valido(repo_cal, "real")

        prueba = (await servicio.iniciar(1, 30))["prueba"]
        registro = repo.registros[prueba["id"]]

        assert registro["calibracion"] == "SIMULADO"
        assert registro["calibracion_id"] is None
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


def test_calibracion_simulada_no_sirve_a_un_dispositivo_real():
    async def escenario():
        servicio, repo, repo_cal, _conn, _ = _listo("real")
        _contexto_valido(repo_cal, "simulado")

        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "sin_calibracion_vigente"
        assert repo.registros == {}

    asyncio.run(escenario())


# ----- sin contexto inyectado: comportamiento de la 002 -----


def test_sin_contexto_un_dispositivo_real_inicia_sin_calibracion():
    async def escenario():
        servicio, repo, _, _conn, _ = _listo("real", con_contexto=False)
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        registro = repo.registros[prueba["id"]]

        assert registro["calibracion"] == "sin_calibracion"
        assert registro["calibracion_id"] is None
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


def test_sin_contexto_un_dispositivo_simulado_registra_simulado():
    async def escenario():
        servicio, repo, _, _conn, _ = _listo("simulado", con_contexto=False)
        prueba = (await servicio.iniciar(1, 30))["prueba"]

        assert repo.registros[prueba["id"]]["calibracion"] == "SIMULADO"
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


# ----- tarar: registra un cero -----


def test_tarar_registra_un_cero_de_fuente_tara_y_devuelve_su_id():
    async def escenario():
        servicio, _repo, repo_cal, conn, _ = _listo("real")
        resultado = await servicio.tarar()

        cero = repo_cal.ceros[resultado["cero_id"]]
        assert cero["fuente"] == "tara"
        assert cero["origen"] == "real"
        assert cero["valores"] == conn.vacio
        assert cero["lecturas"] == resultado["lecturas"]
        assert servicio.estado()["dispositivo"]["ultimo_vacio"]["vacio_crudo"] == conn.vacio

    asyncio.run(escenario())


def test_tarar_con_postgres_caido_falla_503_y_no_cambia_el_ultimo_vacio():
    async def escenario():
        servicio, _repo, repo_cal, _conn, _ = _listo("real")
        repo_cal.falla = True
        with pytest.raises(ErrorDominio) as info:
            await servicio.tarar()
        assert info.value.codigo == "postgres_no_disponible"
        assert info.value.status == 503
        dispositivo = servicio.estado()["dispositivo"]
        assert dispositivo["ultimo_vacio"] is None
        assert dispositivo["ultima_tara"] is None

    asyncio.run(escenario())


def test_tarar_sin_contexto_no_registra_cero():
    async def escenario():
        servicio, _repo, repo_cal, _conn, _ = _listo("real", con_contexto=False)
        resultado = await servicio.tarar()

        assert resultado.get("cero_id") is None
        assert repo_cal.ceros == {}

    asyncio.run(escenario())


# ----- vacío posterior -----


async def _prueba_terminada(servicio, repo_cal, origen="real"):
    """Inicia y detiene una prueba con contexto válido. Devuelve (prueba_id, cero_id)."""
    _, _, id_cero = _contexto_valido(repo_cal, origen)
    prueba = (await servicio.iniciar(1, 30))["prueba"]
    await servicio.detener(prueba["id"])
    return prueba["id"], id_cero


def test_vacio_posterior_registra_el_cero_y_marca_promedio():
    async def escenario():
        servicio, repo, repo_cal, _conn, _ = _listo("real")
        prueba_id, _ = await _prueba_terminada(servicio, repo_cal)
        ultimo_vacio_antes = servicio.estado()["dispositivo"]["ultimo_vacio"]

        resultado = await servicio.vacio_posterior(prueba_id)

        cero_id = resultado["cero_id"]
        assert repo_cal.ceros[cero_id]["fuente"] == "posterior_prueba"
        assert repo.registros[prueba_id]["vacio_posterior_id"] == cero_id
        assert repo.registros[prueba_id]["cero_usado"] == "promedio"
        assert resultado["prueba"]["id"] == prueba_id
        assert resultado["prueba"]["cero_usado"] == "promedio"
        # El vacío posterior no cambia la última tara
        assert servicio.estado()["dispositivo"]["ultimo_vacio"] == ultimo_vacio_antes

    asyncio.run(escenario())


def test_vacio_posterior_de_prueba_inexistente_falla_404():
    async def escenario():
        servicio, _repo, _repo_cal, _conn, _ = _listo("real")
        with pytest.raises(ErrorDominio) as info:
            await servicio.vacio_posterior(str(uuid.uuid4()))
        assert info.value.codigo == "prueba_no_encontrada"
        assert info.value.status == 404

    asyncio.run(escenario())


def test_vacio_posterior_con_prueba_activa_falla_409():
    async def escenario():
        servicio, _repo, _repo_cal, _conn, _ = _listo("simulado")
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        with pytest.raises(ErrorDominio) as info:
            await servicio.vacio_posterior(prueba["id"])
        assert info.value.codigo == "prueba_activa"
        assert info.value.status == 409
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


def test_vacio_posterior_de_prueba_sin_cero_falla_409():
    async def escenario():
        servicio, _repo, _repo_cal, _conn, _ = _listo("simulado")
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        await servicio.detener(prueba["id"])
        with pytest.raises(ErrorDominio) as info:
            await servicio.vacio_posterior(prueba["id"])
        assert info.value.codigo == "prueba_sin_cero"
        assert info.value.status == 409

    asyncio.run(escenario())


def test_segundo_vacio_posterior_falla_409():
    async def escenario():
        servicio, _repo, repo_cal, _conn, _ = _listo("real")
        prueba_id, _ = await _prueba_terminada(servicio, repo_cal)
        await servicio.vacio_posterior(prueba_id)
        with pytest.raises(ErrorDominio) as info:
            await servicio.vacio_posterior(prueba_id)
        assert info.value.codigo == "vacio_ya_registrado"
        assert info.value.status == 409

    asyncio.run(escenario())


def test_vacio_posterior_con_procedimiento_en_curso_falla_409():
    class ProcedimientoFalso:
        async def interrumpir(self, motivo: str) -> None:
            pass

    async def escenario():
        servicio, _repo, repo_cal, _conn, _ = _listo("real")
        prueba_id, _ = await _prueba_terminada(servicio, repo_cal)
        servicio.bloquear(ProcedimientoFalso())
        with pytest.raises(ErrorDominio) as info:
            await servicio.vacio_posterior(prueba_id)
        assert info.value.codigo == "procedimiento_en_curso"
        assert info.value.status == 409

    asyncio.run(escenario())


# ----- T06: el contexto entrega el modelo de la calibración vigente (RF-02) -----

MODELO_SIMULADO = Modelo(
    tipo="polinomio_posicion_v1",
    sensibilidad={"C1": 21000.0, "C2": -19500.0, "C3": 22500.0, "C4": -20500.0},
    coef_peso=(0.25, 0.0, 0.0, 0.0, 0.0, 0.0),
    coef_x=(0.0, 1.0, 0.0),
    coef_y=(0.0, 0.0, 1.0),
)


def _sembrar_vigente_con_ficha(repo_cal: RepoCalibracionesMemoria, origen: str, ficha: dict):
    """Calibración aceptada y vigente con la ficha dada (SIMULADA). Devuelve su id."""
    id_cal, _, _ = repo_cal.crear_calibracion(origen, "fw-SIMULADO", {})
    repo_cal.guardar_calibracion(id_cal, "aceptada", None, ficha, [])
    return id_cal


def test_contexto_entrega_el_modelo_de_la_ficha_vigente():
    repo_cal = RepoCalibracionesMemoria(ahora=Reloj(AHORA))
    _sembrar_vigente_con_ficha(
        repo_cal, "simulado", {"modelo": {"tipo": "polinomio_posicion_v1", "parametros": MODELO_SIMULADO.a_dict()}}
    )

    assert repo_cal.contexto("simulado")["vigente"]["modelo"] == MODELO_SIMULADO.a_dict()


def test_contexto_sin_modelo_en_la_ficha_entrega_none():
    repo_cal = RepoCalibracionesMemoria(ahora=Reloj(AHORA))
    _sembrar_vigente_con_ficha(repo_cal, "simulado", {})

    assert repo_cal.contexto("simulado")["vigente"]["modelo"] is None
