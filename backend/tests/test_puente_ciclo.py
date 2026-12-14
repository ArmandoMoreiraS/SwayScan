"""Tests de arranque, reconexión, reinicio y cierre del puente USB (spec 004, tarea T07). SIMULADO.

Cubren RF-02 (sin puerto no hay WebSocket), RF-03 (espera de reinicio), RF-11 (reintentos y códigos de
cierre), RF-12 (caída y reapertura del serie), RF-13 (reinicio del ESP32 con WebSocket abierto), RF-16
(Ctrl+C simulado con `parar`) y RF-17 (falsos SIMULADOS). Los tiempos son reales, así que son cortos.
"""

import asyncio
import time

import falsos_puente  # noqa: F401  (inserta scripts/ en sys.path)
import puente_usb as p
from falsos_puente import ConectorWsFalso, SerieFalso, esperar

# Líneas SIMULADAS del ESP32 (no son datos reales).
ARRANQUE = "# SwayScan swayscan-fw-0.2-usb (contrato 1.0) SIMULADO"
PRESENTACION = (
    '{"tipo":"presentacion","contrato":"1.0","firmware":"swayscan-fw-0.2-usb","origen":"simulado"}'
)  # SIMULADO
PRESENTAR_LINEA = b'{"tipo":"presentar"}\n'


def muestra(seq: int) -> str:
    """Muestra SIMULADA con valores inventados."""
    return (
        f'{{"tipo":"muestra","prueba_id":"sim","seq":{seq},"t_ms":{seq * 100},'
        '"celdas_crudo":{"C1":0,"C2":0,"C3":0,"C4":0},"origen":"simulado"}'
    )  # SIMULADO


def config(**cambios) -> p.Config:
    valores = {"espera_reinicio_s": 0.05, "reintento_s": 0.05, "resumen_s": 1000.0, **cambios}
    return p.Config(**valores)


async def arrancar(fabrica, conector, cfg: p.Config, arranque_en=None):
    """Pone en marcha el puente. `arranque_en` (si se da) es la serie donde se mete la línea de arranque."""
    salida: list[str] = []
    puente = p.Puente(cfg, fabrica, conector, salida=salida.append)
    if arranque_en is not None:
        arranque_en.meter(ARRANQUE)  # SIMULADO
    parar = asyncio.Event()
    tarea = asyncio.create_task(puente.ejecutar(parar))
    return puente, parar, tarea, salida


async def detener(parar, tarea):
    parar.set()
    return await asyncio.wait_for(tarea, timeout=2)


