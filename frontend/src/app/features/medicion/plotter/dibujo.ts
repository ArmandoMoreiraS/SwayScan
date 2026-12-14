import { MsgMuestra } from '../../../core/models/stream';
import { PLATAFORMA_MM, VistaXY, aPixeles } from './series';

/**
 * Funciones de dibujo sobre Canvas 2D (sin librerías). Solo presentan lo que reciben:
 * no calculan COP, peso ni métricas.
 */

/** Textos de los ejes y del frente de la plataforma. */
export interface EtiquetasTrayectoria {
  ejeX: string;
  ejeY: string;
  frente: string;
}

/** Etiquetas de la vista X-Y (RF-26). */
export const ETIQUETAS_TRAYECTORIA: EtiquetasTrayectoria = {
  ejeX: 'ML (mm) →',
  ejeY: 'AP (mm) ↑',
  frente: 'Frente',
};

/** Apoyos de la plataforma con su posición en mm (montaje vista superior: C3 C2 / C4 C1). */
const APOYOS = [
  { nombre: 'C3', x: -PLATAFORMA_MM, y: PLATAFORMA_MM },
  { nombre: 'C2', x: PLATAFORMA_MM, y: PLATAFORMA_MM },
  { nombre: 'C4', x: -PLATAFORMA_MM, y: -PLATAFORMA_MM },
  { nombre: 'C1', x: PLATAFORMA_MM, y: -PLATAFORMA_MM },
];

const COLORES = {
  fondo: '#ffffff',
  rejilla: '#e5e7eb',
  ejes: '#9ca3af',
  plataforma: '#374151',
  texto: '#374151',
  trayectoria: '#2563eb',
  actual: '#dc2626',
};

/** Separación de los rótulos de los apoyos respecto del borde del canvas (px CSS). */
const MARGEN_APOYOS = 16;

/** Paso de la rejilla de la vista X-Y (mm). */
const PASO_REJILLA_MM = 50;

/** Límite de líneas de rejilla por eje (protección ante valores fuera de rango). */
const MAX_LINEAS_REJILLA = 100;

/**
 * Prepara el canvas para dibujar en píxeles CSS (escala por `devicePixelRatio`).
 * Devuelve `null` si no hay contexto 2D (por ejemplo en jsdom) o si el canvas no tiene tamaño.
 */
export function prepararLienzo(
  canvas: HTMLCanvasElement,
): { ctx: CanvasRenderingContext2D; ancho: number; alto: number } | null {
  const ctx = canvas.getContext('2d');
  if (ctx === null) {
    return null;
  }
  const ancho = canvas.clientWidth;
  const alto = canvas.clientHeight;
  if (ancho === 0 || alto === 0) {
    return null;
  }
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(ancho * dpr);
  canvas.height = Math.round(alto * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, ancho, alto };
}

/**
 * Planificador de fotogramas: pide un `requestAnimationFrame` por ráfaga de cambios.
 * Si ya hay uno pendiente, solo marca el lienzo como sucio.
 */
export function crearPlanificador(dibujar: () => void): {
  programar(): void;
  cancelar(): void;
} {
  let pendiente: number | undefined;
  let sucio = false;
  return {
    programar(): void {
      sucio = true;
      if (pendiente !== undefined) {
        return;
      }
      pendiente = requestAnimationFrame(() => {
        pendiente = undefined;
        if (sucio) {
          sucio = false;
          dibujar();
        }
      });
    },
    cancelar(): void {
      if (pendiente !== undefined) {
        cancelAnimationFrame(pendiente);
      }
      pendiente = undefined;
      sucio = false;
    },
  };
}

/** Valores de rejilla entre `min` y `max` con paso fijo. */
function valoresRejilla(min: number, max: number, paso: number): number[] {
  const valores: number[] = [];
  for (
    let valor = Math.ceil(min / paso) * paso;
    valor <= max && valores.length < MAX_LINEAS_REJILLA;
    valor += paso
  ) {
    valores.push(valor);
  }
  return valores;
}

/** Limita un valor a un intervalo. */
function acotar(valor: number, minimo: number, maximo: number): number {
  return Math.min(Math.max(valor, minimo), maximo);
}

/**
 * Dibuja la trayectoria X-Y: rejilla, ejes, contorno de la plataforma (±250 mm), apoyos C1..C4,
 * frente, un trazo por tramo continuo y el punto actual resaltado si tiene COP numérico.
 */
