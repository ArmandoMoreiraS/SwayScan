import { MsgMuestra } from '../../../core/models/stream';

/** Número máximo de muestras que conserva el plotter (RF-30; 10 Hz durante 10 min). */
export const CAPACIDAD_PLOTTER = 6000;

/** Semiancho de la plataforma: los apoyos están en ±250 mm (montaje C3 C2 / C4 C1). */
export const PLATAFORMA_MM = 250;

/** Lado mínimo de la vista ajustada (mm): la trayectoria nunca se dibuja más pequeña. */
const LADO_MINIMO_MM = 20;

/** Margen de la vista ajustada sobre la trayectoria (10 %). */
const MARGEN_AJUSTE = 1.1;

/** Punto de la trayectoria. `x` e `y` nulos marcan un hueco. */
export interface PuntoCop {
  seq: number;
  t_s: number;
  x: number | null;
  y: number | null;
}

/** Buffer de capacidad fija: al superar `CAPACIDAD_PLOTTER` descarta la muestra más antigua. No calcula nada. */
export class BufferMuestras {
  private readonly muestras: MsgMuestra[] = [];

  /** Agrega una muestra tal cual llega. */
  push(muestra: MsgMuestra): void {
    this.muestras.push(muestra);
    if (this.muestras.length > CAPACIDAD_PLOTTER) {
      this.muestras.shift();
    }
  }

  /** Vacía el buffer. */
  limpiar(): void {
    this.muestras.length = 0;
  }

  /** Número de muestras guardadas. */
  get longitud(): number {
    return this.muestras.length;
  }

  /** Muestras guardadas, en orden de llegada y solo lectura. */
  datos(): readonly MsgMuestra[] {
    return this.muestras;
  }
}

/** `true` si la muestra tiene COP numérico (no es un hueco). */
function esNumerica(muestra: MsgMuestra): boolean {
  return muestra.cop_x_mm !== null && muestra.cop_y_mm !== null;
}

/**
 * Parte la serie en tramos continuos con COP numérico. Corta cuando una muestra no tiene COP
 * o cuando la secuencia tiene un hueco (`seq` distinto de `anterior.seq + 1`).
 */
export function segmentar(muestras: readonly MsgMuestra[]): MsgMuestra[][] {
  const tramos: MsgMuestra[][] = [];
  let actual: MsgMuestra[] = [];
  let anterior: MsgMuestra | undefined;
  for (const muestra of muestras) {
    if (esNumerica(muestra)) {
      const continua =
        anterior !== undefined && esNumerica(anterior) && muestra.seq === anterior.seq + 1;
      if (!continua) {
        actual = [];
        tramos.push(actual);
      }
      actual.push(muestra);
    }
    anterior = muestra;
  }
  return tramos;
}

/** Vista en milímetros del plano X-Y. */
export type VistaXY = { xmin: number; xmax: number; ymin: number; ymax: number };

/** Vista de la plataforma completa, ±250 mm. */
export function vistaCompleta(): VistaXY {
  return { xmin: -PLATAFORMA_MM, xmax: PLATAFORMA_MM, ymin: -PLATAFORMA_MM, ymax: PLATAFORMA_MM };
}

/**
 * Encuadre de la trayectoria con la misma escala en ambos ejes: lado = mayor dimensión con margen,
 * con un mínimo de 20 mm, centrado en el punto medio de cada eje. Sin puntos, 20 mm en (0, 0).
 */
export function vistaAjustada(muestras: readonly MsgMuestra[]): VistaXY {
  let xmin = 0;
  let xmax = 0;
  let ymin = 0;
  let ymax = 0;
  let hayPuntos = false;
  for (const muestra of muestras) {
    if (!esNumerica(muestra)) {
      continue;
    }
    const x = muestra.cop_x_mm as number;
    const y = muestra.cop_y_mm as number;
    if (!hayPuntos) {
      xmin = xmax = x;
      ymin = ymax = y;
      hayPuntos = true;
    } else {
      xmin = Math.min(xmin, x);
      xmax = Math.max(xmax, x);
      ymin = Math.min(ymin, y);
      ymax = Math.max(ymax, y);
    }
  }
  const lado = Math.max(Math.max(xmax - xmin, ymax - ymin) * MARGEN_AJUSTE, LADO_MINIMO_MM);
  const cx = (xmin + xmax) / 2;
  const cy = (ymin + ymax) / 2;
  return {
    xmin: cx - lado / 2,
    xmax: cx + lado / 2,
    ymin: cy - lado / 2,
    ymax: cy + lado / 2,
  };
}

/**
 * Rango de un eje de una serie temporal. Si el rango de datos es menor que `minimo`, se
 * ensancha centrado. Sin valores devuelve `[-minimo/2, minimo/2]`.
 */
export function rangoVertical(valores: readonly number[], minimo = 10): [number, number] {
  if (valores.length === 0) {
    return [-minimo / 2, minimo / 2];
  }
  let min = valores[0];
  let max = valores[0];
  for (const valor of valores) {
    min = Math.min(min, valor);
    max = Math.max(max, valor);
  }
  if (max - min < minimo) {
    const centro = (min + max) / 2;
    return [centro - minimo / 2, centro + minimo / 2];
  }
  return [min, max];
}

/**
 * Pasa un punto (mm) a píxeles del canvas. La escala es la misma en ambos ejes (la menor que
 * cabe) y el eje Y crece hacia arriba.
 */
export function aPixeles(
  vista: VistaXY,
  ancho: number,
  alto: number,
  x: number,
  y: number,
): [number, number] {
  const escala = Math.min(ancho / (vista.xmax - vista.xmin), alto / (vista.ymax - vista.ymin));
  const cx = (vista.xmin + vista.xmax) / 2;
  const cy = (vista.ymin + vista.ymax) / 2;
  return [ancho / 2 + (x - cx) * escala, alto / 2 - (y - cy) * escala];
}
