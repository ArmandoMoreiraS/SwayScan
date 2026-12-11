from pathlib import Path

from app.config import settings

_session = None


def get_session():
    """Carga perezosa del modelo ONNX. Devuelve None si el archivo no existe."""
    global _session
    if _session is None:
        path = Path(settings.model_path)
        if not path.is_file():
            return None
        import onnxruntime as ort

        _session = ort.InferenceSession(str(path))
    return _session


# TODO(spec): preprocesamiento de curvas, run() del modelo y postproceso de resultados.