export function dibujarTrayectoria(
  ctx: CanvasRenderingContext2D,
  ancho: number,
  alto: number,
  vista: VistaXY,
  tramos: MsgMuestra[][],
  actual: MsgMuestra | null,
  etiquetas: EtiquetasTrayectoria,
): void {
  ctx.fillStyle = COLORES.fondo;
  ctx.fillRect(0, 0, ancho, alto);

  // Rejilla tenue cada 50 mm
  ctx.strokeStyle = COLORES.rejilla;
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (const x of valoresRejilla(vista.xmin, vista.xmax, PASO_REJILLA_MM)) {
    const [px] = aPixeles(vista, ancho, alto, x, 0);
    ctx.moveTo(px, 0);
    ctx.lineTo(px, alto);
  }
  for (const y of valoresRejilla(vista.ymin, vista.ymax, PASO_REJILLA_MM)) {
    const [, py] = aPixeles(vista, ancho, alto, 0, y);
    ctx.moveTo(0, py);
    ctx.lineTo(ancho, py);
  }
  ctx.stroke();

  // Ejes que pasan por el origen (centro de la plataforma)
  const [origenX, origenY] = aPixeles(vista, ancho, alto, 0, 0);
  ctx.strokeStyle = COLORES.ejes;
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(origenX, 0);
  ctx.lineTo(origenX, alto);
  ctx.moveTo(0, origenY);
  ctx.lineTo(ancho, origenY);
  ctx.stroke();

  // Contorno de la plataforma, siempre ±250 mm aunque la vista esté ajustada
  const [x1, y1] = aPixeles(vista, ancho, alto, -PLATAFORMA_MM, PLATAFORMA_MM);
  const [x2, y2] = aPixeles(vista, ancho, alto, PLATAFORMA_MM, -PLATAFORMA_MM);
  ctx.strokeStyle = COLORES.plataforma;
  ctx.lineWidth = 2;
  ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);

  // Apoyos: si quedan fuera de la vista ajustada se dibujan en el borde, como orientación
  ctx.fillStyle = COLORES.texto;
  ctx.font = '600 13px sans-serif';
  for (const apoyo of APOYOS) {
    const [px0, py0] = aPixeles(vista, ancho, alto, apoyo.x, apoyo.y);
    const px = acotar(px0, MARGEN_APOYOS, ancho - MARGEN_APOYOS);
    const py = acotar(py0, MARGEN_APOYOS, alto - MARGEN_APOYOS);
    const izquierda = apoyo.x < 0;
    const arriba = apoyo.y > 0;
    ctx.textAlign = izquierda ? 'left' : 'right';
    ctx.textBaseline = arriba ? 'top' : 'bottom';
    ctx.fillText(apoyo.nombre, px + (izquierda ? 4 : -4), py + (arriba ? 4 : -4));
  }

  // Rótulos de ejes y frente (lado C2–C3, arriba)
  ctx.font = '12px sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'bottom';
  ctx.fillText(etiquetas.ejeX, ancho / 2, alto - 2);
  ctx.textAlign = 'left';
  ctx.textBaseline = 'bottom';
  ctx.fillText(etiquetas.ejeY, 6, alto / 2);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'top';
  ctx.fillText(etiquetas.frente, ancho / 2, 4);

  // Trayectoria: un trazo por tramo continuo
  ctx.strokeStyle = COLORES.trayectoria;
  ctx.fillStyle = COLORES.trayectoria;
  ctx.lineWidth = 1.5;
  ctx.lineJoin = 'round';
  for (const tramo of tramos) {
    if (tramo.length === 1) {
      const [px, py] = aPixeles(vista, ancho, alto, tramo[0].cop_x_mm as number, tramo[0].cop_y_mm as number);
      ctx.beginPath();
      ctx.arc(px, py, 1.5, 0, 2 * Math.PI);
      ctx.fill();
      continue;
    }
    ctx.beginPath();
    tramo.forEach((muestra, i) => {
      const [px, py] = aPixeles(vista, ancho, alto, muestra.cop_x_mm as number, muestra.cop_y_mm as number);
      if (i === 0) {
        ctx.moveTo(px, py);
      } else {
        ctx.lineTo(px, py);
      }
    });
    ctx.stroke();
  }

  // Punto actual, solo si tiene COP numérico
  if (actual !== null && actual.cop_x_mm !== null && actual.cop_y_mm !== null) {
    const [px, py] = aPixeles(vista, ancho, alto, actual.cop_x_mm, actual.cop_y_mm);
    ctx.fillStyle = COLORES.actual;
    ctx.beginPath();
    ctx.arc(px, py, 5, 0, 2 * Math.PI);
    ctx.fill();
  }
}

