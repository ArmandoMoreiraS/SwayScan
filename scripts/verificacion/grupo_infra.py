"""Grupo de infraestructura de la verificación automática (spec 002, plan §4.1 filas I01..I12; T25).

Comprueba compose, arranque, salud, puertos publicados, caídas de PostgreSQL y MongoDB, frontend y logs.
Cada comprobación que detiene servicios los vuelve a arrancar en `finally`.

**Los datos de prueba son SIMULADOS** (`CREATE TABLE verif_tmp` y un documento `{x:1}`) y se borran al final.
Nunca se usa la opción de borrar volúmenes ni se imprime el contenido de `.env`.
"""

import json
import tempfile
import time
from pathlib import Path

from verificacion.nucleo import (
    MONGO_BD,
    RAIZ,
    ErrorVerificacion,
    Tabla,
    arranque_contenedor,
    comprobar,
    contiene_secreto,
    docker,
    esperar,
    esperar_salud_ok,
    http,
    mongo_eval,
    peticion,
    psql,
    secretos,
)

# Dato de prueba que sobrevive a `down` + `up -d` (I03).
DATO_PG = "CREATE TABLE verif_tmp(x int); INSERT INTO verif_tmp VALUES (1)"
DATO_MONGO = MONGO_BD + ".verif_tmp.insertOne({x:1})"


def _borrar_dato_verif() -> list[str]:
    """Borra `verif_tmp` en PostgreSQL y en MongoDB. Devuelve los nombres de los fallos."""
    fallos = []
    try:
        psql("DROP TABLE IF EXISTS verif_tmp")
    except Exception as ex:  # noqa: BLE001 - la limpieza sigue aunque falle una base
        fallos.append(f"postgres {type(ex).__name__}")
    try:
        mongo_eval(MONGO_BD + ".verif_tmp.drop()")
    except Exception as ex:  # noqa: BLE001 - la limpieza sigue aunque falle una base
        fallos.append(f"mongo {type(ex).__name__}")
    return fallos


def _i01() -> tuple[bool, str]:
    rc, _ = docker("config", "-q")
    return rc == 0, f"código {rc}"


def _i02() -> tuple[bool, str]:
    origen = RAIZ / ".env"
    if not origen.is_file():
        return False, ".env no existe"
    lineas = [
        linea
        for linea in origen.read_text(encoding="utf-8", errors="replace").splitlines()
        if linea.partition("=")[0].strip() != "POSTGRES_PASSWORD"
    ]
    with tempfile.TemporaryDirectory() as carpeta:
        ruta = Path(carpeta) / "env_sin_postgres_password"
        ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8")
        rc, salida = docker("--env-file", str(ruta), "config", "-q")
    nombra = "POSTGRES_PASSWORD" in salida
    secreto = contiene_secreto(salida)
    ok = rc != 0 and nombra and not secreto
    return ok, (
        f"código {rc}; nombra la variable: {'sí' if nombra else 'no'}; "
        f"valores secretos en la salida: {'SÍ' if secreto else 'no'}"
    )


def _i03() -> tuple[bool, str]:
    migraciones_antes = psql("SELECT max(aplicada_en)::text FROM schema_migraciones")
    psql(DATO_PG)
    mongo_eval(DATO_MONGO)
    try:
        rc_down, _ = docker("down", timeout=300)
        inicio = time.monotonic()
        rc_up, _ = docker("up", "-d", timeout=300)
        salud = esperar_salud_ok(120)
        tiempo = time.monotonic() - inicio
        datos_pg = psql("SELECT count(*) FROM verif_tmp") == "1" if salud else False
        datos_mongo = mongo_eval(MONGO_BD + ".verif_tmp.countDocuments({})") == "1" if salud else False
        migraciones_despues = psql("SELECT max(aplicada_en)::text FROM schema_migraciones") if salud else ""
        mismas = migraciones_antes == migraciones_despues
        ok = rc_down == 0 and rc_up == 0 and salud and tiempo <= 120 and datos_pg and datos_mongo and mismas
        detalle = (
            f"salud ok en {tiempo:.1f} s; datos PG: {'sí' if datos_pg else 'no'}; "
            f"datos Mongo: {'sí' if datos_mongo else 'no'}; migraciones sin reaplicar: {'sí' if mismas else 'no'}"
        )
        return ok, detalle
    finally:
        docker("up", "-d", timeout=300)
        esperar_salud_ok(120)
        fallos = _borrar_dato_verif()
        if fallos:
            print(f"AVISO: no se pudo borrar verif_tmp ({', '.join(fallos)})")


