"""Tests no funcionales del puente USB (spec 004, tarea T09). SIMULADO: sin hardware ni reloj real de 60 s.

Cubren RNF-01 (latencia serie->WS y WS->serie), RNF-02 (ritmo sostenido sin pérdidas ni duplicados) y
RNF-05 (memoria acotada y sin colas con el WS caído).

ESCALADO: la spec pide 60 s de prueba de latencia; aquí se usan `DURACION_S` segundos para que la suite
sea rápida. Para la prueba completa, subir `DURACION_S` a 60 a mano.
"""

import asyncio
import json
import time
import tracemalloc

import falsos_puente  # noqa: F401  (inserta scripts/ en sys.path)
import puente_usb as p
from falsos_puente import ConectorWsFalso, SerieFalso, esperar

# Escalado de la spec (RNF-01: 60 s reales; aquí 6 s). Ver docstring del módulo.
DURACION_S = 6
# Escalado de RNF-02: 6000 muestras metidas de golpe en lugar de 10 min reales a 10 Hz.
MUESTRAS_RITMO = 6000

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


async def arrancar(serie, conector, **cfg):
    """Pone en marcha el puente con falsos SIMULADOS. Devuelve (puente, parar, tarea, salida)."""
    salida: list[str] = []
    valores = {"espera_reinicio_s": 0.05, "reintento_s": 0.05, "resumen_s": 1000.0, **cfg}
    puente = p.Puente(p.Config(**valores), lambda _config: serie, conector, salida=salida.append)
    serie.meter(ARRANQUE)  # SIMULADO
    parar = asyncio.Event()
    tarea = asyncio.create_task(puente.ejecutar(parar))
    return puente, parar, tarea, salida


async def detener(parar, tarea):
    parar.set()
    return await asyncio.wait_for(tarea, timeout=2)


def percentil(valores, fraccion):
    ordenados = sorted(valores)
    return ordenados[min(len(ordenados) - 1, int(fraccion * len(ordenados)))]


def test_RNF01_latencia_serie_ws_y_ws_serie_dentro_de_limites():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        _, parar, tarea, _ = await arrancar(serie, conector)
        assert await esperar(lambda: len(conector.conexiones) == 1 and PRESENTAR_LINEA in serie.escrito)
        ws = conector.conexiones[0]
        serie.meter(PRESENTACION)
        assert await esperar(lambda: len(ws.enviados) == 1)

        # Ritmo de 10 mensajes/s durante DURACION_S: una muestra y un comando cada 100 ms.
        t_muestras: list[float] = []
        t_comandos: list[float] = []
        inicio = time.monotonic()
        for i in range(int(DURACION_S / 0.1)):
            t_muestras.append(time.monotonic())
            serie.meter(muestra(i))  # SIMULADO
            t_comandos.append(time.monotonic())
            ws.meter_comando(f'{{"tipo":"iniciar","n":{i}}}')  # SIMULADO
            await asyncio.sleep(max(0.0, inicio + (i + 1) * 0.1 - time.monotonic()))

        n = len(t_muestras)
        assert await esperar(lambda: len(ws.enviados) == 1 + n, timeout_s=5)
        assert await esperar(lambda: len(serie.escrito) == 1 + n, timeout_s=5)
        lat_serie_ws = [ws.instantes_envio[1 + i] - t_muestras[i] for i in range(n)]
        lat_ws_serie = [serie.instantes_escritura[1 + i] - t_comandos[i] for i in range(n)]
        assert percentil(lat_serie_ws, 0.95) < 0.020
        assert max(lat_serie_ws) < 0.100
        assert percentil(lat_ws_serie, 0.95) < 0.020
        assert max(lat_ws_serie) < 0.100
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RNF02_seis_mil_muestras_en_orden_sin_perdidas_ni_duplicados():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        _, parar, tarea, _ = await arrancar(serie, conector)
        assert await esperar(lambda: len(conector.conexiones) == 1 and PRESENTAR_LINEA in serie.escrito)
        ws = conector.conexiones[0]
        serie.meter(PRESENTACION)
        assert await esperar(lambda: len(ws.enviados) == 1)
        for seq in range(MUESTRAS_RITMO):
            serie.meter(muestra(seq))  # SIMULADO: velocidad máxima, no 10 Hz reales
        assert await esperar(lambda: len(ws.enviados) == 1 + MUESTRAS_RITMO, timeout_s=14)
        seqs = [json.loads(mensaje)["seq"] for mensaje in ws.enviados[1:]]
        assert seqs == list(range(MUESTRAS_RITMO))  # en orden, sin pérdidas ni duplicados
        assert len(set(seqs)) == MUESTRAS_RITMO
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RNF05_memoria_acotada_con_ws_conectado():
    async def caso():
        serie = SerieFalso()
        conector = ConectorWsFalso()
        _, parar, tarea, _ = await arrancar(serie, conector)
        assert await esperar(lambda: len(conector.conexiones) == 1 and PRESENTAR_LINEA in serie.escrito)
        ws = conector.conexiones[0]
        serie.meter(PRESENTACION)
        assert await esperar(lambda: len(ws.enviados) == 1)
        tracemalloc.start()
        try:
            for seq in range(600):
                serie.meter(muestra(seq))  # SIMULADO
            assert await esperar(lambda: len(ws.enviados) == 601, timeout_s=5)
            memoria_600 = tracemalloc.get_traced_memory()[0]
            for seq in range(600, MUESTRAS_RITMO):
                serie.meter(muestra(seq))  # SIMULADO
            assert await esperar(lambda: len(ws.enviados) == 1 + MUESTRAS_RITMO, timeout_s=14)
            memoria_6000 = tracemalloc.get_traced_memory()[0]
        finally:
            tracemalloc.stop()
        assert memoria_6000 - memoria_600 < 10 * 1024 * 1024
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())


def test_RNF05_con_ws_caido_solo_hay_contador_y_sin_tareas_nuevas():
    async def caso():
        serie = SerieFalso()

        async def conector_caido(_url):
            raise ConnectionRefusedError()  # SIMULADO: el backend nunca responde

        puente, parar, tarea, _ = await arrancar(serie, conector_caido)
        await asyncio.sleep(0.1)
        tareas_antes = len(asyncio.all_tasks())
        tracemalloc.start()
        try:
            for seq in range(MUESTRAS_RITMO):
                serie.meter(muestra(seq))  # SIMULADO: sin WebSocket, todas se descartan
            assert await esperar(lambda: puente.contadores.desc_sin_backend == MUESTRAS_RITMO, 14)
            memoria = tracemalloc.get_traced_memory()[0]
        finally:
            tracemalloc.stop()
        assert len(asyncio.all_tasks()) == tareas_antes
        assert memoria < 10 * 1024 * 1024
        assert puente.contadores.desc_sin_backend == MUESTRAS_RITMO
        assert await detener(parar, tarea) == 0

    asyncio.run(caso())