/** Paso "redondo" (1, 2 o 5 × 10^n) que cubre `aproximado`. */
function pasoNatural(aproximado: number): number {
  const potencia = 10 ** Math.floor(Math.log10(aproximado));
  const fraccion = aproximado / potencia;
  const base = fraccion <= 1 ? 1 : fraccion <= 2 ? 2 : fraccion <= 5 ? 5 : 10;
  return base * potencia;
}

/**
 * Dibuja una serie temporal: tiempo de 0 a `tMax` (s) en el eje horizontal y el valor de `valor`
 * (mm) en el vertical, con un trazo por tramo continuo. `rangoY` lo calcula quien llama.
 */
export function dibujarSerieTiempo(
  ctx: CanvasRenderingContext2D,
  ancho: number,
  alto: number,
  tramos: MsgMuestra[][],
  tMax: number,
  rangoY: [number, number],
  titulo: string,
  unidad: string,
  valor: (muestra: MsgMuestra) => number | null,
): void {
  const izquierda = 56;
  const derecha = 16;
  const superior = 28;
  const inferior = 30;
  const anchoArea = ancho - izquierda - derecha;
  const altoArea = alto - superior - inferior;

  ctx.fillStyle = COLORES.fondo;
  ctx.fillRect(0, 0, ancho, alto);
  if (anchoArea <= 0 || altoArea <= 0) {
    return;
  }

  const duracion = tMax > 0 ? tMax : 1;
  const [yMin, yMax] = rangoY;
  const rangoValor = yMax - yMin > 0 ? yMax - yMin : 1;
  const xPixel = (t: number): number => izquierda + (acotar(t, 0, duracion) / duracion) * anchoArea;
  const yPixel = (v: number): number => superior + (1 - (v - yMin) / rangoValor) * altoArea;

  // Rejilla y rótulos del tiempo (s)
  const pasoT = pasoNatural(duracion / 5);
  ctx.font = '11px sans-serif';
  ctx.fillStyle = COLORES.texto;
  ctx.strokeStyle = COLORES.rejilla;
  ctx.lineWidth = 1;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'top';
  const nTicksT = Math.floor(duracion / pasoT + 1e-9);
  for (let i = 0; i <= nTicksT; i++) {
    const t = i * pasoT;
    const px = xPixel(t);
    ctx.beginPath();
    ctx.moveTo(px, superior);
    ctx.lineTo(px, superior + altoArea);
    ctx.stroke();
    ctx.fillText(`${Number(t.toFixed(3))} s`, px, superior + altoArea + 4);
  }

  // Rejilla y rótulos del valor (mm)
  const divisionesV = 4;
  ctx.textAlign = 'right';
  ctx.textBaseline = 'middle';
  for (let i = 0; i <= divisionesV; i++) {
    const v = yMin + (rangoValor * i) / divisionesV;
    const py = yPixel(v);
    ctx.beginPath();
    ctx.moveTo(izquierda, py);
    ctx.lineTo(izquierda + anchoArea, py);
    ctx.stroke();
    ctx.fillText(v.toFixed(1), izquierda - 6, py);
  }

  // Ejes
  ctx.strokeStyle = COLORES.ejes;
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(izquierda, superior);
  ctx.lineTo(izquierda, superior + altoArea);
  ctx.lineTo(izquierda + anchoArea, superior + altoArea);
  ctx.stroke();

  // Título y unidad
  ctx.fillStyle = COLORES.texto;
  ctx.font = '600 12px sans-serif';
  ctx.textAlign = 'left';
  ctx.textBaseline = 'top';
  ctx.fillText(`${titulo} (${unidad})`, izquierda, 6);

  // Trazos por tramo continuo
  ctx.strokeStyle = COLORES.trayectoria;
  ctx.fillStyle = COLORES.trayectoria;
  ctx.lineWidth = 1.5;
  ctx.lineJoin = 'round';
  for (const tramo of tramos) {
    const puntos = tramo
      .map((muestra) => ({ t: muestra.t_s, v: valor(muestra) }))
      .filter((p): p is { t: number; v: number } => p.v !== null);
    if (puntos.length === 1) {
      ctx.beginPath();
      ctx.arc(xPixel(puntos[0].t), yPixel(puntos[0].v), 1.5, 0, 2 * Math.PI);
      ctx.fill();
      continue;
    }
    ctx.beginPath();
    puntos.forEach((p, i) => {
      if (i === 0) {
        ctx.moveTo(xPixel(p.t), yPixel(p.v));
      } else {
        ctx.lineTo(xPixel(p.t), yPixel(p.v));
      }
    });
    ctx.stroke();
  }
}
