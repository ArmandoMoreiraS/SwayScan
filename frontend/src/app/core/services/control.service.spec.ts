import { TestBed } from '@angular/core/testing';
import { HttpErrorResponse, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { environment } from '../../../environments/environment';
import { ControlService } from './control.service';

describe('ControlService', () => {
  let servicio: ControlService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    servicio = TestBed.inject(ControlService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
  });

  it('estado() hace GET al backend y devuelve el cuerpo tal cual', () => {
    let recibido: unknown = null;
    servicio.estado().subscribe((e) => (recibido = e));

    httpMock.expectOne('/config.json').flush({ apiUrl: 'http://x:9' });
    const cuerpo = {
      dispositivo: { conectado: false, firmware: null, origen: null, ultima_tara: null },
      prueba_activa: null,
      calibracion: { disponible: true },
      cero: null,
    };
    httpMock.expectOne('http://x:9/estado').flush(cuerpo);

    expect(recibido).toEqual(cuerpo);
  });

  it('tarar() hace POST a /dispositivo/tarar sin cuerpo y devuelve el resultado', () => {
    let recibido: unknown = null;
    servicio.tarar().subscribe((r) => (recibido = r));

    httpMock.expectOne('/config.json').flush({ apiUrl: 'http://x:9' });
    const peticion = httpMock.expectOne('http://x:9/dispositivo/tarar');
    expect(peticion.request.method).toBe('POST');
    expect(peticion.request.body).toBeNull();
    peticion.flush({ resultado: 'terminado', ultima_tara: '2026-12-13T10:00:00+00:00', cero_id: 'c1', lecturas: 30 });

    expect(recibido).toEqual({ resultado: 'terminado', ultima_tara: '2026-12-13T10:00:00+00:00', cero_id: 'c1', lecturas: 30 });
  });

  it('iniciar(2, 10) hace POST a /pruebas con condicion y duracion_s', () => {
    servicio.iniciar(2, 10).subscribe();

    httpMock.expectOne('/config.json').flush({ apiUrl: 'http://x:9' });
    const peticion = httpMock.expectOne('http://x:9/pruebas');
    expect(peticion.request.method).toBe('POST');
    expect(peticion.request.body).toEqual({ condicion: 2, duracion_s: 10 });
    peticion.flush({ prueba: { id: 'abc' } });
  });

  it('detener("abc") hace POST a /pruebas/abc/detener', () => {
    servicio.detener('abc').subscribe();

    httpMock.expectOne('/config.json').flush({ apiUrl: 'http://x:9' });
    const peticion = httpMock.expectOne('http://x:9/pruebas/abc/detener');
    expect(peticion.request.method).toBe('POST');
    peticion.flush({ prueba: { id: 'abc' }, advertencias: [] });
  });

  it('una respuesta 409 hace que el Observable emita el HttpErrorResponse original', () => {
    let error: unknown = null;
    servicio.tarar().subscribe({ error: (e) => (error = e) });

    httpMock.expectOne('/config.json').flush({ apiUrl: 'http://x:9' });
    httpMock
      .expectOne('http://x:9/dispositivo/tarar')
      .flush(
        { error: { codigo: 'prueba_activa', mensaje: 'Ya hay una prueba en curso.' } },
        { status: 409, statusText: 'Conflict' },
      );

    expect(error).toBeInstanceOf(HttpErrorResponse);
    expect((error as HttpErrorResponse).status).toBe(409);
    expect((error as HttpErrorResponse).error.error.codigo).toBe('prueba_activa');
  });

  it('si config.json falla usa environment.apiUrl', () => {
    servicio.estado().subscribe();

    httpMock.expectOne('/config.json').flush('no encontrado', { status: 404, statusText: 'Not Found' });
    httpMock.expectOne(`${environment.apiUrl}/estado`).flush({});
  });
});
