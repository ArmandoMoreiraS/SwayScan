"""Errores de dominio de SwayScan (plan 002 §3.2 y §3.4).

Se traducen a la respuesta REST `{"error": {"codigo", "mensaje", "prueba_id"}}` en la capa API.
"""


class ErrorDominio(Exception):
    """Fallo de una operación de dominio con código estable para el cliente."""

    def __init__(self, codigo: str, mensaje: str, status: int, prueba_id: str | None = None):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje
        self.status = status
        self.prueba_id = prueba_id
