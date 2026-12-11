from app.domain.models import Muestra


def parse_line(line: str) -> Muestra | None:
    """Parsea `tiempo_ms,c1,c2,c3,c4,total`. Devuelve None para comentarios (#) o líneas inválidas."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    parts = line.split(",")
    if len(parts) != 6:
        return None
    try:
        return Muestra(
            tiempo_ms=int(parts[0]),
            celdas=[float(p) for p in parts[1:5]],
            total_kg=float(parts[5]),
        )
    except ValueError:
        return None


# TODO(spec): lectura serial continua con pyserial (settings.serial_port/baudrate),
# en hilo/tarea asíncrona, publicando las muestras al broadcast del WebSocket.
