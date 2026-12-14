"""Tests del difusor del stream y de la cola por cliente (spec 005, plan §3.2, RF-13, RF-14, RNF-03).

Los mensajes son de prueba (SIMULADO): no contienen datos de personas ni de mediciones reales.
"""

import asyncio
import inspect
import json
import time

from app.ws.difusor import MAX_MUESTRAS_PENDIENTES, Difusor


def muestra(seq: int) -> dict:
    """Mensaje `muestra` mínimo (SIMULADO)."""
    return {"tipo": "muestra", "seq": seq, "prueba_id": "p-simulada"}


def control(tipo: str) -> dict:
    """Mensaje de control mínimo (SIMULADO)."""
    return {"tipo": tipo}


def seqs(textos: list[str]) -> list[int]:
    """Extrae los `seq` de una lista de textos JSON de muestras."""
    return [json.loads(t)["seq"] for t in textos]


async def consumir(cliente, n: int) -> list[str]:
    """Consume `n` mensajes del cliente."""
    return [await cliente.siguiente() for _ in range(n)]


def test_maximo_de_muestras_pendientes_es_50():
    assert MAX_MUESTRAS_PENDIENTES == 50


def test_el_inicial_es_el_primer_mensaje_aunque_se_publique_antes_de_consumir():
    async def caso():
        difusor = Difusor()
        inicial = {"tipo": "estado", "contrato": "1.0", "dispositivo": {}, "prueba": None}
        cliente = difusor.registrar(inicial)
        difusor.publicar(muestra(0))
        difusor.publicar(muestra(1))
        primero = await cliente.siguiente()
        assert json.loads(primero) == inicial

    asyncio.run(caso())


def test_tres_clientes_reciben_los_mismos_mensajes_en_orden_y_quitar_uno_no_afecta():
    async def caso():
        difusor = Difusor()
        clientes = [difusor.registrar(control("estado")) for _ in range(3)]
        for n in range(20):
            difusor.publicar(muestra(n))
        recibidos = [await consumir(c, 21) for c in clientes]
        for lista in recibidos:
            assert json.loads(lista[0])["tipo"] == "estado"
            assert seqs(lista[1:]) == list(range(20))
        assert recibidos[0] == recibidos[1] == recibidos[2]

        difusor.quitar(clientes[0])
        difusor.publicar(muestra(20))
        assert seqs(await consumir(clientes[1], 1)) == [20]
        assert seqs(await consumir(clientes[2], 1)) == [20]

    asyncio.run(caso())


def test_cliente_lento_conserva_las_50_mas_nuevas():
    async def caso():
        difusor = Difusor()
        cliente = difusor.registrar(control("estado"))
        await consumir(cliente, 1)
        for n in range(200):
            difusor.publicar(muestra(n))
        assert cliente.muestras_pendientes == 50
        assert cliente.descartadas == 150
        recibidos = seqs(await consumir(cliente, 50))
        assert recibidos == list(range(150, 200))
        assert recibidos == sorted(recibidos)

    asyncio.run(caso())


def test_mezcla_de_control_y_muestras_conserva_el_control():
    async def caso():
        difusor = Difusor()
        cliente = difusor.registrar(control("estado"))
        difusor.publicar(control("prueba_iniciada"))
        for n in range(120):
            difusor.publicar(muestra(n))
        difusor.publicar(control("prueba_terminada"))
        recibidos = await consumir(cliente, 1 + 1 + 50 + 1)
        tipos = [json.loads(t)["tipo"] for t in recibidos]
        assert tipos[0] == "estado"
        assert tipos[1] == "prueba_iniciada"
        assert tipos[-1] == "prueba_terminada"
        assert seqs(recibidos[2:-1]) == list(range(70, 120))

    asyncio.run(caso())


