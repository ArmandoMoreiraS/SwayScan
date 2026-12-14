import { HttpErrorResponse } from '@angular/common/http';
import { traducirError } from './errores';

/** Construye un HttpErrorResponse de prueba con la URL del backend, para comprobar que no se filtra. */
function errorHttp(status: number, cuerpo: unknown): HttpErrorResponse {
  return new HttpErrorResponse({ status, error: cuerpo, url: 'http://x:9/pruebas' });
}

describe('traducirError', () => {
  it('traduce sin_calibracion_vigente con el mensaje del backend y una indicación de calibración', () => {
    const r = traducirError(
      errorHttp(409, { error: { codigo: 'sin_calibracion_vigente', mensaje: 'No hay una calibración vigente' } }),
    );
    expect(r.mensaje).toBe('No hay una calibración vigente');
    expect(r.indicacion).toMatch(/validación rápida|calibración/);
    expect(r.codigo).toBe('sin_calibracion_vigente');
  });

  it('traduce cero_desactualizado con una indicación para tarar de nuevo', () => {
    const r = traducirError(errorHttp(409, { error: { codigo: 'cero_desactualizado', mensaje: 'El cero está desactualizado' } }));
    expect(r.indicacion).toMatch(/tarar|Tare/);
  });

  it('traduce 504 dispositivo_sin_respuesta con una indicación de conexión', () => {
    const r = traducirError(errorHttp(504, { error: { codigo: 'dispositivo_sin_respuesta', mensaje: 'El dispositivo no respondió' } }));
    expect(r.mensaje).toBe('El dispositivo no respondió');
    expect(r.indicacion).toMatch(/conexión/);
  });

  it('status 0 da "Backend no alcanzable"', () => {
    const r = traducirError(errorHttp(0, null));
    expect(r.mensaje).toBe('Backend no alcanzable');
  });

  it('422 da "Datos no válidos"', () => {
    const r = traducirError(errorHttp(422, { detail: [{ loc: ['body', 'duracion_s'], msg: 'no válido' }] }));
    expect(r.mensaje).toBe('Datos no válidos');
  });

  it('un código 409 desconocido conserva el mensaje del backend y no tiene indicación', () => {
    const r = traducirError(errorHttp(409, { error: { codigo: 'codigo_nuevo', mensaje: 'Mensaje nuevo del backend' } }));
    expect(r.mensaje).toBe('Mensaje nuevo del backend');
    expect(r.indicacion).toBeNull();
    expect(r.codigo).toBe('codigo_nuevo');
  });

  it('un cuerpo ausente da un mensaje genérico', () => {
    const r = traducirError(errorHttp(500, null));
    expect(r.mensaje).toBe('No se pudo completar la operación');
  });

  it('un cuerpo que no es JSON da un mensaje genérico sin la traza', () => {
    const r = traducirError(errorHttp(500, 'Traceback (most recent call last): boom'));
    expect(r.mensaje).toBe('No se pudo completar la operación');
    expect(JSON.stringify(r)).not.toContain('Traceback');
  });

  it('un Error cualquiera da un mensaje genérico', () => {
    const r = traducirError(new Error('fallo interno'));
    expect(r.mensaje).toBe('No se pudo completar la operación');
    expect(JSON.stringify(r)).not.toContain('fallo interno');
  });

  it('ninguna salida contiene JSON, trazas ni la URL', () => {
    const casos = [
      errorHttp(409, { error: { codigo: 'prueba_activa', mensaje: 'Ya hay una prueba en curso.' } }),
      errorHttp(0, null),
      errorHttp(422, { detail: [] }),
      errorHttp(500, 'Traceback {x}'),
      new Error('x'),
    ];
    for (const caso of casos) {
      const r = traducirError(caso);
      const texto = [r.mensaje, r.indicacion ?? ''].join(' ');
      expect(texto).not.toContain('{');
      expect(texto).not.toContain('Traceback');
      expect(texto).not.toContain('http://x:9');
    }
  });

  it('todos los códigos de la lista del plan tienen indicación', () => {
    const codigos = [
      'cero_desactualizado',
      'validacion_rapida_requerida',
      'calibracion_en_duda',
      'sin_calibracion_vigente',
      'dispositivo_sin_respuesta',
      'dispositivo_rechazo',
      'prueba_activa',
      'operacion_en_curso',
      'procedimiento_en_curso',
      'dispositivo_no_conectado',
      'postgres_no_disponible',
    ];
    for (const codigo of codigos) {
      const r = traducirError(errorHttp(409, { error: { codigo, mensaje: 'Mensaje' } }));
      expect(r.indicacion, codigo).not.toBeNull();
    }
  });
});
