"""Tests de la consola, el resumen periódico y los secretos del puente USB (spec 004, tarea T08). SIMULADO.

Cubren RF-01 (valores efectivos al arrancar), RF-14 (resumen y eventos con hora; sin contenido de
mensajes), RF-15 (la URL con credenciales no aparece en la salida) y RF-17 (falsos SIMULADOS).
"""

import asyncio
import re

import falsos_puente  # noqa: F401  (inserta scripts/ en sys.path)
import puente_usb as p
from falsos_puente import ConectorWsFalso, SerieFalso, esperar

# Líneas SIMULADAS del ESP32 (no son datos reales).
ARRANQUE = "# SwayScan swayscan-fw-0.2-usb (contrato 1.0) SIMULADO"
PRESENTACION = (
    '{"tipo":"presentacion","contrato":"1.0","firmware":"swayscan-fw-0.2-usb","origen":"simulado"}'
)  # SIMULADO
PRESENTAR_LINEA = b'{"tipo":"presentar"}\n'
PATRON_HORA = re.compile(r"^\[\d{2}:\d{2}:\d{2}\] ")
PATRON_RESUMEN = re.compile(
    r"serie->ws=(\d+) \(muestras=(\d+)\) ws->serie=(\d+) descartes: "
    r"sin_backend=(\d+) antes_presentacion=(\d+) no_utf8=(\d+) backend=(\d+)"
)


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


def test_RF14_resumen_periodico_con_contadores_y_sin_contenido_de_mensajes():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        puente, parar, tarea, salida = await arrancar(serie, conector, resumen_s=0.2)
        assert await esperar(lambda: len(conector.conexiones) == 1 and PRESENTAR_LINEA in serie.escrito)
        ws = conector.conexiones[0]
        serie.meter(PRESENTACION)
        serie.meter("# depuracion SIMULADA")  # SIMULADO
        for seq in range(30):
            serie.meter(muestra(seq))
        serie.meter('{"tipo":"respuesta","id":"sim-1","resultado":"terminado"}')  # SIMULADO
        ws.meter_comando('{"tipo":"iniciar"}')  # SIMULADO
        assert await esperar(lambda: len(ws.enviados) == 32 and len(serie.escrito) == 2)
        resumenes_antes = sum("resumen:" in linea for linea in salida)
        # Un resumen posterior a todo el tráfico refleja los contadores finales.
        assert await esperar(lambda: sum("resumen:" in linea for linea in salida) >= resumenes_antes + 2)
        assert await detener(parar, tarea) == 0

        resumenes = [linea for linea in salida if "resumen:" in linea]
        assert len(resumenes) >= 2
        assert not any("celdas_crudo" in linea or '"seq"' in linea for linea in salida)
        assert all(PATRON_HORA.match(linea) for linea in salida)
        assert any("-> ESP32: " in linea for linea in salida)
        assert any("<- ESP32: " in linea for linea in salida)
        assert any("# depuracion SIMULADA" in linea for linea in salida)

        coincidencia = PATRON_RESUMEN.search(resumenes[-1])
        assert coincidencia is not None
        serie_ws, muestras, ws_serie = (int(coincidencia.group(i)) for i in (1, 2, 3))
        assert serie_ws == len(ws.enviados) - 1  # menos la presentación
        assert serie_ws == puente.contadores.serie_a_ws
        assert muestras == 30 == puente.contadores.muestras
        assert ws_serie == 1 == puente.contadores.ws_a_serie

    asyncio.run(caso())


def test_RF14_reintentos_con_la_misma_causa_avisan_una_vez():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso([OSError() for _ in range(5)])
        _, parar, tarea, salida = await arrancar(serie, conector, reintento_s=0.02)
        assert await esperar(lambda: len(conector.conexiones) == 1)
        assert sum("websocket no conecta" in linea for linea in salida) == 1
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF14_cambiar_la_causa_produce_otro_aviso():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso([OSError(), ConnectionRefusedError(), ConnectionRefusedError()])
        _, parar, tarea, salida = await arrancar(serie, conector, reintento_s=0.02)
        assert await esperar(lambda: len(conector.conexiones) == 1)
        assert sum("websocket no conecta" in linea for linea in salida) == 2
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RF15_url_con_credenciales_no_aparece_en_la_salida():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso([OSError(), OSError(), OSError()])
        url = "ws://usuario:clave@localhost:8000/ws/dispositivo"  # credenciales SIMULADAS
        _, parar, tarea, salida = await arrancar(serie, conector, url=url)
        assert await esperar(lambda: len(conector.conexiones) == 1)
        assert await detener(parar, tarea) == 0
        texto = "\n".join(salida)
        assert "clave" not in texto
        assert "usuario" not in texto
        assert "ws://localhost:8000/ws/dispositivo" in texto

    asyncio.run(caso())


def _conector_que_para_tras_un_intento(parar_evento):
    """Conector SIMULADO: al primer intento para el puente (en el propio bucle) y falla."""

    async def conectar(_url):
        parar_evento.set()
        raise ConnectionRefusedError()

    return conectar


def test_RF01_main_muestra_puerto_baudios_y_url_efectivos(capsys):
    parar = asyncio.Event()
    serie = SerieFalso()
    serie.meter(ARRANQUE)  # SIMULADO
    codigo = p.main(
        ["--puerto", "COM9", "--baudios", "9600", "--url", "ws://x:1/ws/dispositivo"],
        abrir_serie=lambda _config: serie,
        conectar_ws=_conector_que_para_tras_un_intento(parar),
        parar=parar,
    )
    salida = capsys.readouterr().out
    assert codigo == 0
    assert "COM9" in salida
    assert "9600" in salida
    assert "ws://x:1/ws/dispositivo" in salida


def test_RF01_main_sin_argumentos_usa_valores_por_defecto(capsys):
    parar = asyncio.Event()
    serie = SerieFalso()
    serie.meter(ARRANQUE)  # SIMULADO
    codigo = p.main(
        [],
        abrir_serie=lambda _config: serie,
        conectar_ws=_conector_que_para_tras_un_intento(parar),
        parar=parar,
    )
    salida = capsys.readouterr().out
    assert codigo == 0
    assert p.PUERTO_DEFECTO in salida
    assert str(p.BAUDIOS_DEFECTO) in salida
    assert p.URL_DEFECTO in salida
