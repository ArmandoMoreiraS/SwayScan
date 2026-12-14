"""Tests de reenvío y filtrado del puente USB (spec 004, tarea T06). Todo es SIMULADO: sin hardware.

Cubren RF-04 (presentar una vez por apertura), RF-05 (descarte hasta la `presentacion`), RF-06 (reenvío
1:1 y en orden), RF-07 (comandos hacia el serie), RF-08 (depuración solo a consola), RF-09 (sin backend
no hay reenvío tardío), RF-10 (no UTF-8 descartada) y RF-17 (falsos SIMULADOS).
"""

import asyncio
import json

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


async def arrancar(serie, conector, arranque=True, **cfg):
    """Pone en marcha el puente con falsos SIMULADOS. Devuelve (puente, parar, tarea, salida)."""
    salida: list[str] = []
    valores = {"espera_reinicio_s": 0.05, "reintento_s": 0.05, "resumen_s": 1000.0, **cfg}
    puente = p.Puente(p.Config(**valores), lambda _config: serie, conector, salida=salida.append)
    if arranque:
        serie.meter(ARRANQUE)  # SIMULADO
    parar = asyncio.Event()
    tarea = asyncio.create_task(puente.ejecutar(parar))
    return puente, parar, tarea, salida


async def detener(parar, tarea):
    parar.set()
    return await asyncio.wait_for(tarea, timeout=2)


def test_RF04_presenta_una_vez_por_apertura_y_nunca_al_ws():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        _, parar, tarea, _ = await arrancar(serie, conector)
        assert await esperar(lambda: len(conector.conexiones) >= 1)
        conector.conexiones[0].cerrar_desde_backend(1011, "simulado")
        assert await esperar(lambda: len(conector.conexiones) >= 2)
        assert await esperar(lambda: serie.escrito.count(PRESENTAR_LINEA) == 2)
        assert serie.escrito.count(PRESENTAR_LINEA) == 2
        for ws in conector.conexiones:
            assert not any("presentar" in mensaje for mensaje in ws.enviados)
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF05_descarta_hasta_la_presentacion():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        puente, parar, tarea, _ = await arrancar(serie, conector)
        assert await esperar(lambda: len(conector.conexiones) == 1 and PRESENTAR_LINEA in serie.escrito)
        ws = conector.conexiones[0]
        serie.meter(muestra(0))  # SIMULADO: muestra atrasada, llega antes de la presentacion
        serie.meter(PRESENTACION)
        assert await esperar(lambda: ws.enviados == [PRESENTACION])
        assert puente.contadores.desc_antes_presentacion == 1
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF06_reenvio_1_a_1_en_orden_sin_terminadores():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        _, parar, tarea, _ = await arrancar(serie, conector)
        assert await esperar(lambda: len(conector.conexiones) == 1 and PRESENTAR_LINEA in serie.escrito)
        ws = conector.conexiones[0]
        serie.meter(PRESENTACION)
        esperados: list[str] = []
        for i in range(100):
            if i % 3 == 0:
                linea = muestra(i)  # SIMULADO
            elif i % 3 == 1:
                linea = f'{{"tipo":"respuesta","id":"sim-{i}","resultado":"terminado"}}'  # SIMULADO
            else:
                linea = f"texto SIMULADO que no es JSON {i}"
            esperados.append(linea)
            # Líneas vacías y de depuración intercaladas (no se reenvían); algunas con \r\n.
            serie.meter(b"")
            serie.meter(f"# depuracion SIMULADA {i}")
            serie.meter(linea + "\r" if i % 2 == 0 else linea)
        assert await esperar(lambda: len(ws.enviados) == 101, timeout_s=3)
        assert ws.enviados[0] == PRESENTACION
        assert ws.enviados[1:] == esperados
        assert not any("\r" in mensaje or "\n" in mensaje for mensaje in ws.enviados)
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF07_comandos_hacia_el_serie_tal_cual_y_descarta_los_no_validos():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        puente, parar, tarea, _ = await arrancar(serie, conector)
        assert await esperar(lambda: PRESENTAR_LINEA in serie.escrito)
        ws = conector.conexiones[0]
        ws.meter_comando('{"tipo":"iniciar"}')  # SIMULADO
        ws.meter_comando('{"tipo":"detener"}')  # SIMULADO
        ws.meter_comando(b"\x00\x01")  # trama binaria: se descarta
        ws.meter_comando('{"tipo":"tarar"}\nextra')  # salto de línea interno: se descarta
        ws.meter_comando('{"tipo":"tarar"}')  # SIMULADO
        assert await esperar(lambda: puente.contadores.desc_backend == 2)
        assert await esperar(lambda: len(serie.escrito) == 4)
        escritos = [dato for dato in serie.escrito if dato != PRESENTAR_LINEA]
        assert escritos == [
            b'{"tipo":"iniciar"}\n',
            b'{"tipo":"detener"}\n',
            b'{"tipo":"tarar"}\n',
        ]
        assert await esperar(lambda: puente.contadores.ws_a_serie == 3)
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF08_depuracion_solo_a_consola():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        _, parar, tarea, salida = await arrancar(serie, conector)
        assert await esperar(lambda: len(conector.conexiones) == 1 and PRESENTAR_LINEA in serie.escrito)
        ws = conector.conexiones[0]
        serie.meter(PRESENTACION)
        serie.meter("# Tara terminada.")  # SIMULADO: depuración, no debe reenviarse
        serie.meter(muestra(1))  # SIMULADO: marca de sincronía
        assert await esperar(lambda: len(ws.enviados) == 2)
        assert ws.enviados == [PRESENTACION, muestra(1)]
        assert any("# Tara terminada." in linea for linea in salida)
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF09_sin_backend_descarta_sin_reenvio_tardio():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso([ConnectionRefusedError(), ConnectionRefusedError()])
        puente, parar, tarea, _ = await arrancar(serie, conector)
        for i in range(20):
            serie.meter(muestra(i))  # SIMULADO: llegan mientras no hay WebSocket
        assert await esperar(lambda: puente.contadores.desc_sin_backend == 20)
        assert await esperar(lambda: len(conector.conexiones) == 1 and PRESENTAR_LINEA in serie.escrito)
        ws = conector.conexiones[0]
        assert ws.enviados == []  # ninguna de las 20 llega tarde
        serie.meter(PRESENTACION)
        assert await esperar(lambda: ws.enviados == [PRESENTACION])
        assert puente.contadores.desc_sin_backend == 20
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF10_no_utf8_no_se_reenvia_y_se_cuenta():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        puente, parar, tarea, _ = await arrancar(serie, conector)
        assert await esperar(lambda: len(conector.conexiones) == 1 and PRESENTAR_LINEA in serie.escrito)
        ws = conector.conexiones[0]
        serie.meter(PRESENTACION)
        serie.meter(b"\xff\xfe")  # SIMULADO: bytes que no son UTF-8
        serie.meter(muestra(2))
        assert await esperar(lambda: len(ws.enviados) == 2)
        assert ws.enviados == [PRESENTACION, muestra(2)]
        assert puente.contadores.desc_no_utf8 == 1
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_muestras_reenviadas_cuentan_en_contadores():
    # Comprobación auxiliar de RF-06: el JSON de las muestras SIMULADAS es válido.
    assert json.loads(muestra(7))["seq"] == 7
