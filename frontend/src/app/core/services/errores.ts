import { HttpErrorResponse } from '@angular/common/http';
import { ErrorLegible } from '../models/rest';

/** Indicaciones para la persona según el `codigo` del backend (plan 005 §3.3, RF-23). */
const INDICACIONES: Record<string, string> = {
  cero_desactualizado: 'Tare de nuevo con la plataforma vacía',
  validacion_rapida_requerida:
    'Ejecute la validación rápida con el script de laboratorio (scripts/calibrar_plataforma.py)',
  calibracion_en_duda:
    'Ejecute la validación rápida con el script de laboratorio (scripts/calibrar_plataforma.py)',
  sin_calibracion_vigente:
    'Ejecute la calibración con el script de laboratorio (scripts/calibrar_plataforma.py)',
  dispositivo_sin_respuesta: 'Revise la conexión del dispositivo',
  dispositivo_rechazo: 'El dispositivo rechazó la orden; reintente',
  prueba_activa: 'Hay una prueba en curso; deténgala o espere a que termine',
  operacion_en_curso: 'Espere a que termine la operación en curso',
  procedimiento_en_curso: 'Hay una calibración o validación en curso',
  dispositivo_no_conectado: 'Conecte el dispositivo',
  postgres_no_disponible: 'La base de datos no está disponible; reintente en unos segundos',
};

const MENSAJE_GENERICO = 'No se pudo completar la operación';

/** Lee `error.error.error` del cuerpo de error del backend, si tiene la forma esperada. */
function leerCuerpo(cuerpo: unknown): { codigo: string | null; mensaje: string | null } | null {
  if (typeof cuerpo !== 'object' || cuerpo === null) {
    return null;
  }
  const interno = (cuerpo as { error?: unknown }).error;
  if (typeof interno !== 'object' || interno === null) {
    return null;
  }
  const { codigo, mensaje } = interno as { codigo?: unknown; mensaje?: unknown };
  return {
    codigo: typeof codigo === 'string' ? codigo : null,
    mensaje: typeof mensaje === 'string' && mensaje.trim() !== '' ? mensaje : null,
  };
}

/**
 * Convierte un error de llamada HTTP en un mensaje legible. Nunca incluye JSON, trazas ni URLs:
 * si no hay un mensaje del backend, usa un texto genérico.
 */
export function traducirError(error: unknown): ErrorLegible {
  if (!(error instanceof HttpErrorResponse)) {
    return { mensaje: MENSAJE_GENERICO, indicacion: null, codigo: null };
  }
  if (error.status === 0) {
    return {
      mensaje: 'Backend no alcanzable',
      indicacion: 'Compruebe que el backend esté en marcha',
      codigo: null,
    };
  }
  if (error.status === 422) {
    return { mensaje: 'Datos no válidos', indicacion: null, codigo: null };
  }

  const cuerpo = leerCuerpo(error.error);
  const codigo = cuerpo?.codigo ?? null;
  const indicacion =
    codigo !== null && Object.prototype.hasOwnProperty.call(INDICACIONES, codigo)
      ? INDICACIONES[codigo]
      : null;

  if (cuerpo?.mensaje) {
    return { mensaje: cuerpo.mensaje, indicacion, codigo };
  }
  if (error.status === 409) {
    return { mensaje: 'La operación no se puede realizar en este momento', indicacion: null, codigo: null };
  }
  return { mensaje: MENSAJE_GENERICO, indicacion: null, codigo: null };
}
