import type { Contadores } from './rest';

/** Origen de los datos: dispositivo real o simulador (contrato ws-stream 1.0). */
export type Origen = 'real' | 'simulado';

/** Modo de conversión de una muestra: calibrada (kg y COP) o sin calibración (solo crudo). */
export type Conversion = 'calibrada' | 'sin_calibracion';

/** Estado del COP de una muestra. */
export type CopEstado = 'ok' | 'carga_insuficiente' | 'sin_calibracion';

/** Versión mayor del contrato ws-stream que entiende esta interfaz. */
export const CONTRATO_STREAM_MAYOR = 1;

/** Tipos de mensaje que se aceptan del stream. */
const TIPOS_CONOCIDOS = ['estado', 'dispositivo', 'prueba_iniciada', 'muestra', 'prueba_terminada'];

/** Datos de una prueba en curso, sin el campo `tipo` (dentro de `estado.prueba`). */
export interface PruebaEnCurso {
  prueba_id: string;
  condicion: number;
  duracion_s: number;
  inicio: string;
  origen: Origen;
  calibracion: string;
  conversion: Conversion;
}

/** Primer mensaje tras conectar: estado completo del dispositivo y de la prueba en curso. */
export interface MsgEstado {
  tipo: 'estado';
  contrato: string;
  dispositivo: { conectado: boolean; origen: Origen | null; firmware: string | null };
  prueba: PruebaEnCurso | null;
}

/** Cambio de estado del dispositivo. */
export interface MsgDispositivo {
  tipo: 'dispositivo';
  conectado: boolean;
  origen: Origen | null;
  firmware: string | null;
}

/** Inicio de una prueba. */
export interface MsgPruebaIniciada {
  tipo: 'prueba_iniciada';
  prueba_id: string;
  condicion: number;
  duracion_s: number;
  inicio: string;
  origen: Origen;
  calibracion: string;
  conversion: Conversion;
}

/** Muestra de una prueba activa. Sin kg por celda. */
export interface MsgMuestra {
  tipo: 'muestra';
  prueba_id: string;
  seq: number;
  t_ms: number;
  t_s: number;
  origen: Origen;
  conversion: Conversion;
  peso_kg: number | null;
  cop_x_mm: number | null;
  cop_y_mm: number | null;
  cop_estado: CopEstado;
  saturada: boolean;
  celdas_saturadas: string[];
  crudo: Record<string, number> | null;
  neto: Record<string, number> | null;
}

/** Fin de una prueba. */
export interface MsgPruebaTerminada {
  tipo: 'prueba_terminada';
  prueba_id: string;
  estado: 'completada' | 'detenida' | 'interrumpida';
  fin: string;
  contadores: Contadores;
}

/** Unión de los mensajes del stream. */
export type MensajeStream =
  | MsgEstado
  | MsgDispositivo
  | MsgPruebaIniciada
  | MsgMuestra
  | MsgPruebaTerminada;

/**
 * Decodifica un mensaje de texto del stream. Devuelve `null` si no es JSON, si no es un objeto,
 * si no tiene `tipo` o si el `tipo` es desconocido. Los campos extra se conservan sin validar.
 */
export function decodificarMensaje(texto: string): MensajeStream | null {
  let dato: unknown;
  try {
    dato = JSON.parse(texto);
  } catch {
    return null;
  }
  if (typeof dato !== 'object' || dato === null || Array.isArray(dato)) {
    return null;
  }
  const tipo = (dato as { tipo?: unknown }).tipo;
  if (typeof tipo !== 'string' || !TIPOS_CONOCIDOS.includes(tipo)) {
    return null;
  }
  return dato as MensajeStream;
}

/** `true` si el contrato anunciado tiene la misma versión mayor que esta interfaz. */
export function contratoCompatible(contrato: string): boolean {
  const coincidencia = /^(\d+)\.\d+$/.exec(contrato);
  return coincidencia !== null && Number(coincidencia[1]) === CONTRATO_STREAM_MAYOR;
}
