import { decodificarMensaje, contratoCompatible, CONTRATO_STREAM_MAYOR } from './stream';

// Ejemplos SIMULADOS del plan 005 §3.1 (ws-stream 1.0). No son mediciones.
const ESTADO = '{"tipo":"estado","contrato":"1.0","dispositivo":{"conectado":true,"origen":"simulado","firmware":"simulador-0.2"},"prueba":null}';
const PRUEBA_INICIADA = '{"tipo":"prueba_iniciada","prueba_id":"3f2b","condicion":2,"duracion_s":10.0,"inicio":"2026-12-13T15:00:00+00:00","origen":"simulado","calibracion":"cal-3","conversion":"calibrada"}';
const MUESTRA = '{"tipo":"muestra","prueba_id":"3f2b","seq":12,"t_ms":1200,"t_s":1.2,"origen":"simulado","conversion":"calibrada","peso_kg":70.012,"cop_x_mm":12.3,"cop_y_mm":-4.8,"cop_estado":"ok","saturada":false,"celdas_saturadas":[],"crudo":null,"neto":null}';
const DISPOSITIVO = '{"tipo":"dispositivo","conectado":false,"origen":null,"firmware":null}';
const PRUEBA_TERMINADA = '{"tipo":"prueba_terminada","prueba_id":"3f2b","estado":"completada","fin":"2026-12-13T15:00:10+00:00","contadores":{"recibidas":100,"validas":100,"descartadas":0,"invalidas":0,"fuera_de_orden":0,"duplicadas":0,"perdidas":0,"frecuencia_hz":10.0}}';

describe('decodificarMensaje', () => {
  it('decodifica un mensaje estado conservando sus campos', () => {
    const m = decodificarMensaje(ESTADO);
    expect(m?.tipo).toBe('estado');
    expect(m).toMatchObject({ contrato: '1.0', prueba: null });
  });

  it('decodifica un mensaje prueba_iniciada conservando sus campos', () => {
    const m = decodificarMensaje(PRUEBA_INICIADA);
    expect(m?.tipo).toBe('prueba_iniciada');
    expect(m).toMatchObject({ prueba_id: '3f2b', condicion: 2, calibracion: 'cal-3', conversion: 'calibrada' });
  });

  it('decodifica un mensaje muestra conservando sus campos', () => {
    const m = decodificarMensaje(MUESTRA);
    expect(m?.tipo).toBe('muestra');
    expect(m).toMatchObject({ seq: 12, t_s: 1.2, peso_kg: 70.012, cop_estado: 'ok', celdas_saturadas: [] });
  });

  it('decodifica un mensaje dispositivo conservando sus campos', () => {
    const m = decodificarMensaje(DISPOSITIVO);
    expect(m?.tipo).toBe('dispositivo');
    expect(m).toMatchObject({ conectado: false, origen: null, firmware: null });
  });

  it('decodifica un mensaje prueba_terminada conservando sus campos', () => {
    const m = decodificarMensaje(PRUEBA_TERMINADA);
    expect(m?.tipo).toBe('prueba_terminada');
    expect(m).toMatchObject({ estado: 'completada', contadores: { recibidas: 100, frecuencia_hz: 10.0 } });
  });

  it('devuelve null si el texto no es JSON', () => {
    expect(decodificarMensaje('hola')).toBeNull();
  });

  it('devuelve null si el JSON es un array', () => {
    expect(decodificarMensaje('[1]')).toBeNull();
  });

  it('devuelve null si el JSON es un número', () => {
    expect(decodificarMensaje('3')).toBeNull();
  });

  it('devuelve null si el objeto no tiene tipo', () => {
    expect(decodificarMensaje('{"seq":1}')).toBeNull();
  });

  it('devuelve null si el tipo es desconocido', () => {
    expect(decodificarMensaje('{"tipo":"otro"}')).toBeNull();
  });

  it('ignora campos extra sin error y los conserva', () => {
    const m = decodificarMensaje('{"tipo":"dispositivo","conectado":true,"origen":"real","firmware":"1.2","campo_nuevo":42}');
    expect(m?.tipo).toBe('dispositivo');
    expect(m).toMatchObject({ campo_nuevo: 42 });
  });
});

describe('contratoCompatible', () => {
  it('acepta 1.0 y 1.7 (misma versión mayor)', () => {
    expect(contratoCompatible('1.0')).toBe(true);
    expect(contratoCompatible('1.7')).toBe(true);
  });

  it('rechaza 2.0 (versión mayor distinta)', () => {
    expect(contratoCompatible('2.0')).toBe(false);
  });

  it('rechaza un formato inválido', () => {
    expect(contratoCompatible('x')).toBe(false);
  });

  it('CONTRATO_STREAM_MAYOR vale 1', () => {
    expect(CONTRATO_STREAM_MAYOR).toBe(1);
  });
});
