"""Tests de la conversión y publicación del stream en `ServicioPruebas` (spec 005, plan §3.2, T07).

Se escribieron antes que la implementación (T08). Usan `asyncio.run(...)`, `RepoMemoria`,
`RepoCalibracionesMemoria`, `ConexionFalsa` y `PublicadorFalso` de `falsos.py`, y la mecánica
SIMULADA de `mecanica_simulada.py`. Todos los valores de calibración son SIMULADOS: el modelo
ideal (sensibilidad y cero de la mecánica, sin pérdida en el centro) no es una calibración real.
"""

import asyncio
import time
from datetime import UTC, datetime

import pytest
from falsos import (
    ConexionFalsa,
    PublicadorFalso,
    RepoCalibracionesMemoria,
    RepoMemoria,
    muestra_json_crudos,
    presentacion,
)
from mecanica_simulada import CERO, SENS, crudo

from app.acquisition import servicio as modulo_servicio
from app.acquisition.servicio import ServicioPruebas
from app.analysis.conversion import Modelo, convertir_muestra
from app.domain.errores import ErrorDominio

AHORA = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)

# SIMULADO: modelo ideal de la mecánica sin pérdida en el centro (peso = Σ carga, COP = posición exacta).
MODELO_IDEAL = Modelo(
    tipo="polinomio_posicion_v1",
    sensibilidad=dict(SENS),
    coef_peso=(1.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    coef_x=(0.0, 250.0, 0.0),
    coef_y=(0.0, 0.0, 250.0),
)


class Reloj:
    """Reloj inyectable para el servicio y para el repositorio de calibraciones."""

    def __init__(self, instante: datetime):
        self.instante = instante

    def __call__(self) -> datetime:
        return self.instante


class ConexionAnuncioTardio(ConexionFalsa):
    """Al responder a `iniciar` procesa también una muestra de la prueba (antes del anuncio).

    Guarda `estado_antes_del_anuncio`: el `estado` que vería un cliente justo antes del anuncio.
    """

    def __init__(self):
        super().__init__(auto="aceptado")
        self.estado_antes_del_anuncio: dict | None = None

    async def enviar_json(self, msg: dict) -> None:
        if msg["tipo"] == "iniciar":
            self.estado_antes_del_anuncio = self.servicio.mensaje_estado()
        await super().enviar_json(msg)
        if msg["tipo"] == "iniciar":
            self.servicio.procesar_mensaje(
                muestra_json_crudos(msg["prueba_id"], 0, crudo(9.072, 100, 100, 0.0), 0)
            )


def _servicio(
    con_publicador: bool = True,
    con_contexto: bool = True,
    origen: str = "simulado",
    conexion: ConexionFalsa | None = None,
):
    """Servicio con dispositivo de `origen`. Devuelve (servicio, repo, repo_cal, conn, pub)."""
    reloj = Reloj(AHORA)
    repo = RepoMemoria()
    repo_cal = RepoCalibracionesMemoria(ahora=reloj)
    pub = PublicadorFalso() if con_publicador else None
    servicio = ServicioPruebas(
        repo,
        reloj=lambda: 0.0,
        ahora=reloj,
        contexto=repo_cal if con_contexto else None,
        publicador=pub,
    )
    conn = conexion or ConexionFalsa(auto="aceptado")
    conn.servicio = servicio
    assert servicio.registrar_dispositivo(conn, presentacion(origen=origen)) is None
    return servicio, repo, repo_cal, conn, pub


def _sembrar_vigente(repo_cal: RepoCalibracionesMemoria, origen: str = "simulado", con_modelo=True):
    """Calibración vigente con el modelo ideal SIMULADO en la ficha. Devuelve (id, version)."""
    id_cal, version, _ = repo_cal.crear_calibracion(origen, "fw-SIMULADO", {})
    ficha = {"modelo": {"tipo": MODELO_IDEAL.tipo, "parametros": MODELO_IDEAL.a_dict()}}
    if not con_modelo:
        ficha = {}
    repo_cal.guardar_calibracion(id_cal, "aceptada", None, ficha, [])
    return id_cal, version


def _sembrar_cero(repo_cal: RepoCalibracionesMemoria, origen: str = "simulado") -> str:
    """Cero de tara SIMULADO (la mecánica de `mecanica_simulada`)."""
    id_cero, _ = repo_cal.crear_cero(origen, "tara", dict(CERO), 30, None)
    return id_cero


def _calibrado(origen: str = "simulado"):
    """Servicio con publicador, calibración vigente y cero. Devuelve (servicio, repo, repo_cal, conn, pub, id_cal, version)."""
    servicio, repo, repo_cal, conn, pub = _servicio(origen=origen)
    id_cal, version = _sembrar_vigente(repo_cal, origen)
    _sembrar_cero(repo_cal, origen)
    return servicio, repo, repo_cal, conn, pub, id_cal, version


async def _prueba_corta(servicio, conn, duracion_s: float = 0.05) -> str:
    """Prueba de `duracion_s` con muestras simuladas; espera a que termine. Devuelve su id."""
    conn.generador = lambda seq: crudo(9.072, 100, 100, 0.0)
    prueba = (await servicio.iniciar(1, duracion_s))["prueba"]
    await asyncio.sleep(duracion_s + 0.1)
    return prueba["id"]


def _muestras(pub: PublicadorFalso) -> list[dict]:
    return [m for m in pub.mensajes if m["tipo"] == "muestra"]


# ----- (1) orden de la secuencia -----


def test_orden_dispositivo_anuncio_muestras_y_fin():
    async def escenario():
        servicio, _repo, _repo_cal, conn, pub, _id_cal, version = _calibrado()
        prueba_id = await _prueba_corta(servicio, conn)
        tipos = pub.tipos()
        assert tipos[0] == "dispositivo"
        assert tipos[1] == "prueba_iniciada"
        assert tipos[-1] == "prueba_terminada"
        assert set(tipos[2:-1]) == {"muestra"}
        anuncio = pub.mensajes[1]
        assert anuncio["conversion"] == "calibrada"
        assert anuncio["calibracion"] == f"cal-{version}"
        assert anuncio["prueba_id"] == prueba_id

        # Tras el fin, una muestra de esa prueba ya no se publica
        cantidad = len(pub.mensajes)
        servicio.procesar_mensaje(muestra_json_crudos(prueba_id, 999, crudo(9.072, 0, 0, 0.0), 0))
        assert len(pub.mensajes) == cantidad
        assert pub.tipos()[-1] == "prueba_terminada"

    asyncio.run(escenario())


# ----- (2) coincidencia con la 003 (RF-01) -----


def test_muestra_calibrada_coincide_con_convertir_muestra():
    async def escenario():
        servicio, _repo, _repo_cal, _conn, pub, _id_cal, _version = _calibrado()
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        crudos = crudo(9.072, 100, 100, 0.0)
        servicio.procesar_mensaje(muestra_json_crudos(prueba["id"], 0, crudos, 0))

        esperado = convertir_muestra(crudos, dict(CERO), MODELO_IDEAL)
        muestra = _muestras(pub)[0]
        assert muestra["peso_kg"] == esperado.peso_kg
        assert muestra["cop_x_mm"] == esperado.cop_x_mm
        assert muestra["cop_y_mm"] == esperado.cop_y_mm
        assert muestra["cop_estado"] == "ok"
        assert muestra["peso_kg"] == pytest.approx(9.072, abs=0.01)
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


# ----- (3) sin calibración (RF-03) -----


def test_sin_vigente_la_prueba_es_sin_calibracion_con_crudos():
    async def escenario():
        servicio, _repo, _repo_cal, _conn, pub = _servicio()
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        servicio.procesar_mensaje(muestra_json_crudos(prueba["id"], 0, dict(CERO), 0))

        anuncio = pub.mensajes[1]
        assert anuncio["conversion"] == "sin_calibracion"
        assert anuncio["calibracion"] == "SIMULADO"
        muestra = _muestras(pub)[0]
        assert muestra["peso_kg"] is None
        assert muestra["cop_x_mm"] is None and muestra["cop_y_mm"] is None
        assert muestra["cop_estado"] == "sin_calibracion"
        assert set(muestra["crudo"]) == {"C1", "C2", "C3", "C4"}
        assert muestra["neto"] is None
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


def test_sin_vigente_con_tara_previa_da_neto_respecto_al_vacio():
    async def escenario():
        servicio, _repo, _repo_cal, conn, pub = _servicio()
        conn.vacio = dict(CERO)
        await servicio.tarar()
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        celdas = {c: CERO[c] + 1000 for c in ("C1", "C2", "C3", "C4")}
        servicio.procesar_mensaje(muestra_json_crudos(prueba["id"], 0, celdas, 0))

        neto = _muestras(pub)[0]["neto"]
        assert neto is not None
        assert set(neto) == {"C1", "C2", "C3", "C4"}
        assert neto["C1"] == pytest.approx(1000.0, abs=0.1)
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


def test_sin_contexto_la_prueba_se_convierte_sin_calibracion():
    async def escenario():
        servicio, _repo, _repo_cal, _conn, pub = _servicio(con_contexto=False)
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        servicio.procesar_mensaje(muestra_json_crudos(prueba["id"], 0, dict(CERO), 0))

        assert pub.mensajes[1]["conversion"] == "sin_calibracion"
        assert _muestras(pub)[0]["peso_kg"] is None
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


def test_vigente_sin_modelo_en_la_ficha_es_sin_calibracion():
    async def escenario():
        servicio, _repo, repo_cal, _conn, pub = _servicio()
        _sembrar_vigente(repo_cal, con_modelo=False)
        _sembrar_cero(repo_cal)
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        servicio.procesar_mensaje(muestra_json_crudos(prueba["id"], 0, dict(CERO), 0))

        assert pub.mensajes[1]["conversion"] == "sin_calibracion"
        assert _muestras(pub)[0]["peso_kg"] is None
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


# ----- (4), (5), (6): carga insuficiente, saturación, tiempo relativo -----


def test_carga_menor_de_2_kg_es_carga_insuficiente_sin_cop():
    async def escenario():
        servicio, _repo, _repo_cal, _conn, pub, _id_cal, _version = _calibrado()
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        servicio.procesar_mensaje(muestra_json_crudos(prueba["id"], 0, crudo(1.0, 100, 100, 0.0), 0))

        muestra = _muestras(pub)[0]
        assert muestra["cop_estado"] == "carga_insuficiente"
        assert muestra["cop_x_mm"] is None and muestra["cop_y_mm"] is None
        assert muestra["peso_kg"] == pytest.approx(1.0, abs=0.01)
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


def test_celda_saturada_se_marca_en_la_muestra():
    async def escenario():
        servicio, _repo, _repo_cal, _conn, pub, _id_cal, _version = _calibrado()
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        celdas = dict(CERO)
        celdas["C1"] = 8_388_607
        servicio.procesar_mensaje(muestra_json_crudos(prueba["id"], 0, celdas, 0))

        muestra = _muestras(pub)[0]
        assert muestra["saturada"] is True
        assert muestra["celdas_saturadas"] == ["C1"]
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


def test_tiempo_relativo_empieza_en_cero_y_avanza_de_100_en_100_ms():
    async def escenario():
        servicio, _repo, _repo_cal, _conn, pub, _id_cal, _version = _calibrado()
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        for seq in range(4):
            servicio.procesar_mensaje(
                muestra_json_crudos(prueba["id"], seq, crudo(9.0, 0, 0, 0.0), 5000 + 100 * seq)
            )

        tiempos = [m["t_s"] for m in _muestras(pub)]
        assert tiempos == pytest.approx([0.0, 0.1, 0.2, 0.3])
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


# ----- (7): muestra procesada entre la confirmación y el anuncio -----


def test_muestra_anterior_al_anuncio_va_despues_de_prueba_iniciada():
    async def escenario():
        conexion = ConexionAnuncioTardio()
        servicio, _repo, repo_cal, _conn, pub = _servicio(conexion=conexion)
        _sembrar_vigente(repo_cal)
        _sembrar_cero(repo_cal)
        prueba = (await servicio.iniciar(1, 30))["prueba"]

        tipos = pub.tipos()
        assert tipos.index("prueba_iniciada") < tipos.index("muestra")
        muestras = _muestras(pub)
        assert len(muestras) == 1
        assert muestras[0]["prueba_id"] == prueba["id"]
        assert conexion.estado_antes_del_anuncio["prueba"] is None
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


# ----- (8): prueba fallida -----


@pytest.mark.parametrize("auto", [None, "rechazado"])
def test_prueba_no_confirmada_no_publica_inicio_ni_muestras(auto, monkeypatch):
    monkeypatch.setattr(modulo_servicio, "TIMEOUT_INICIAR_S", 0.05)

    async def escenario():
        servicio, _repo, _repo_cal, conn, pub, _id_cal, _version = _calibrado()
        conn.auto = auto
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.status == (504 if auto is None else 502)
        assert "prueba_iniciada" not in pub.tipos()
        assert "muestra" not in pub.tipos()
        assert "prueba_terminada" not in pub.tipos()

    asyncio.run(escenario())


# ----- (9): estados finales y desconexión -----


def test_prueba_completada_publica_terminada_con_contadores_coherentes():
    async def escenario():
        servicio, _repo, _repo_cal, conn, pub, _id_cal, _version = _calibrado()
        prueba_id = await _prueba_corta(servicio, conn)

        final = pub.mensajes[-1]
        assert final["tipo"] == "prueba_terminada"
        assert final["estado"] == "completada"
        assert final["prueba_id"] == prueba_id
        assert final["contadores"]["validas"] == len(_muestras(pub))

    asyncio.run(escenario())


def test_prueba_detenida_publica_estado_detenida_y_contadores_de_la_prueba():
    async def escenario():
        servicio, _repo, _repo_cal, conn, pub, _id_cal, _version = _calibrado()
        conn.generador = lambda seq: crudo(9.072, 100, 100, 0.0)
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        await asyncio.sleep(0.05)
        contadores_antes = servicio.estado()["prueba_activa"]["contadores"]
        await servicio.detener(prueba["id"])

        final = pub.mensajes[-1]
        assert final["tipo"] == "prueba_terminada"
        assert final["estado"] == "detenida"
        assert final["contadores"] == contadores_antes

    asyncio.run(escenario())


def test_desconexion_publica_interrumpida_y_luego_dispositivo_desconectado():
    async def escenario():
        servicio, _repo, _repo_cal, conn, pub, _id_cal, _version = _calibrado()
        conn.generador = lambda seq: crudo(9.072, 100, 100, 0.0)
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        await asyncio.sleep(0.05)
        contadores_antes = servicio.estado()["prueba_activa"]["contadores"]
        await servicio.dispositivo_desconectado(conn)

        assert pub.tipos()[-2:] == ["prueba_terminada", "dispositivo"]
        assert pub.mensajes[-2]["estado"] == "interrumpida"
        assert pub.mensajes[-2]["prueba_id"] == prueba["id"]
        assert pub.mensajes[-2]["contadores"] == contadores_antes
        assert pub.mensajes[-1] == {
            "tipo": "dispositivo",
            "conectado": False,
            "origen": None,
            "firmware": None,
        }

    asyncio.run(escenario())


# ----- (10): fallo aislado de la conversión (RF-06) -----


def test_fallo_de_conversion_no_para_la_prueba_y_se_informa_agregado(monkeypatch):
    def fallo(*_args, **_kwargs):
        raise ZeroDivisionError("SIMULADO")

    monkeypatch.setattr("app.domain.mensajes_stream.convertir_muestra", fallo)

    async def escenario():
        servicio, _repo, _repo_cal, conn, pub, _id_cal, _version = _calibrado()
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        for seq in range(20):
            servicio.procesar_mensaje(
                muestra_json_crudos(prueba["id"], seq, crudo(9.072, 100, 100, 0.0), seq * 100)
            )

        activa = servicio.estado()["prueba_activa"]
        assert activa["contadores"]["validas"] == 20
        assert conn.cerrada is None
        assert "muestra" not in pub.tipos()
        aviso = servicio.resumen_publicacion()
        assert aviso is not None and "20" in aviso
        assert servicio.resumen_publicacion() is None
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


# ----- (11): PostgreSQL (RF-02) -----


def test_caida_de_postgres_tras_iniciar_no_cambia_la_conversion():
    async def escenario():
        servicio, _repo, repo_cal, _conn, pub, id_cal, _version = _calibrado()
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        repo_cal.falla = True
        servicio.procesar_mensaje(muestra_json_crudos(prueba["id"], 0, crudo(9.072, 100, 100, 0.0), 0))

        assert _muestras(pub)[0]["peso_kg"] is not None
        # Retirar la calibración a mitad de prueba tampoco cambia lo que se publica
        repo_cal.falla = False
        repo_cal.calibraciones[id_cal]["vigente"] = False
        servicio.procesar_mensaje(muestra_json_crudos(prueba["id"], 1, crudo(9.072, 100, 100, 0.0), 100))
        assert _muestras(pub)[1]["peso_kg"] == _muestras(pub)[0]["peso_kg"]
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


def test_postgres_caido_antes_de_iniciar_da_503_sin_anuncio():
    async def escenario():
        servicio, _repo, repo_cal, _conn, pub, _id_cal, _version = _calibrado()
        repo_cal.falla = True
        with pytest.raises(ErrorDominio) as info:
            await servicio.iniciar(1, 30)
        assert info.value.codigo == "postgres_no_disponible"
        assert info.value.status == 503
        assert "prueba_iniciada" not in pub.tipos()

    asyncio.run(escenario())


# ----- (12): capturas y mensajes inválidos (RF-16) -----


def test_capturas_y_mensajes_no_validos_no_publican_muestras():
    async def escenario():
        servicio, _repo, _repo_cal, conn, pub, _id_cal, _version = _calibrado()
        conn.generador = lambda seq: crudo(9.072, 100, 100, 0.0)
        await servicio.capturar(0.05)
        assert "muestra" not in pub.tipos()

        # Sin prueba activa, un prueba_id desconocido tampoco publica
        servicio.procesar_mensaje(muestra_json_crudos("desconocida", 0, crudo(9.0, 0, 0, 0.0), 0))
        assert "muestra" not in pub.tipos()

    asyncio.run(escenario())


def test_invalidas_duplicadas_y_fuera_de_orden_no_se_publican():
    async def escenario():
        servicio, _repo, _repo_cal, _conn, pub, _id_cal, _version = _calibrado()
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        pid = prueba["id"]
        servicio.procesar_mensaje(muestra_json_crudos(pid, 0, crudo(9.0, 0, 0, 0.0), 0))
        servicio.procesar_mensaje(muestra_json_crudos(pid, 0, crudo(9.0, 0, 0, 0.0), 0))  # duplicada
        servicio.procesar_mensaje(muestra_json_crudos(pid, 2, crudo(9.0, 0, 0, 0.0), 200))
        servicio.procesar_mensaje(muestra_json_crudos(pid, 1, crudo(9.0, 0, 0, 0.0), 100))  # fuera de orden
        servicio.procesar_mensaje(muestra_json_crudos(pid, 3, {"C1": 1.5, "C2": 0, "C3": 0, "C4": 0}, 300))

        assert [m["seq"] for m in _muestras(pub)] == [0, 2]
        await servicio.detener(pid)

    asyncio.run(escenario())


# ----- (13): origen (RF-17) -----


def test_mensajes_con_datos_llevan_origen_simulado():
    async def escenario():
        servicio, _repo, _repo_cal, conn, pub, _id_cal, _version = _calibrado()
        await _prueba_corta(servicio, conn)

        con_origen = [m for m in pub.mensajes if "origen" in m]
        assert con_origen
        assert all(m["origen"] == "simulado" for m in con_origen)

    asyncio.run(escenario())


# ----- (14): mensaje_estado (RF-09, RF-11) -----


def test_mensaje_estado_sin_dispositivo_ni_prueba():
    servicio = ServicioPruebas(RepoMemoria(), publicador=PublicadorFalso())
    estado = servicio.mensaje_estado()
    assert estado["dispositivo"]["conectado"] is False
    assert estado["prueba"] is None


def test_mensaje_estado_con_prueba_anunciada_sin_tipo():
    async def escenario():
        servicio, _repo, _repo_cal, _conn, _pub, _id_cal, _version = _calibrado()
        prueba = (await servicio.iniciar(1, 30))["prueba"]
        estado = servicio.mensaje_estado()

        assert estado["prueba"] is not None
        assert "tipo" not in estado["prueba"]
        assert estado["prueba"]["prueba_id"] == prueba["id"]
        assert estado["prueba"]["conversion"] == "calibrada"
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())


# ----- (15): sin publicador -----


def test_sin_publicador_la_prueba_funciona_igual():
    async def escenario():
        servicio, repo, _repo_cal, conn, _pub = _servicio(con_publicador=False)
        prueba_id = await _prueba_corta(servicio, conn)

        assert repo.registros[prueba_id]["estado"] == "completada"

    asyncio.run(escenario())


# ----- (16): rendimiento (RNF-02) -----


def test_600_muestras_con_publicador_en_menos_de_un_segundo():
    async def escenario():
        servicio, _repo, _repo_cal, _conn, pub, _id_cal, _version = _calibrado()
        prueba = (await servicio.iniciar(1, 60))["prueba"]
        crudos = crudo(9.072, 100, 100, 0.0)
        inicio = time.perf_counter()
        for seq in range(600):
            servicio.procesar_mensaje(muestra_json_crudos(prueba["id"], seq, crudos, seq * 100))
        duracion = time.perf_counter() - inicio

        assert len(_muestras(pub)) == 600
        assert duracion < 1.0
        await servicio.detener(prueba["id"])

    asyncio.run(escenario())