def test_mensajes_de_control_nunca_se_descartan():
    async def caso():
        difusor = Difusor()
        cliente = difusor.registrar(control("estado"))
        difusor.publicar(control("dispositivo"))
        difusor.publicar(control("prueba_iniciada"))
        for n in range(1000):
            difusor.publicar(muestra(n))
        difusor.publicar(control("prueba_terminada"))
        recibidos = await consumir(cliente, cliente.muestras_pendientes + 4)
        tipos = [json.loads(t)["tipo"] for t in recibidos]
        assert tipos[:3] == ["estado", "dispositivo", "prueba_iniciada"]
        assert tipos[-1] == "prueba_terminada"
        assert len([t for t in tipos if t == "muestra"]) == 50

    asyncio.run(caso())


def test_cliente_que_consume_al_ritmo_no_pierde_ninguna():
    async def caso():
        difusor = Difusor()
        cliente = difusor.registrar(control("estado"))
        recibidos: list[str] = []

        async def consumidor():
            while len(recibidos) < 201:
                recibidos.append(await cliente.siguiente())

        tarea = asyncio.create_task(consumidor())
        for n in range(200):
            difusor.publicar(muestra(n))
            await asyncio.sleep(0)
        await asyncio.wait_for(tarea, timeout=2.0)
        assert seqs(recibidos[1:]) == list(range(200))
        assert cliente.descartadas == 0

    asyncio.run(caso())


def test_publicar_no_es_corrutina_y_no_lanza_con_clientes_problematicos():
    difusor = Difusor()
    assert not inspect.iscoroutinefunction(difusor.publicar)

    async def caso():
        sin_consumir = difusor.registrar(control("estado"))
        cerrado = difusor.registrar(control("estado"))
        difusor.quitar(cerrado)
        # Publicar no espera ni lanza aunque haya clientes sin consumir y uno ya cerrado
        for n in range(100):
            assert difusor.publicar(muestra(n)) is None
        assert sin_consumir.muestras_pendientes == 50

    asyncio.run(caso())


def test_resumen_de_descartes_se_agrega_y_se_resetea():
    async def caso():
        difusor = Difusor()
        assert difusor.resumen_descartes() is None
        cliente = difusor.registrar(control("estado"))
        for n in range(60):
            difusor.publicar(muestra(n))
        resumen = difusor.resumen_descartes()
        assert resumen == (
            "Muestras descartadas a clientes lentos del stream: 10 en el último intervalo"
        )
        assert difusor.resumen_descartes() is None

        # Los descartes de un cliente ya quitado también cuentan en el siguiente resumen
        for n in range(60):
            difusor.publicar(muestra(n))
        difusor.quitar(cliente)
        assert difusor.resumen_descartes() == (
            "Muestras descartadas a clientes lentos del stream: 60 en el último intervalo"
        )
        assert difusor.resumen_descartes() is None

    asyncio.run(caso())


def test_resumen_de_descartes_no_contiene_el_contenido_de_los_mensajes():
    async def caso():
        difusor = Difusor()
        difusor.registrar(control("estado"))
        for n in range(60):
            difusor.publicar({"tipo": "muestra", "seq": n, "marca": "MARCA_SIMULADA_42"})
        resumen = difusor.resumen_descartes()
        assert resumen is not None
        assert "MARCA_SIMULADA_42" not in resumen
        assert "seq" not in resumen

    asyncio.run(caso())


def test_mil_publicaciones_con_tres_clientes_en_menos_de_un_segundo():
    async def caso():
        difusor = Difusor()
        for _ in range(3):
            difusor.registrar(control("estado"))
        inicio = time.perf_counter()
        for n in range(1000):
            difusor.publicar(muestra(n))
        assert time.perf_counter() - inicio < 1.0

    asyncio.run(caso())


def test_siguiente_espera_hasta_que_haya_mensaje():
    async def caso():
        difusor = Difusor()
        cliente = difusor.registrar(control("estado"))
        await cliente.siguiente()  # consume el inicial

        async def publicar_tarde():
            await asyncio.sleep(0.01)
            difusor.publicar(muestra(7))

        tarea = asyncio.create_task(publicar_tarde())
        recibido = await asyncio.wait_for(cliente.siguiente(), timeout=2.0)
        await tarea
        assert json.loads(recibido)["seq"] == 7

    asyncio.run(caso())