def _i04() -> tuple[bool, str]:
    tiempos = []
    for _ in range(3):
        codigo, _, seg = http("GET", "/health")
        if codigo != 200:
            return False, f"código {codigo}"
        tiempos.append(seg)
    maximo = max(tiempos)
    return maximo < 1.0, f"máximo de 3 medidas: {maximo:.3f} s"


def _entradas_ps() -> dict[str, dict]:
    """Entradas de `docker compose ps --format json` indexadas por servicio."""
    rc, salida = docker("ps", "--format", "json")
    if rc != 0:
        raise ErrorVerificacion("docker compose ps falló")
    texto = salida.strip()
    if not texto:
        return {}
    if texto.startswith("["):
        entradas = json.loads(texto)
    else:
        entradas = [json.loads(linea) for linea in texto.splitlines() if linea.strip().startswith("{")]
    return {entrada.get("Service", ""): entrada for entrada in entradas}


def _publicados(entrada: dict) -> list[dict]:
    """Puertos del servicio con `PublishedPort` mayor que 0."""
    return [p for p in (entrada.get("Publishers") or []) if int(p.get("PublishedPort") or 0) > 0]


def _i05() -> tuple[bool, str]:
    entradas = _entradas_ps()
    ok = True
    detalles = []
    for servicio in ("postgres", "mongo"):
        if servicio not in entradas:
            return False, f"{servicio} no está en ejecución"
        publicados = _publicados(entradas[servicio])
        ok = ok and not publicados
        detalles.append(f"{servicio}: {len(publicados)} puertos publicados")
    return ok, "; ".join(detalles)


def _i06() -> tuple[bool, str]:
    entradas = _entradas_ps()
    ok = True
    detalles = []
    for servicio in ("backend", "frontend"):
        if servicio not in entradas:
            return False, f"{servicio} no está en ejecución"
        publicados = _publicados(entradas[servicio])
        solo_local = bool(publicados) and all(p.get("URL") == "127.0.0.1" for p in publicados)
        ok = ok and solo_local
        detalles.append(f"{servicio}: {len(publicados)} puertos, solo 127.0.0.1: {'sí' if solo_local else 'no'}")
    return ok, "; ".join(detalles)


def _caida_servicio(servicio: str, campo: str) -> tuple[bool, str]:
    """Para `servicio`, comprueba `/health` (≤ 3 s, degradado) y lo arranca de nuevo sin reiniciar el backend."""
    arranque_antes = arranque_contenedor("backend")
    caido = False
    detalle = ""
    try:
        rc, _ = docker("stop", servicio, timeout=120)
        codigo, cuerpo, seg = http("GET", "/health", timeout=5)
        cuerpo = cuerpo if isinstance(cuerpo, dict) else {}
        valor = cuerpo.get(campo)
        caido = (
            rc == 0
            and codigo == 200
            and valor == "no_disponible"
            and cuerpo.get("estado") == "degradado"
            and seg <= 3.0
        )
        detalle = f"{servicio} parado (rc {rc}); /health en {seg:.2f} s con {campo}={valor}"
    finally:
        docker("start", servicio, timeout=120)
        recuperado = esperar_salud_ok(60)
        arranque_despues = arranque_contenedor("backend")
    sin_reinicio = arranque_antes == arranque_despues
    ok = caido and recuperado and sin_reinicio
    return ok, (
        f"{detalle}; recuperado: {'sí' if recuperado else 'no'}; "
        f"backend sin reinicio: {'sí' if sin_reinicio else 'no'}"
    )


def _i07() -> tuple[bool, str]:
    return _caida_servicio("postgres", "postgres")


def _i08() -> tuple[bool, str]:
    return _caida_servicio("mongo", "mongo")