def test_RF02_sin_puerto_no_abre_ws():
    async def caso():
        def fabrica_fallida(_config):
            raise OSError("puerto no disponible (SIMULADO)")

        conector = ConectorWsFalso()
        _, parar, tarea, salida = await arrancar(fabrica_fallida, conector, config(puerto="COM9"))
        await asyncio.sleep(0.3)
        assert conector.intentos == 0
        assert any("COM9" in linea for linea in salida)
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF03_linea_de_arranque_abre_el_ws_antes_de_1s_y_no_reenvia_lo_leido():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        serie.meter(muestra(0))  # SIMULADO: llega durante la espera de reinicio, no se reenvía
        serie.meter_en(0.5, ARRANQUE)
        inicio = time.monotonic()
        puente, parar, tarea, _ = await arrancar(
            lambda _c: serie, conector, config(espera_reinicio_s=3.0)
        )
        assert await esperar(lambda: len(conector.conexiones) == 1, timeout_s=3.0)
        assert time.monotonic() - inicio < 1.0
        assert conector.conexiones[0].enviados == []
        assert puente.contadores.serie_a_ws == 0
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF03_sin_linea_de_arranque_abre_el_ws_tras_3s():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        assert p.ESPERA_REINICIO_S == 3.0
        inicio = time.monotonic()
        _, parar, tarea, _ = await arrancar(lambda _c: serie, conector, config(espera_reinicio_s=3.0))
        assert await esperar(lambda: len(conector.conexiones) == 1, timeout_s=4.0)
        transcurrido = time.monotonic() - inicio
        assert 2.8 <= transcurrido <= 3.2
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF11_reintenta_tras_rechazos_y_conecta_al_cuarto_intento():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso([OSError(), OSError(), OSError()])
        inicio = time.monotonic()
        _, parar, tarea, _ = await arrancar(
            lambda _c: serie, conector, config(reintento_s=0.2), arranque_en=serie
        )
        assert await esperar(lambda: len(conector.conexiones) == 1, timeout_s=2.0)
        transcurrido = time.monotonic() - inicio
        assert 0.5 <= transcurrido <= 0.9
        assert conector.intentos == 4
        assert await esperar(lambda: PRESENTAR_LINEA in serie.escrito)
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF11_codigos_de_cierre_muestran_aviso_y_reintenta():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        _, parar, tarea, salida = await arrancar(
            lambda _c: serie, conector, config(), arranque_en=serie
        )
        assert p.REINTENTO_S == 2.0
        for n, (codigo, motivo) in enumerate(
            [(4001, "simulado"), (4002, "simulado"), (4003, "simulado")], start=1
        ):
            assert await esperar(lambda n=n: len(conector.conexiones) == n)
            conector.conexiones[-1].cerrar_desde_backend(codigo, motivo)
            assert await esperar(lambda n=n: len(conector.conexiones) == n + 1)
        assert any("codigo=4001" in linea for linea in salida)
        assert any("codigo=4002" in linea and "otro dispositivo" in linea for linea in salida)
        assert any("codigo=4003" in linea and "presentación" in linea for linea in salida)
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF12_caida_del_serie_cierra_el_ws_y_reabre_el_nuevo_serie():
    async def caso():
        serie1 = SerieFalso()
        serie2 = SerieFalso()
        serie1.meter(ARRANQUE)  # SIMULADO
        serie2.meter(ARRANQUE)  # SIMULADO
        series = [serie1, serie2]

        def fabrica(_config):
            # Primera apertura: serie1. Después, serie2 (la última queda para siempre).
            return series.pop(0) if len(series) > 1 else series[0]

        conector = ConectorWsFalso()
        _, parar, tarea, _ = await arrancar(fabrica, conector, config())
        assert await esperar(lambda: len(conector.conexiones) == 1 and PRESENTAR_LINEA in serie1.escrito)
        ws1 = conector.conexiones[0]
        serie1.fallar()  # SIMULADO: cable desenchufado
        assert await esperar(lambda: ws1.cerrado_con is not None, timeout_s=1.0)
        assert ws1.cerrado_con[0] == 1001
        assert await esperar(lambda: len(conector.conexiones) == 2 and PRESENTAR_LINEA in serie2.escrito)
        assert conector.conexiones[1] is not ws1
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF12_puerto_inexistente_lista_solo_nombres(monkeypatch):
    async def caso():
        monkeypatch.setattr(p, "puertos_disponibles", lambda: ["COM4", "COM5"])

        def fabrica_fallida(_config):
            raise OSError("puerto no encontrado (SIMULADO)")

        _, parar, tarea, salida = await arrancar(
            fabrica_fallida, ConectorWsFalso(), config(puerto="COM9")
        )
        await asyncio.sleep(0.2)
        assert any("COM4, COM5" in linea for linea in salida)
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF13_reinicio_con_ws_abierto_cierra_y_presenta_de_nuevo():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        _, parar, tarea, _ = await arrancar(lambda _c: serie, conector, config(), arranque_en=serie)
        assert await esperar(lambda: len(conector.conexiones) == 1 and PRESENTAR_LINEA in serie.escrito)
        ws1 = conector.conexiones[0]
        serie.meter(ARRANQUE)  # SIMULADO: el ESP32 se ha reiniciado con el WS abierto
        assert await esperar(lambda: len(conector.conexiones) == 2)
        assert ws1.cerrado_con is not None
        assert await esperar(lambda: serie.escrito.count(PRESENTAR_LINEA) == 2)
        serie.meter(PRESENTACION)  # SIMULADO: respuesta a la nueva presentación
        ws2 = conector.conexiones[1]
        assert await esperar(lambda: ws2.enviados == [PRESENTACION])
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF16_parar_cierra_ws_con_1000_y_serie_sin_escrituras_posteriores():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        _, parar, tarea, _ = await arrancar(lambda _c: serie, conector, config(), arranque_en=serie)
        assert await esperar(lambda: len(conector.conexiones) == 1 and PRESENTAR_LINEA in serie.escrito)
        ws = conector.conexiones[0]
        inicio = time.monotonic()
        assert await detener(parar, tarea) == 0
        assert time.monotonic() - inicio <= 2.0
        assert ws.cerrado_con is not None and ws.cerrado_con[0] == 1000
        assert serie.cerrado
        escritos = len(serie.escrito)
        await asyncio.sleep(0.2)
        assert len(serie.escrito) == escritos

    asyncio.run(caso())


def test_RF16_parar_con_serie_y_backend_caidos_termina_en_2s():
    async def caso():
        serie = SerieFalso()
        serie.fallar()  # SIMULADO: serie caído
        conector = ConectorWsFalso([ConnectionRefusedError() for _ in range(100)])
        _, parar, tarea, _ = await arrancar(lambda _c: serie, conector, config())
        await asyncio.sleep(0.2)
        inicio = time.monotonic()
        assert await detener(parar, tarea) == 0
        assert time.monotonic() - inicio <= 2.0

    asyncio.run(caso())
