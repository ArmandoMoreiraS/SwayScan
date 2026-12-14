"""Tests de las funciones puras de `scripts/puente_usb.py` (spec 004, tarea T04). SIMULADO: sin hardware.

Cubren RF-01 (argumentos y valores efectivos), RF-08 (líneas de depuración), RF-10 (no UTF-8),
RF-15 (credenciales fuera de la salida) y RNF-06 (sin variables de entorno ni `.env` en el puente).
"""

import ast
from pathlib import Path

import falsos_puente  # noqa: F401  (inserta scripts/ en sys.path)
import puente_usb as p

RAIZ = Path(__file__).resolve().parents[2]
ARCHIVO_PUENTE = RAIZ / "scripts" / "puente_usb.py"


# --- (1) constantes y parser -------------------------------------------------------------


def test_constantes_por_defecto():
    assert p.PUERTO_DEFECTO == "COM3"
    assert p.BAUDIOS_DEFECTO == 115200
    assert p.URL_DEFECTO == "ws://localhost:8000/ws/dispositivo"
    assert p.ESPERA_REINICIO_S == 3.0
    assert p.REINTENTO_S == 2.0
    assert p.RESUMEN_S == 10.0
    assert p.PRESENTAR == '{"tipo":"presentar"}'


def test_parser_valores_por_defecto():
    args = p.construir_parser().parse_args([])
    assert args.puerto == "COM3"
    assert args.baudios == 115200
    assert args.url == "ws://localhost:8000/ws/dispositivo"


def test_parser_acepta_valores_explicitos():
    args = p.construir_parser().parse_args(
        ["--puerto", "COM9", "--baudios", "9600", "--url", "ws://x:1/ws/dispositivo"]
    )
    assert args.puerto == "COM9"
    assert args.baudios == 9600
    assert args.url == "ws://x:1/ws/dispositivo"


# --- (2) limpiar_url ------------------------------------------------------------------------


def test_limpiar_url_quita_credenciales():
    # Credenciales SIMULADAS (no son reales).
    limpia = p.limpiar_url("ws://usuario:clave@localhost:8000/ws/dispositivo")
    assert "usuario" not in limpia
    assert "clave" not in limpia
    assert limpia == "ws://localhost:8000/ws/dispositivo"


def test_limpiar_url_sin_credenciales_queda_igual():
    url = "ws://localhost:8000/ws/dispositivo"
    assert p.limpiar_url(url) == url


# --- (3) clasificar_linea -------------------------------------------------------------------


def test_clasificar_linea_vacia():
    assert p.clasificar_linea(b"\n") == ("vacia", "")
    assert p.clasificar_linea(b"\r\n") == ("vacia", "")


def test_clasificar_linea_depuracion():
    assert p.clasificar_linea(b"# Tara terminada.\r\n") == ("depuracion", "# Tara terminada.")


def test_clasificar_linea_mensaje():
    assert p.clasificar_linea(b'{"tipo":"muestra"}\r\n') == ("mensaje", '{"tipo":"muestra"}')


def test_clasificar_linea_no_utf8():
    categoria, _ = p.clasificar_linea(b"\xff\xfe\n")
    assert categoria == "no_utf8"


# --- (4) tipo_de ----------------------------------------------------------------------------


def test_tipo_de_mensaje_json_devuelve_su_tipo():
    assert p.tipo_de('{"tipo":"muestra","seq":1}') == "muestra"


def test_tipo_de_no_json_o_sin_tipo_string_es_none():
    assert p.tipo_de("texto que no es JSON") is None
    assert p.tipo_de("[1,2,3]") is None  # JSON que no es objeto
    assert p.tipo_de('{"tipo": 5}') is None  # tipo que no es string
    assert p.tipo_de("{}") is None  # sin campo tipo


# --- (5) formato_resumen --------------------------------------------------------------------


def test_formato_resumen_una_linea_con_contadores():
    # Valores SIMULADOS: distintos para comprobar que cada número aparece en su campo.
    c = p.Contadores(
        serie_a_ws=101,
        ws_a_serie=102,
        muestras=103,
        desc_sin_backend=104,
        desc_antes_presentacion=105,
        desc_no_utf8=106,
        desc_backend=107,
    )
    linea = p.formato_resumen(c, "12:00:00")
    assert "\n" not in linea
    for numero in ("101", "102", "103", "104", "105", "106", "107"):
        assert numero in linea
    for palabra in ("sin_backend", "antes_presentacion", "no_utf8", "backend"):
        assert palabra in linea


# --- (6) el puente no lee variables de entorno ni .env (RNF-06) -----------------------------


def _cadenas_de_codigo(arbol: ast.AST) -> list[str]:
    """Cadenas literales que no son docstrings (los docstrings pueden citar `.env`)."""
    docstrings: set[int] = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            cuerpo = nodo.body
            if cuerpo and isinstance(cuerpo[0], ast.Expr) and isinstance(cuerpo[0].value, ast.Constant):
                docstrings.add(id(cuerpo[0].value))
    return [
        nodo.value
        for nodo in ast.walk(arbol)
        if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str) and id(nodo) not in docstrings
    ]


def test_puente_no_usa_entorno_ni_dotenv():
    texto = ARCHIVO_PUENTE.read_text(encoding="utf-8")
    arbol = ast.parse(texto)
    # Ningún acceso a variables de entorno ni a dotenv en el código.
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Attribute):
            assert nodo.attr not in ("environ", "getenv"), nodo.attr
        if isinstance(nodo, ast.Name):
            assert nodo.id not in ("environ", "getenv", "dotenv"), nodo.id
        if isinstance(nodo, (ast.Import, ast.ImportFrom)):
            nombres = [a.name for a in nodo.names] + [getattr(nodo, "module", "") or ""]
            assert not any("dotenv" in n for n in nombres)
    # Ninguna cadena de código (no docstring) menciona .env.
    assert not any(".env" in cadena for cadena in _cadenas_de_codigo(arbol))


def test_import_serial_solo_con_sangria():
    # `import serial` solo dentro de una función (import perezoso), nunca en la columna 0.
    for linea in ARCHIVO_PUENTE.read_text(encoding="utf-8").splitlines():
        if linea.lstrip().startswith("import serial"):
            assert linea[0] in (" ", "\t"), linea
