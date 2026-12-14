import { Origen } from './stream';

/** Error legible para la interfaz: el texto del backend y, si se conoce, una indicación de qué hacer. */
export interface ErrorLegible {
  /** Texto para mostrar; nunca incluye JSON, trazas ni URLs. */
  mensaje: string;
  /** Qué debe hacer la persona, o `null` si no hay indicación para el código. */
  indicacion: string | null;
  /** Código de error del backend, o `null`. */
  codigo: string | null;
}

/** Contadores de una prueba (mismo objeto en REST `prueba.contadores` y en `prueba_terminada`). */
export interface Contadores {
  recibidas: number;
  validas: number;
  descartadas: number;
  invalidas: number;
  fuera_de_orden: number;
  duplicadas: number;
  perdidas: number;
  frecuencia_hz: number | null;
}

/** Objeto `prueba` de REST v1.2 (solo los campos que usa la pantalla). */
export interface PruebaRest {
  id: string;
  condicion: number;
  duracion_s: number;
  estado: 'activa' | 'completada' | 'detenida' | 'interrumpida' | 'fallida';
  inicio: string;
  fin: string | null;
  origen: Origen;
  calibracion: string;
  contadores: Contadores;
}

/** Resumen de una calibración vigente en `GET /estado`. */
export interface CalibracionVigenteRest {
  id: string;
  version: number;
  en_duda: boolean;
  validacion_rapida: { resultado: string; valida_hasta: string; vigente: boolean } | null;
}

/** Resumen del cero vigente en `GET /estado`. */
export interface CeroRest {
  antiguedad_s: number;
  id: string;
  fuente: string;
}

/**
 * Respuesta de `GET /estado` (REST v1.2). `calibracion` trae solo `disponible` cuando PostgreSQL
 * no responde; por eso `vigente` y `en_curso` son opcionales. `cero` puede ser `null`.
 */
export interface EstadoRest {
  dispositivo: {
    conectado: boolean;
    firmware: string | null;
    origen: Origen | null;
    ultima_tara: string | null;
  };
  prueba_activa: PruebaRest | null;
  calibracion: {
    disponible: boolean;
    vigente?: { real: CalibracionVigenteRest | null; simulado: CalibracionVigenteRest | null };
    en_curso?: { tipo: string; id: string; siguiente_paso: string } | null;
  };
  cero: { real: CeroRest | null; simulado: CeroRest | null } | null;
}

/** Respuesta de `POST /dispositivo/tarar`. */
export interface ResultadoTara {
  resultado: 'terminado';
  ultima_tara: string;
  cero_id: string;
  lecturas: number;
}
