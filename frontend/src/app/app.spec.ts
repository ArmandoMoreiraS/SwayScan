import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { App } from './app';

describe('App', () => {
  beforeEach(async () => {
    vi.useFakeTimers();
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  /** Arranca el componente y deja pasar el primer `timer(0)` para que dispare la consulta. */
  async function arrancar() {
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await vi.advanceTimersByTimeAsync(0);
    const httpMock = TestBed.inject(HttpTestingController);
    return { fixture, httpMock, texto: () => (fixture.nativeElement as HTMLElement).textContent ?? '' };
  }

  it('should create the app', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    expect(app).toBeTruthy();
  });

  it('muestra el título y el pie de advertencia', async () => {
    const { texto } = await arrancar();
    expect(texto()).toContain('SwayScan');
    expect(texto()).toContain('no constituyen un diagnóstico médico');
  });

  it('muestra PostgreSQL y MongoDB disponibles cuando el backend responde ok', async () => {
    const { fixture, httpMock, texto } = await arrancar();
    httpMock.expectOne('/config.json').flush({ apiUrl: 'http://x:9' });
    httpMock.expectOne('http://x:9/health').flush({
      estado: 'ok',
      postgres: 'disponible',
      mongo: 'disponible',
    });
    fixture.detectChanges();

    expect(texto()).toContain('Backend: alcanzable');
    expect(texto()).toContain('PostgreSQL: disponible');
    expect(texto()).toContain('MongoDB: disponible');
    httpMock.verify();
  });

  it('muestra MongoDB no disponible con una respuesta degradada', async () => {
    const { fixture, httpMock, texto } = await arrancar();
    httpMock.expectOne('/config.json').flush({ apiUrl: 'http://x:9' });
    httpMock.expectOne('http://x:9/health').flush({
      estado: 'degradado',
      postgres: 'disponible',
      mongo: 'no_disponible',
    });
    fixture.detectChanges();

    expect(texto()).toContain('MongoDB: no disponible');
    httpMock.verify();
  });

  it('muestra backend no alcanzable ante error de red', async () => {
    const { fixture, httpMock, texto } = await arrancar();
    httpMock.expectOne('/config.json').flush({ apiUrl: 'http://x:9' });
    httpMock.expectOne('http://x:9/health').error(new ProgressEvent('error'));
    fixture.detectChanges();

    expect(texto()).toContain('Backend: no alcanzable');
    expect(texto()).not.toContain('PostgreSQL');
    httpMock.verify();
  });
});
