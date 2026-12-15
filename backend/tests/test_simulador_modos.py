"""Tests de los modos `pierde_primera` e `iniciar_sin_respuesta` del simulador del ESP32 (enmienda 002, D-014).

**SIMULADO:** el simulador y sus datos son inventados; aquí solo se comprueban las respuestas que emite.
Se carga `scripts/simulador_esp32.py` por ruta (no es un paquete) y se usa un `ws` falso que guarda lo enviado.
"""

import asyncio
import importlib.util
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def _cargar_simulador():
    ruta = RAIZ / "scripts" / "simulador_esp32.py"
    spec = importlib.util.spec_from_file_location("simulador_esp32_modos", ruta)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = modulo
    spec.loader.exec_module(modulo)
    return modulo


SIM = _cargar_simulador()


class WsFalso:
    """Guarda cada trama enviada por el simulador, ya decodificada."""

    def __init__(self):
        self.enviados: list[dict] = []

    async def send(self, texto: str) -> None:
        self.enviados.append(json.loads(texto))

    def respuestas(self) -> list[dict]:
        return [m for m in self.enviados if m.get("tipo") == "respuesta"]

    def muestras(self) -> list[dict]:
        return [m for m in self.enviados if m.get("tipo") == "muestra"]


def _comando(tipo: str, id_cmd: str, **extra) -> str:
    return json.dumps({"tipo": tipo, "id": id_cmd, **extra})


def test_modos_nuevos_estan_en_la_lista():
    assert "pierde_primera" in SIM.MODOS
    assert "iniciar_sin_respuesta" in SIM.MODOS


def test_pierde_primera_descarta_la_primera_respuesta_de_cada_id(monkeypatch):
    monkeypatch.setattr(SIM, "RETARDO_TARA_S", 0)

    async def escenario():
        sim = SIM.Simulador("ws://no-se-usa", modo="pierde_primera")
        ws = WsFalso()
        # El backend envía cada comando y, sin respuesta, lo reenvía con el mismo id
        await sim._procesar_comando(ws, _comando("iniciar", "c1", prueba_id="p1"))
        await sim._procesar_comando(ws, _comando("iniciar", "c1", prueba_id="p1"))
        await sim._procesar_comando(ws, _comando("detener", "c2", prueba_id="p1"))
        await sim._procesar_comando(ws, _comando("detener", "c2", prueba_id="p1"))
        await sim._procesar_comando(ws, _comando("tarar", "c3", lecturas=30))
        await sim._procesar_comando(ws, _comando("tarar", "c3", lecturas=30))
        sim._parar_muestras()

        respuestas = ws.respuestas()
        assert [r["id"] for r in respuestas] == ["c1", "c2", "c3"]
        assert [r["resultado"] for r in respuestas] == ["aceptado", "aceptado", "terminado"]
        assert len(respuestas[2]["vacio_crudo"]) == 4

    asyncio.run(escenario())


def test_pierde_primera_no_altera_las_muestras(monkeypatch):
    async def escenario():
        sim = SIM.Simulador("ws://no-se-usa", modo="pierde_primera", hz=100)
        ws = WsFalso()
        await sim._procesar_comando(ws, _comando("iniciar", "c1", prueba_id="p1"))
        await asyncio.sleep(0.1)
        sim._parar_muestras()

        assert len(ws.muestras()) >= 3
        assert all(m["prueba_id"] == "p1" for m in ws.muestras())

    asyncio.run(escenario())


def test_iniciar_sin_respuesta_arranca_muestras_y_nunca_confirma(monkeypatch):
    async def escenario():
        sim = SIM.Simulador("ws://no-se-usa", modo="iniciar_sin_respuesta", hz=100)
        ws = WsFalso()
        await sim._procesar_comando(ws, _comando("iniciar", "c1", prueba_id="p1"))
        await sim._procesar_comando(ws, _comando("iniciar", "c1", prueba_id="p1"))
        await asyncio.sleep(0.1)

        assert ws.respuestas() == []
        assert len(ws.muestras()) >= 3

        # El `detener` con el mismo prueba_id se responde y para las muestras
        await sim._procesar_comando(ws, _comando("detener", "c2", prueba_id="p1"))
        assert [r["id"] for r in ws.respuestas()] == ["c2"]
        assert ws.respuestas()[0]["resultado"] == "aceptado"
        antes = len(ws.muestras())
        await asyncio.sleep(0.1)
        assert len(ws.muestras()) == antes

    asyncio.run(escenario())
