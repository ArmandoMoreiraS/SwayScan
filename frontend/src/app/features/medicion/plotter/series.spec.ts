import { MsgMuestra } from '../../../core/models/stream';
import {
  BufferMuestras,
  CAPACIDAD_PLOTTER,
  aPixeles,
  rangoVertical,
  segmentar,
  vistaAjustada,
  vistaCompleta,
} from './series';

/** Construye una muestra SIMULADA. Con `x` nulo el COP no existe (carga insuficiente). */
function m(seq: number, x: number | null, y: number | null, t = seq / 10): MsgMuestra {
  return {
    tipo: 'muestra',
    prueba_id: 'prueba-simulada',
    seq,
    t_ms: seq * 100,
    t_s: t,
    origen: 'simulado',
    conversion: 'calibrada',
    peso_kg: 70,
    cop_x_mm: x,
    cop_y_mm: y,
    cop_estado: x !== null ? 'ok' : 'carga_insuficiente',
    saturada: false,
    celdas_saturadas: [],
    crudo: null,
    neto: null,
  };
}

describe('BufferMuestras (RF-30)', () => {
  it('mantiene como máximo 6000 muestras descartando las más antiguas', () => {
    const buffer = new BufferMuestras();
    for (let seq = 0; seq < 7000; seq++) {
      buffer.push(m(seq, 0, 0));
    }
    expect(CAPACIDAD_PLOTTER).toBe(6000);
    expect(buffer.longitud).toBe(6000);
    expect(buffer.datos()[0].seq).toBe(1000);
    expect(buffer.datos()[buffer.datos().length - 1].seq).toBe(6999);
  });

  it('limpiar() vacía el buffer', () => {
    const buffer = new BufferMuestras();
    buffer.push(m(0, 1, 1));
    buffer.push(m(1, 2, 2));
    buffer.limpiar();
    expect(buffer.longitud).toBe(0);
    expect(buffer.datos()).toEqual([]);
  });
});

describe('BufferMuestras (RF-25)', () => {
  it('devuelve las mismas muestras que se empujaron, sin transformación', () => {
    const buffer = new BufferMuestras();
    const a = m(0, 12.3, -4.8, 0);
    const b = m(1, null, null, 0.1);
    buffer.push(a);
    buffer.push(b);
    const datos = buffer.datos();
    expect(datos[0]).toBe(a);
    expect(datos[1]).toBe(b);
    expect(datos[0].cop_x_mm).toBe(12.3);
    expect(datos[0].cop_y_mm).toBe(-4.8);
    expect(datos[0].t_s).toBe(0);
    expect(datos[1].peso_kg).toBe(70);
  });
});

describe('segmentar (RF-29)', () => {
  it('corta en los COP nulos: 5 numéricas, 5 nulas y 4 numéricas dan 2 tramos (5 y 4)', () => {
    const muestras = [
      ...[0, 1, 2, 3, 4].map((s) => m(s, s, s)),
      ...[5, 6, 7, 8, 9].map((s) => m(s, null, null)),
      ...[10, 11, 12, 13].map((s) => m(s, s, s)),
    ];
    const tramos = segmentar(muestras);
    expect(tramos.length).toBe(2);
    expect(tramos[0].length).toBe(5);
    expect(tramos[1].length).toBe(4);
  });

  it('corta en un hueco de seq: 0,1,2,5,6 dan 2 tramos', () => {
    const tramos = segmentar([0, 1, 2, 5, 6].map((s) => m(s, s, s)));
    expect(tramos.length).toBe(2);
    expect(tramos[0].map((p) => p.seq)).toEqual([0, 1, 2]);
    expect(tramos[1].map((p) => p.seq)).toEqual([5, 6]);
  });

  it('una secuencia continua sin nulos da 1 tramo', () => {
    const tramos = segmentar([0, 1, 2, 3].map((s) => m(s, s, s)));
    expect(tramos.length).toBe(1);
    expect(tramos[0].length).toBe(4);
  });

  it('solo nulos no da tramos', () => {
    expect(segmentar([0, 1, 2].map((s) => m(s, null, null)))).toEqual([]);
  });

  it('un solo punto numérico da un tramo de 1', () => {
    const tramos = segmentar([m(0, 1, 2)]);
    expect(tramos.length).toBe(1);
    expect(tramos[0].length).toBe(1);
  });
});