def _i09() -> tuple[bool, str]:
    caido = False
    detalle = ""
    try:
        rc, _ = docker("stop", "postgres", "mongo", timeout=180)
        codigo, cuerpo, seg = http("GET", "/health", timeout=5)
        cuerpo = cuerpo if isinstance(cuerpo, dict) else {}
        caido = (
            rc == 0
            and codigo == 200
            and cuerpo.get("postgres") == "no_disponible"
            and cuerpo.get("mongo") == "no_disponible"
            and cuerpo.get("estado") == "degradado"
            and seg <= 3.0
        )
        detalle = f"ambas paradas; /health en {seg:.2f} s"
    finally:
        docker("start", "postgres", "mongo", timeout=180)
        recuperado = esperar_salud_ok(60)
    return caido and recuperado, f"{detalle}; recuperado: {'sí' if recuperado else 'no'}"


def _i10() -> tuple[bool, str]:
    rc, salida = docker("port", "frontend", "4200")
    lineas = [linea.strip() for linea in salida.splitlines() if ":" in linea]
    if rc != 0 or not lineas:
        return False, "no se obtuvo el puerto publicado del frontend"
    url = f"http://127.0.0.1:{lineas[0].rsplit(':', 1)[1]}/"

    def hay_html() -> bool:
        codigo, cuerpo, _ = peticion("GET", url, timeout=5)
        return codigo == 200 and isinstance(cuerpo, str) and "<app-root" in cuerpo

    ok = esperar(hay_html, 30)
    return ok, "HTML con <app-root" if ok else "sin <app-root en 30 s"


def _i11() -> tuple[bool, str]:
    if not secretos():
        return False, "no se puede comprobar: .env no tiene POSTGRES_PASSWORD ni MONGO_PASSWORD"
    rc, logs = docker("logs", "--no-color", timeout=120)
    _, cuerpo_salud, _ = http("GET", "/health")
    en_logs = contiene_secreto(logs)
    en_salud = contiene_secreto(json.dumps(cuerpo_salud, ensure_ascii=False, default=str))
    ok = rc == 0 and not en_logs and not en_salud
    return ok, (
        f"logs: {'ENCONTRADO' if en_logs else 'no encontrado'}; "
        f"/health: {'ENCONTRADO' if en_salud else 'no encontrado'}"
    )


def _i12() -> tuple[bool, str]:
    codigo, cuerpo, _ = http("GET", "/health")
    salud = codigo == 200 and isinstance(cuerpo, dict) and cuerpo.get("estado") == "ok"
    rc, logs = docker("logs", "--no-color", "backend", timeout=120)
    serial = "SerialException" in logs
    ok = salud and rc == 0 and not serial
    return ok, f"salud ok: {'sí' if salud else 'no'}; SerialException en logs: {'SÍ' if serial else 'no'}"


FILAS = (
    ("I01", "docker compose config -q sin error", "RF-02 (001)", _i01),
    ("I02", "Falta POSTGRES_PASSWORD: compose falla nombrándola y sin valores secretos", "RF-04 (001)", _i02),
    ("I03", "Parada y arranque con datos: salud en 120 s, datos persisten, migraciones sin reaplicar", "RNF-01, RF-11, RF-12 (001); RF-28; RNF-10", _i03),
    ("I04", "GET /health por debajo de 1 s", "RNF-02 (001)", _i04),
    ("I05", "PostgreSQL y MongoDB sin puertos publicados", "RF-05 (001)", _i05),
    ("I06", "Backend y frontend publicados solo en 127.0.0.1", "RNF-08 (001)", _i06),
    ("I07", "PostgreSQL parada: /health degradado en 3 s; vuelve a ok sin reiniciar el backend", "RF-07, RF-08, RNF-03 (001)", _i07),
    ("I08", "MongoDB parada: /health degradado en 3 s; vuelve a ok sin reiniciar el backend", "RF-07, RF-08, RNF-03 (001)", _i08),
    ("I09", "Ambas bases paradas: /health en 3 s con ambas no_disponible; se recuperan", "RNF-03 (001)", _i09),
    ("I10", "El frontend sirve HTML de la aplicación", "RF-09 (001)", _i10),
    ("I11", "Sin valores de POSTGRES_PASSWORD/MONGO_PASSWORD en logs ni en /health", "RNF-06 (001), RNF-07", _i11),
    ("I12", "Backend sin Serial: salud ok y logs sin SerialException", "RF-14 (001)", _i12),
)


def ejecutar(tabla: Tabla) -> None:
    """Registra en `tabla` las filas I01..I12."""
    for id_fila, descripcion, requisitos, fn in FILAS:
        comprobar(tabla, id_fila, descripcion, requisitos, fn)
