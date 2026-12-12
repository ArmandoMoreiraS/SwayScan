import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { environment } from '../../../environments/environment';
import { EstadoBackend, HealthService } from './health.service';

describe('HealthService', () => {
  let servicio: HealthService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    servicio = TestBed.inject(HealthService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
  });

  it('emite alcanzable con la salud devuelta por el backend', () => {
    const resultados: EstadoBackend[] = [];
    servicio.consultar().subscribe((r) => resultados.push(r));

    httpMock.expectOne('/config.json').flush({ apiUrl: 'http://x:9' });
    httpMock.expectOne('http://x:9/health').flush({
      estado: 'ok',
      postgres: 'disponible',
      mongo: 'disponible',
    });

    expect(resultados).toEqual([
      {
        alcanzable: true,
        salud: { estado: 'ok', postgres: 'disponible', mongo: 'disponible' },
      },
    ]);
  });

  it('usa environment.apiUrl si config.json falla', () => {
    const resultados: EstadoBackend[] = [];
    servicio.consultar().subscribe((r) => resultados.push(r));

    httpMock
      .expectOne('/config.json')
      .flush('no encontrado', { status: 404, statusText: 'Not Found' });
    httpMock.expectOne(`${environment.apiUrl}/health`).flush({
      estado: 'ok',
      postgres: 'disponible',
      mongo: 'disponible',
    });

    expect(resultados.length).toBe(1);
    expect(resultados[0].alcanzable).toBe(true);
  });

  it('emite alcanzable false ante error de red sin lanzar error', () => {
    const resultados: EstadoBackend[] = [];
    let error: unknown = null;
    servicio.consultar().subscribe({
      next: (r) => resultados.push(r),
      error: (e) => (error = e),
    });

    httpMock.expectOne('/config.json').flush({ apiUrl: 'http://x:9' });
    httpMock
      .expectOne('http://x:9/health')
      .error(new ProgressEvent('error'));

    expect(error).toBeNull();
    expect(resultados).toEqual([{ alcanzable: false }]);
  });

  it('transmite tal cual una respuesta degradada', () => {
    const resultados: EstadoBackend[] = [];
    servicio.consultar().subscribe((r) => resultados.push(r));

    httpMock.expectOne('/config.json').flush({ apiUrl: 'http://x:9' });
    httpMock.expectOne('http://x:9/health').flush({
      estado: 'degradado',
      postgres: 'disponible',
      mongo: 'no_disponible',
    });

    expect(resultados).toEqual([
      {
        alcanzable: true,
        salud: { estado: 'degradado', postgres: 'disponible', mongo: 'no_disponible' },
      },
    ]);
  });
});
