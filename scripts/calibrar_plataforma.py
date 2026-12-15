"""Script de laboratorio para calibrar la plataforma (spec 003, plan §3.6; tarea T31).

Habla con la API REST de calibración del backend (REST v1.2): inicia un procedimiento, muestra la
indicación de cada paso, espera la confirmación de la persona (o mueve la pesa virtual del simulador),
envía las capturas y muestra el resultado. Solo usa la biblioteca estándar.

**Con `--simulado` todos los datos son SIMULADOS**: arranca `scripts/simulador_esp32.py` en el mismo
proceso, no pide Enter y todas las líneas de salida van marcadas con `SIMULADO:`. No representa a ninguna
persona ni a la plataforma real.

Uso (desde la raíz del repositorio):

    python scripts/calibrar_plataforma.py calibrar --sensibilidades sens.json --pesas 20lb=9.072 10lb=4.536
    python scripts/calibrar_plataforma.py calibrar --simulado
    python scripts/calibrar_plataforma.py validar-rapida
    python scripts/calibrar_plataforma.py estado | listar
    python scripts/calibrar_plataforma.py retirar --id <uuid> --motivo "estructura movida"

`sens.json` = `{"C1": <cuentas/kg>, "C2": ..., "C3": ..., "C4": ...}`: lo crea la persona y no está en el
repositorio. Códigos de salida: 0 aceptada o pasa, 1 rechazada o falla, 2 error de uso o de comunicación.

Las funciones `Cliente` y `ejecutar_procedimiento` se pueden importar sin ejecutar nada; las usa también la
verificación automática (`scripts/verificacion/grupo_calibracion.py`).
"""

import argparse
import asyncio
import contextlib
import json
import sys
import urllib.error
import urllib.request

URL_POR_DEFECTO = "http://127.0.0.1:8000"
# Tiempo máximo de una petición. `POST …/capturas` dura ≈ 4 s (plan 003 R4).
TIMEOUT_S = 15
# Pesas nominales SIMULADAS (solo con `--simulado`; la masa verificada la aporta la persona en real).
PESAS_SIMULADAS_KG = {"20lb": 9.072, "10lb": 4.536}
# Peso de la persona SIMULADA y su incertidumbre (kg). En real la incertidumbre es 0.1 kg (RF-13).
PESO_PERSONA_SIMULADO_KG = 70.0
INCERTIDUMBRE_PERSONA_KG = 0.1
# Reintentos de un mismo paso que se permiten con el simulador antes de dar error (evita bucles).
REINTENTOS_SIMULADO = 3
# Etiqueta que antecede a toda línea cuando el procedimiento es SIMULADO.
ETIQUETA_SIMULADO = "SIMULADO: "
# Traducción de los motivos de rechazo de una captura (plan §3.1).
MOTIVOS_ES = {
    "saturacion": "una celda satura (fuera del rango del HX711)",
    "lecturas_insuficientes": "hay pocas lecturas válidas en la captura",
    "dispersion_excesiva": "la señal fluctúa demasiado (dispersión excesiva)",
    "deriva_excesiva": "el cero deriva entre el vacío anterior y el posterior",
}
# Prefijo de las líneas de salida (vacío salvo con `--simulado`).
_prefijo = ""


class ErrorUso(Exception):
    """Error de uso de la línea de órdenes (falta un argumento o un fichero no es válido)."""


class ErrorComunicacion(Exception):
    """No hay conexión con el backend. Se convierte en código de salida 2 (no es `SystemExit`,
    para que la verificación automática pueda capturarlo como cualquier otro error)."""


class ErrorProcedimiento(Exception):
    """El backend ha respondido con un error de dominio (`{"error": {...}}`)."""


def mostrar(texto: str = "") -> None:
    """Imprime una línea con la etiqueta SIMULADO cuando corresponde."""
    print(_prefijo + texto)