describe('vistaCompleta (RF-26)', () => {
  it('es la plataforma completa, ±250 mm', () => {
    expect(vistaCompleta()).toEqual({ xmin: -250, xmax: 250, ymin: -250, ymax: 250 });
  });
});

describe('vistaAjustada (RF-26)', () => {
  it('trayectoria de 4 × 10 mm: lado mínimo 20 mm, mismo lado en ambos ejes y centrada', () => {
    const v = vistaAjustada([m(0, 0, 0), m(1, 4, 10)]);
    const lado = v.xmax - v.xmin;
    expect(lado).toBeCloseTo(v.ymax - v.ymin, 6);
    expect(lado).toBeGreaterThanOrEqual(20);
    expect((v.xmin + v.xmax) / 2).toBeCloseTo(2, 6);
    expect((v.ymin + v.ymax) / 2).toBeCloseTo(5, 6);
  });

  it('trayectoria de 100 × 40 mm: lado ≥ 100, mismo en ambos ejes y margen ≤ 20 %', () => {
    const v = vistaAjustada([m(0, 0, 0), m(1, 100, 40)]);
    const lado = v.xmax - v.xmin;
    expect(lado).toBeCloseTo(v.ymax - v.ymin, 6);
    expect(lado).toBeGreaterThanOrEqual(100);
    expect(lado).toBeLessThanOrEqual(120);
  });

  it('sin puntos devuelve una vista de 20 mm centrada en (0, 0)', () => {
    const v = vistaAjustada([]);
    expect(v.xmax - v.xmin).toBeCloseTo(20, 6);
    expect(v.ymax - v.ymin).toBeCloseTo(20, 6);
    expect((v.xmin + v.xmax) / 2).toBeCloseTo(0, 6);
    expect((v.ymin + v.ymax) / 2).toBeCloseTo(0, 6);
  });
});

describe('rangoVertical (RF-27)', () => {
  it('[1.0, 2.5] tiene ancho ≥ 10 y contiene el rango', () => {
    const [min, max] = rangoVertical([1.0, 2.5]);
    expect(max - min).toBeGreaterThanOrEqual(10);
    expect(min).toBeLessThanOrEqual(1.0);
    expect(max).toBeGreaterThanOrEqual(2.5);
  });

  it('[-30, 40] contiene ambos extremos', () => {
    const [min, max] = rangoVertical([-30, 40]);
    expect(min).toBeLessThanOrEqual(-30);
    expect(max).toBeGreaterThanOrEqual(40);
  });

  it('vacío devuelve [-5, 5]', () => {
    expect(rangoVertical([])).toEqual([-5, 5]);
  });
});

describe('aPixeles (RF-26)', () => {
  it('con la vista completa y canvas 500 × 500: el origen va al centro', () => {
    expect(aPixeles(vistaCompleta(), 500, 500, 0, 0)).toEqual([250, 250]);
  });

  it('con la vista completa: (250, 250) cae en la esquina superior derecha (y hacia arriba)', () => {
    expect(aPixeles(vistaCompleta(), 500, 500, 250, 250)).toEqual([500, 0]);
  });

  it('canvas 600 × 300: misma escala en ambos ejes y el centro queda en el centro del canvas', () => {
    const v = vistaCompleta();
    const [cx, cy] = aPixeles(v, 600, 300, 0, 0);
    expect(cx).toBeCloseTo(300, 6);
    expect(cy).toBeCloseTo(150, 6);
    // escala = min(600/500, 300/500) = 0,6: 250 mm en x y en y ocupan lo mismo
    const [px] = aPixeles(v, 600, 300, 250, 0);
    const [, py] = aPixeles(v, 600, 300, 0, 250);
    expect(px - cx).toBeCloseTo(150, 6);
    expect(cy - py).toBeCloseTo(150, 6);
  });

  it('un COP junto a C1 (x=+200, y=−200) cae en el cuadrante inferior derecho', () => {
    const [px, py] = aPixeles(vistaCompleta(), 500, 500, 200, -200);
    expect(px).toBeGreaterThan(250);
    expect(py).toBeGreaterThan(250);
  });
});