class Cliente:
    """Cliente HTTP mínimo contra la API del backend (solo `urllib`)."""

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    def peticion(self, metodo: str, ruta: str, cuerpo=None, timeout: float = TIMEOUT_S) -> tuple[int, object]:
        """Hace una petición. Devuelve (código, cuerpo JSON o texto). Un error HTTP devuelve su cuerpo.

        Un fallo de red lanza `ErrorComunicacion`. Nunca se imprimen cabeceras ni variables de entorno.
        """
        datos = None
        cabeceras = {}
        if cuerpo is not None:
            datos = json.dumps(cuerpo).encode("utf-8")
            cabeceras["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base_url + ruta, data=datos, method=metodo, headers=cabeceras)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                estado, bruto = resp.status, resp.read()
        except urllib.error.HTTPError as ex:
            estado, bruto = ex.code, ex.read()
        except (urllib.error.URLError, OSError):
            raise ErrorComunicacion(f"No hay conexión con el backend en {self.base_url}") from None
        texto = bruto.decode("utf-8", errors="replace")
        try:
            return estado, json.loads(texto)
        except ValueError:
            return estado, texto


def _mensaje_error(codigo: int, cuerpo: object) -> str:
    """Texto en español de un error de la API: código HTTP, código de dominio y mensaje."""
    if isinstance(cuerpo, dict) and isinstance(cuerpo.get("error"), dict):
        error = cuerpo["error"]
        return f"HTTP {codigo} {error.get('codigo', '')}: {error.get('mensaje', '')}".strip()
    return f"HTTP {codigo}"


def _llamar(cliente: Cliente, metodo: str, ruta: str, cuerpo=None, esperado: int = 200) -> dict:
    """Petición que debe devolver `esperado`; si no, lanza `ErrorProcedimiento` con el mensaje del backend."""
    codigo, respuesta = cliente.peticion(metodo, ruta, cuerpo)
    if codigo != esperado:
        raise ErrorProcedimiento(_mensaje_error(codigo, respuesta))
    return respuesta


def _indicacion_pesa(paso: dict) -> str:
    return paso.get("indicacion") or f"Paso {paso['id']}"


def _confirmar_real(paso: dict) -> None:
    """Muestra la indicación del paso y espera a que la persona pulse Enter."""
    mostrar(_indicacion_pesa(paso))
    input("Pulse Enter cuando esté listo... ")


def _confirmar_simulado(paso: dict) -> None:
    """Muestra la indicación del paso. Con el simulador no hace falta Enter."""
    mostrar(_indicacion_pesa(paso))


def _no_preparar(paso: dict) -> None:
    """Preparación vacía (en real la persona prepara la plataforma)."""


def preparar_simulado(sim, paso: dict, masas: dict, peso_persona_kg: float) -> None:
    """Coloca la carga SIMULADA del paso en el simulador: pesa virtual, persona o vacío (plan 003 §3.5).

    `masas` = `{"20lb": kg, "10lb": kg}` (SIMULADAS). Los pasos de la persona empiezan por `P:`.
    """
    if paso["id"].startswith("P:"):
        if paso["tipo"] == "carga":
            sim.colocar_persona(peso_persona_kg)
        else:
            sim.quitar_pesa()
        return
    if paso["tipo"] == "carga":
        pos = paso["posicion"]
        sim.colocar_pesa(masas[paso["pesa"]], pos["x_mm"], pos["y_mm"])
    else:
        sim.quitar_pesa()


async def ejecutar_procedimiento(
    cliente: Cliente,
    tipo: str,
    preparar,
    confirmar,
    *,
    peso_persona_kg: float | None = None,
    incertidumbre_kg: float = INCERTIDUMBRE_PERSONA_KG,
    intentos_maximos: int | None = None,
    **cuerpo,
) -> dict:
    """Ejecuta un procedimiento completo (`calibracion` o `validacion_rapida`) y devuelve su resultado final.

    Crea el procedimiento (`POST /calibraciones` o `/validaciones-rapidas`, con `cuerpo` como cuerpo JSON).
    Mientras haya `siguiente_paso`: llama a `preparar(paso)` y `confirmar(paso)`, envía `POST …/capturas`
    (con `peso_referencia_kg` e `incertidumbre_kg` en el paso `P:carga`) y, si `captura.valida` es falso,
    imprime los motivos y repite el paso. `intentos_maximos` (None = sin límite) corta los rechazos seguidos.
    Las peticiones se hacen en un hilo (`asyncio.to_thread`) para no bloquear el simulador.
    """
    base = "/calibraciones" if tipo == "calibracion" else "/validaciones-rapidas"
    creado = await asyncio.to_thread(_llamar, cliente, "POST", base, cuerpo or None, 201)
    procedimiento = creado["procedimiento"]
    resultado = None
    rechazos_seguidos = 0
    while procedimiento["siguiente_paso"] is not None:
        paso = procedimiento["siguiente_paso"]
        preparar(paso)
        confirmar(paso)
        cuerpo_captura = {"paso": paso["id"]}
        if paso["id"].startswith("P:") and paso["tipo"] == "carga":
            if peso_persona_kg is None:
                raise ErrorUso("el paso de la persona necesita --peso-persona")
            cuerpo_captura["peso_referencia_kg"] = peso_persona_kg
            cuerpo_captura["incertidumbre_kg"] = incertidumbre_kg
        respuesta = await asyncio.to_thread(
            _llamar, cliente, "POST", f"{base}/{creado['procedimiento']['id']}/capturas", cuerpo_captura
        )
        captura = respuesta["captura"]
        procedimiento = respuesta["procedimiento"]
        if not captura["valida"]:
            rechazos_seguidos += 1
            motivos = "; ".join(MOTIVOS_ES.get(m, m) for m in captura["motivos"])
            detalle = ", ".join(
                f"{clave} {captura[clave]:.3f} kg"
                for clave in ("deriva_kg", "dispersion_kg")
                if isinstance(captura.get(clave), (int, float))
            )
            mostrar(f"Captura rechazada en {paso['id']}: {motivos} ({detalle}). Se repite el paso.")
            if intentos_maximos is not None and rechazos_seguidos >= intentos_maximos:
                raise ErrorProcedimiento(f"demasiados rechazos seguidos en {paso['id']}")
            continue
        rechazos_seguidos = 0
        resultado = respuesta.get("resultado")
    if resultado is None:
        raise ErrorProcedimiento("el procedimiento terminó sin resultado")
    return resultado


def _ruta_ws(url: str) -> str:
    """WebSocket del dispositivo derivado de la URL HTTP del backend (contrato esp32-backend-v1)."""
    base = url.rstrip("/").replace("https://", "wss://").replace("http://", "ws://")
    return base + "/ws/dispositivo"


def _leer_sensibilidades(ruta: str) -> dict[str, float]:
    """Lee `sens.json` = `{"C1": n, ..., "C4": n}`. Error de uso si el fichero no es válido."""
    try:
        with open(ruta, encoding="utf-8") as fichero:
            datos = json.load(fichero)
    except (OSError, ValueError):
        raise ErrorUso(f"no se pudo leer el fichero de sensibilidades: {ruta}") from None
    if not isinstance(datos, dict) or set(datos) != {"C1", "C2", "C3", "C4"}:
        raise ErrorUso('el fichero de sensibilidades debe tener las claves "C1", "C2", "C3" y "C4"')
    return datos


def _leer_pesas(lista: list[str]) -> dict[str, float]:
    """Convierte `20lb=9.072 10lb=4.536` en `{"20lb": 9.072, "10lb": 4.536}`."""
    pesas: dict[str, float] = {}
    for item in lista:
        nombre, sep, valor = item.partition("=")
        if not sep:
            raise ErrorUso(f"formato no válido en --pesas (use NOMBRE=KG): {item}")
        try:
            pesas[nombre] = float(valor)
        except ValueError:
            raise ErrorUso(f"masa no válida en --pesas: {item}") from None
    if set(pesas) != {"20lb", "10lb"}:
        raise ErrorUso("--pesas necesita exactamente 20lb=<kg> y 10lb=<kg>")
    return pesas


def _pedir_peso_persona() -> float:
    """Pide por teclado el peso de la persona (kg, con la báscula de 0.1 kg)."""
    texto = input("Peso de la persona en kg (báscula de 0.1 kg): ")
    try:
        return float(texto.replace(",", "."))
    except ValueError:
        raise ErrorUso("el peso de la persona no es un número") from None


def mostrar_calibracion(cal: dict) -> None:
    """Resumen de una calibración terminada: estado, criterios fallidos, errores máximos e id."""
    mostrar(f"Calibración {cal['id']}: estado {cal['estado']}, vigente {'sí' if cal.get('vigente') else 'no'}")
    for criterio in cal.get("criterios_fallidos") or []:
        posicion = criterio.get("posicion") or "-"
        celda = criterio.get("celda") or "-"
        mostrar(
            f"  Criterio {criterio['criterio']} (posición {posicion}, celda {celda}): "
            f"valor {criterio['valor']}, umbral {criterio['umbral']}, exceso {criterio['exceso']}"
        )
    resumen = ((cal.get("metricas") or {}).get("resumen") or {}).get("validacion") or {}
    mostrar(
        f"  Error máximo de peso en validación: {resumen.get('max_abs_error_pct')} %; "
        f"error máximo de COP: {resumen.get('max_error_cop_mm')} mm"
    )


def mostrar_validacion(val: dict) -> None:
    """Resumen de una validación rápida: resultado, errores por posición y validez."""
    mostrar(f"Validación rápida {val['id']}: {val['resultado']}")
    for error in val.get("errores") or []:
        mostrar(
            f"  {error['posicion']}: error de peso {error['error_pct']} %, error de COP {error['error_cop_mm']} mm"
        )
    if val.get("valida_hasta"):
        mostrar(f"  Válida hasta: {val['valida_hasta']}")


async def _calibrar_simulado(cliente: Cliente, url: str, sens: dict, pesas: dict, peso_persona: float) -> dict:
    """Arranca el simulador en este mismo bucle de eventos y ejecuta la calibración con su pesa virtual."""
    from simulador_esp32 import Simulador  # importación diferida: `--help` no necesita websockets

    sim = Simulador(_ruta_ws(url), "normal")
    tarea = asyncio.create_task(sim.ejecutar())
    try:
        try:
            await asyncio.wait_for(sim.presentado.wait(), 5)
        except TimeoutError:
            raise ErrorComunicacion("el simulador no se presentó al backend en 5 s") from None
        sim.quitar_pesa()
        return await ejecutar_procedimiento(
            cliente,
            "calibracion",
            preparar=lambda paso: preparar_simulado(sim, paso, pesas, peso_persona),
            confirmar=_confirmar_simulado,
            peso_persona_kg=peso_persona,
            intentos_maximos=REINTENTOS_SIMULADO,
            sensibilidad_aprox=sens,
            pesas=pesas,
        )
    finally:
        tarea.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await tarea


def _orden_calibrar(args: argparse.Namespace) -> int:
    cliente = Cliente(args.url)
    if args.simulado:
        from simulador_esp32 import SENS_SIM  # importación diferida

        sens = dict(SENS_SIM)
        pesas = dict(PESAS_SIMULADAS_KG)
        peso_persona = PESO_PERSONA_SIMULADO_KG
        mostrar("Procedimiento de calibración SIMULADO (datos inventados, no de una persona).")
        resultado = asyncio.run(_calibrar_simulado(cliente, args.url, sens, pesas, peso_persona))
    else:
        if not args.sensibilidades:
            raise ErrorUso("falta --sensibilidades sens.json (o use --simulado)")
        if not args.pesas:
            raise ErrorUso("falta --pesas 20lb=<kg> 10lb=<kg> (o use --simulado)")
        sens = _leer_sensibilidades(args.sensibilidades)
        pesas = _leer_pesas(args.pesas)
        peso_persona = args.peso_persona if args.peso_persona is not None else _pedir_peso_persona()
        resultado = asyncio.run(
            ejecutar_procedimiento(
                cliente,
                "calibracion",
                preparar=_no_preparar,
                confirmar=_confirmar_real,
                peso_persona_kg=peso_persona,
                sensibilidad_aprox=sens,
                pesas=pesas,
            )
        )
    mostrar_calibracion(resultado)
    return 0 if resultado["estado"] == "aceptada" else 1


def _orden_validar_rapida(args: argparse.Namespace) -> int:
    cliente = Cliente(args.url)
    resultado = asyncio.run(
        ejecutar_procedimiento(cliente, "validacion_rapida", preparar=_no_preparar, confirmar=_confirmar_real)
    )
    mostrar_validacion(resultado)
    return 0 if resultado["resultado"] == "pasa" else 1


def _orden_estado(args: argparse.Namespace) -> int:
    cuerpo = _llamar(Cliente(args.url), "GET", "/estado")
    cal = cuerpo.get("calibracion") or {}
    if not cal.get("disponible"):
        mostrar("Calibración: no disponible (PostgreSQL no responde).")
        return 0
    for origen, vigente in (cal.get("vigente") or {}).items():
        if vigente is None:
            mostrar(f"Vigente {origen}: ninguna")
            continue
        val = vigente.get("validacion_rapida")
        val_txt = "sin validación rápida" if val is None else f"validación {val['resultado']}, vigente {val['vigente']}"
        mostrar(f"Vigente {origen}: {vigente['id']} (versión {vigente['version']}, en duda {vigente['en_duda']}; {val_txt})")
    en_curso = cal.get("en_curso")
    mostrar(f"En curso: {en_curso['tipo'] + ' ' + en_curso['id'] if en_curso else 'ninguno'}")
    mostrar(f"Pendientes de guardar: {len(cal.get('pendientes_de_guardar') or [])}")
    return 0


def _orden_listar(args: argparse.Namespace) -> int:
    cuerpo = _llamar(Cliente(args.url), "GET", "/calibraciones")
    for cal in cuerpo["calibraciones"]:
        mostrar(
            f"v{cal['version']} {cal['id']} origen={cal['origen']} estado={cal['estado']} "
            f"vigente={cal['vigente']} en_duda={cal['en_duda']}"
        )
    return 0


def _orden_retirar(args: argparse.Namespace) -> int:
    cuerpo = _llamar(Cliente(args.url), "POST", f"/calibraciones/{args.id}/retirar", {"motivo": args.motivo})
    mostrar(f"Calibración {cuerpo['calibracion']['id']} retirada: {cuerpo['calibracion']['motivo_retirada']}")
    return 0


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Calibración de la plataforma SwayScan (spec 003). Con --simulado todos los datos son SIMULADOS."
    )
    ordenes = parser.add_subparsers(dest="orden", required=True, metavar="orden")

    calibrar = ordenes.add_parser("calibrar", help="Calibración completa (45 pasos)")
    calibrar.add_argument("--url", default=URL_POR_DEFECTO, help="URL del backend (por defecto %(default)s)")
    calibrar.add_argument("--sensibilidades", metavar="sens.json", help="Sensibilidad aproximada por celda (cuentas/kg)")
    calibrar.add_argument(
        "--pesas", nargs="+", metavar="NOMBRE=KG", help="Masas verificadas: 20lb=<kg> 10lb=<kg>"
    )
    calibrar.add_argument(
        "--peso-persona", type=float, metavar="KG", help="Peso de la persona; si falta, se pide por teclado"
    )
    calibrar.add_argument(
        "--simulado", action="store_true", help="Arranca el simulador en este proceso (SIMULADO, sin Enter)"
    )
    calibrar.set_defaults(funcion=_orden_calibrar)

    validar = ordenes.add_parser("validar-rapida", help="Validación rápida de 9 pasos (centro y diagonal C2-C4)")
    validar.add_argument("--url", default=URL_POR_DEFECTO, help="URL del backend (por defecto %(default)s)")
    validar.set_defaults(funcion=_orden_validar_rapida)

    estado = ordenes.add_parser("estado", help="Muestra la calibración vigente y el cero")
    estado.add_argument("--url", default=URL_POR_DEFECTO, help="URL del backend (por defecto %(default)s)")
    estado.set_defaults(funcion=_orden_estado)

    listar = ordenes.add_parser("listar", help="Lista las calibraciones, la más reciente primero")
    listar.add_argument("--url", default=URL_POR_DEFECTO, help="URL del backend (por defecto %(default)s)")
    listar.set_defaults(funcion=_orden_listar)

    retirar = ordenes.add_parser("retirar", help="Retira una calibración vigente con un motivo")
    retirar.add_argument("--url", default=URL_POR_DEFECTO, help="URL del backend (por defecto %(default)s)")
    retirar.add_argument("--id", required=True, help="UUID de la calibración")
    retirar.add_argument("--motivo", required=True, help="Motivo de la retirada (no vacío)")
    retirar.set_defaults(funcion=_orden_retirar)
    return parser


def main(argv: list[str] | None = None) -> int:
    global _prefijo
    args = construir_parser().parse_args(argv)
    _prefijo = ETIQUETA_SIMULADO if getattr(args, "simulado", False) else ""
    try:
        return args.funcion(args)
    except (ErrorUso, ErrorComunicacion, ErrorProcedimiento) as ex:
        print(f"{_prefijo}Error: {ex}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrumpido por el usuario.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
