import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { EstadoRest, PruebaRest } from '../../core/models/rest';
import { WEBSOCKET_FACTORY } from '../../core/services/stream.service';
import { MedicionPage } from './medicion.page';
import { MedicionStore } from './medicion.store';

/* Todos los valores de este spec son SIMULADOS (datos de prueba, no mediciones). */

/** Configuración del backend usada por todos los tests (SIMULADO). */
const CONFIG = { apiUrl: 'http://x:9' };

/** WebSocket falso: el test controla apertura, mensajes y cierres. Copia de la de `stream.service.spec.ts`. */
class WebSocketFalso {
  /** Todas las instancias creadas, para contarlas en los tests. */
  static instancias: WebSocketFalso[] = [];

  readyState = 0;
  onopen: ((ev: unknown) => void) | null = null;
  onmessage: ((ev: { data: string }) => void) | null = null;
  onclose: ((ev: unknown) => void) | null = null;
  onerror: ((ev: unknown) => void) | null = null;

  constructor(readonly url: string) {
    WebSocketFalso.instancias.push(this);
  }

  /** Simula que la conexión se establece. */
  abrir(): void {
    this.readyState = 1;
    this.onopen?.({});
  }

  /** Simula la llegada de un objeto JSON del stream. */
  enviar(mensaje: object): void {
    this.onmessage?.({ data: JSON.stringify(mensaje) });
  }

  /** Simula un texto cualquiera (no JSON, etc.). */
  recibirTexto(texto: string): void {
    this.onmessage?.({ data: texto });
  }

  /** Simula que el servidor cierra la conexión. */
  cerrarDesdeServidor(): void {
    this.readyState = 3;
    this.onclose?.({});
  }

  close(): void {
    this.readyState = 3;
  }
}

const PRUEBA_ID = 'p-1';

/** Prueba de REST (SIMULADA). */
function pruebaRest(estado: PruebaRest['estado'] = 'activa'): PruebaRest {
  return {
    id: PRUEBA_ID,
    condicion: 2,
    duracion_s: 10,
    estado,
    inicio: '2026-12-13T15:00:00+00:00',
    fin: estado === 'activa' ? null : '2026-12-13T15:00:10+00:00',
    origen: 'simulado',
    calibracion: 'cal-3',
    contadores: {
      recibidas: 100,
      validas: 98,
      descartadas: 0,
      invalidas: 0,
      fuera_de_orden: 0,
      duplicadas: 0,
      perdidas: 2,
      frecuencia_hz: 9.8,
    },
  };
}

/** Estado de `GET /estado` con un simulador conectado y calibración simulada vigente (SIMULADO). */
function estadoRest(opciones: { conectado?: boolean; enDuda?: boolean; prueba?: boolean } = {}): EstadoRest {
  const conectado = opciones.conectado ?? true;
  return {
    dispositivo: {
      conectado,
      firmware: conectado ? 'simulador-0.2' : null,
      origen: conectado ? 'simulado' : null,
      ultima_tara: null,
    },
    prueba_activa: opciones.prueba ? pruebaRest('activa') : null,
    calibracion: {
      disponible: true,
      vigente: {
        real: null,
        simulado: conectado
          ? {
              id: 'cal-3',
              version: 3,
              en_duda: opciones.enDuda ?? false,
              validacion_rapida: {
                resultado: 'pasa',
                valida_hasta: '2026-12-13T16:00:00+00:00',
                vigente: true,
              },
            }
          : null,
      },
      en_curso: null,
    },
    cero: conectado ? { real: null, simulado: { antiguedad_s: 12, id: 'cero-1', fuente: 'tara' } } : null,
  };
}

/** Muestra SIMULADA con COP numérico. */
function muestra(seq: number, extra: Partial<Record<string, unknown>> = {}): object {
  return {
    tipo: 'muestra',
    prueba_id: PRUEBA_ID,
    seq,
    t_ms: seq * 100,
    t_s: seq / 10,
    origen: 'simulado',
    conversion: 'calibrada',
    peso_kg: 70.012,
    cop_x_mm: 12.3,
    cop_y_mm: -4.8,
    cop_estado: 'ok',
    saturada: false,
    celdas_saturadas: [],
    crudo: null,
    neto: null,
    ...extra,
  };
}

const PRUEBA_INICIADA = {
  tipo: 'prueba_iniciada',
  prueba_id: PRUEBA_ID,
  condicion: 2,
  duracion_s: 10,
  inicio: '2026-12-13T15:00:00+00:00',
  origen: 'simulado',
  calibracion: 'cal-3',
  conversion: 'calibrada',
};

const PRUEBA_TERMINADA = {
  tipo: 'prueba_terminada',
  prueba_id: PRUEBA_ID,
  estado: 'detenida',
  fin: '2026-12-13T15:00:04+00:00',
  contadores: {
    recibidas: 40,
    validas: 38,
    descartadas: 1,
    invalidas: 0,
    fuera_de_orden: 0,
    duplicadas: 0,
    perdidas: 2,
    frecuencia_hz: 9.5,
  },
};

const ESTADO_STREAM = {
  tipo: 'estado',
  contrato: '1.0',
  dispositivo: { conectado: true, origen: 'simulado', firmware: 'simulador-0.2' },
  prueba: null,
};

describe('MedicionPage', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    WebSocketFalso.instancias = [];
    TestBed.configureTestingModule({
      imports: [MedicionPage],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: WEBSOCKET_FACTORY, useValue: (url: string) => new WebSocketFalso(url) },
      ],
    });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  /** Crea la página sin responder nada aún. */
  function crear() {
    const fixture = TestBed.createComponent(MedicionPage);
    fixture.detectChanges();
    const httpMock = TestBed.inject(HttpTestingController);
    const texto = (): string => {
      fixture.detectChanges();
      return (fixture.nativeElement as HTMLElement).textContent ?? '';
    };
    const botones = (): HTMLButtonElement[] =>
      Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('button'));
    const boton = (nombre: string): HTMLButtonElement => {
      const encontrado = botones().find((b) => b.textContent?.trim() === nombre);
      if (!encontrado) {
        throw new Error(`No hay botón "${nombre}"`);
      }
      return encontrado;
    };
    const store = fixture.debugElement.injector.get(MedicionStore);
    /** Socket del stream: el último creado. */
    const socket = (): WebSocketFalso => WebSocketFalso.instancias[WebSocketFalso.instancias.length - 1];
    return { fixture, httpMock, texto, boton, botones, store, socket };
  }

  /** Crea la página y completa el arranque: `/config.json`, `GET /estado` y el socket abierto. */
  async function arrancar(estado: EstadoRest = estadoRest()) {
    const pagina = crear();
    await vi.advanceTimersByTimeAsync(0);
    pagina.httpMock.expectOne('/config.json').flush(CONFIG);
    pagina.httpMock.expectOne(`${CONFIG.apiUrl}/estado`).flush(estado);
    pagina.socket().abrir();
    pagina.fixture.detectChanges();
    return pagina;
  }

  it('muestra el aviso de no diagnóstico nada más crearse (RF-24)', () => {
    const { texto } = crear();
    expect(texto()).toContain(
      'Herramienta de investigación y apoyo; sus resultados no constituyen un diagnóstico médico',
    );
  });

  it('muestra dispositivo simulado, la versión de la calibración, la validación rápida y la antigüedad del cero (RF-18)', async () => {
    const { texto } = await arrancar();
    expect(texto()).toContain('Dispositivo: conectado');
    expect(texto()).toContain('simulado');
    expect(texto()).toContain('versión 3');
    expect(texto()).toContain('pasa');
    expect(texto()).toContain('hace 12 s');
    expect(texto()).not.toContain('en duda');
  });

  it('muestra "en duda" cuando la calibración vigente lo está (RF-18)', async () => {
    const { texto } = await arrancar(estadoRest({ enDuda: true }));
    expect(texto()).toContain('en duda');
  });

  it('repite GET /estado cada 2 s (RF-18)', async () => {
    const { httpMock } = await arrancar();
    await vi.advanceTimersByTimeAsync(2000);
    httpMock.expectOne(`${CONFIG.apiUrl}/estado`).flush(estadoRest());
    httpMock.verify();
  });

  it('muestra "Backend no alcanzable" ante un error de red (RF-18)', async () => {
    const pagina = crear();
    await vi.advanceTimersByTimeAsync(0);
    pagina.httpMock.expectOne('/config.json').flush(CONFIG);
    pagina.httpMock.expectOne(`${CONFIG.apiUrl}/estado`).error(new ProgressEvent('error'));
    expect(pagina.texto()).toContain('Backend no alcanzable');
  });

  it('un mensaje de dispositivo o de prueba dispara una consulta extra de /estado (RF-18)', async () => {
    const { httpMock, socket } = await arrancar();
    socket().enviar({ tipo: 'dispositivo', conectado: false, origen: null, firmware: null });
    httpMock.expectOne(`${CONFIG.apiUrl}/estado`).flush(estadoRest({ conectado: false }));
    socket().enviar(PRUEBA_INICIADA);
    httpMock.expectOne(`${CONFIG.apiUrl}/estado`).flush(estadoRest({ prueba: true }));
    httpMock.verify();
  });

  it('muestra "DATOS SIMULADOS" y lo sigue mostrando tras terminar la prueba (RF-19)', async () => {
    const { texto, socket, httpMock } = await arrancar(estadoRest({ prueba: true }));
    socket().enviar(PRUEBA_INICIADA);
    httpMock.expectOne(`${CONFIG.apiUrl}/estado`).flush(estadoRest({ prueba: true }));
    expect(texto()).toContain('DATOS SIMULADOS');
    socket().enviar(PRUEBA_TERMINADA);
    expect(texto()).toContain('DATOS SIMULADOS');
    httpMock.expectOne(`${CONFIG.apiUrl}/estado`).flush(estadoRest());
  });

  it('sin dispositivo, Tarar, Iniciar y Detener están deshabilitados (RF-20..RF-22)', async () => {
    const { boton } = await arrancar(estadoRest({ conectado: false }));
    expect(boton('Tarar').disabled).toBe(true);
    expect(boton('Iniciar').disabled).toBe(true);
    expect(boton('Detener').disabled).toBe(true);
  });

  it('conectado y sin prueba: Tarar e Iniciar habilitados y Detener deshabilitado (RF-20..RF-22)', async () => {
    const { boton } = await arrancar(estadoRest());
    expect(boton('Tarar').disabled).toBe(false);
    expect(boton('Iniciar').disabled).toBe(false);
    expect(boton('Detener').disabled).toBe(true);
  });

  it('con prueba activa: Detener habilitado y Tarar e Iniciar deshabilitados (RF-20..RF-22)', async () => {
    const { boton } = await arrancar(estadoRest({ prueba: true }));
    expect(boton('Detener').disabled).toBe(false);
    expect(boton('Tarar').disabled).toBe(true);
    expect(boton('Iniciar').disabled).toBe(true);
  });

  it('Tarar: hace POST /dispositivo/tarar, muestra "Tara en curso" y después "Tara terminada" y vuelve a pedir /estado (RF-20)', async () => {
    const { boton, texto, httpMock } = await arrancar();
    boton('Tarar').click();
    expect(texto()).toContain('Tara en curso');
    const peticion = httpMock.expectOne(`${CONFIG.apiUrl}/dispositivo/tarar`);
    expect(peticion.request.method).toBe('POST');
    peticion.flush({ resultado: 'terminado', ultima_tara: '2026-12-13T15:00:00+00:00', cero_id: 'cero-2', lecturas: 50 });
    expect(texto()).toContain('Tara terminada');
    httpMock.expectOne(`${CONFIG.apiUrl}/estado`).flush(estadoRest());
  });

  it('Iniciar: el selector ofrece las 4 condiciones de RF-21', async () => {
    const { fixture } = await arrancar();
    const select = (fixture.nativeElement as HTMLElement).querySelector('select[aria-label="Condición de la prueba"]');
    const textos = Array.from(select?.querySelectorAll('option') ?? []).map((o) => o.textContent?.trim());
    expect(textos).toEqual([
      'Ojos abiertos / superficie rígida',
      'Ojos cerrados / superficie rígida',
      'Ojos abiertos / superficie blanda (espuma)',
      'Ojos cerrados / superficie blanda (espuma)',
    ]);
  });

  it('Iniciar con condición 2 y duración 10 hace POST /pruebas con ese cuerpo; el valor inicial de duración es 30 (RF-21)', async () => {
    const { fixture, boton, httpMock } = await arrancar();
    const el = fixture.nativeElement as HTMLElement;
    const duracion = el.querySelector<HTMLInputElement>('input[aria-label="Duración en segundos"]');
    expect(duracion?.value).toBe('30');

    const select = el.querySelector<HTMLSelectElement>('select[aria-label="Condición de la prueba"]');
    if (select) {
      select.value = '2';
      select.dispatchEvent(new Event('change'));
    }
    if (duracion) {
      duracion.value = '10';
      duracion.dispatchEvent(new Event('input'));
    }
    boton('Iniciar').click();

    const peticion = httpMock.expectOne(`${CONFIG.apiUrl}/pruebas`);
    expect(peticion.request.method).toBe('POST');
    expect(peticion.request.body).toEqual({ condicion: 2, duracion_s: 10 });
    peticion.flush({ prueba: pruebaRest() });
  });

  it('con duración vacía, 0 o -3 no hace la petición y muestra "Duración no válida" (RF-21)', async () => {
    const { fixture, boton, texto, httpMock } = await arrancar();
    const duracion = (fixture.nativeElement as HTMLElement).querySelector<HTMLInputElement>(
      'input[aria-label="Duración en segundos"]',
    );
    for (const valor of ['', '0', '-3']) {
      if (duracion) {
        duracion.value = valor;
        duracion.dispatchEvent(new Event('input'));
      }
      boton('Iniciar').click();
      expect(texto()).toContain('Duración no válida');
    }
    httpMock.expectNone(`${CONFIG.apiUrl}/pruebas`);
  });

  it('409 sin_calibracion_vigente muestra el mensaje del backend y la indicación, sin JSON crudo (RF-23)', async () => {
    const { boton, texto, httpMock } = await arrancar();
    boton('Iniciar').click();
    httpMock.expectOne(`${CONFIG.apiUrl}/pruebas`).flush(
      { error: { codigo: 'sin_calibracion_vigente', mensaje: 'No hay una calibración vigente' } },
      { status: 409, statusText: 'Conflict' },
    );
    const contenido = texto();
    expect(contenido).toContain('No hay una calibración vigente');
    expect(contenido).toContain('scripts/calibrar_plataforma.py');
    expect(contenido).not.toContain('{');
  });

  it('504 dispositivo_sin_respuesta muestra la indicación de conexión; status 0 muestra "Backend no alcanzable" (RF-23)', async () => {
    const { boton, texto, httpMock } = await arrancar();
    boton('Iniciar').click();
    httpMock.expectOne(`${CONFIG.apiUrl}/pruebas`).flush(
      { error: { codigo: 'dispositivo_sin_respuesta', mensaje: 'El dispositivo no responde' } },
      { status: 504, statusText: 'Gateway Timeout' },
    );
    expect(texto()).toContain('El dispositivo no responde');
    expect(texto()).toContain('conexión');

    boton('Iniciar').click();
    httpMock.expectOne(`${CONFIG.apiUrl}/pruebas`).error(new ProgressEvent('error'));
    expect(texto()).toContain('Backend no alcanzable');
  });

  it('Detener hace POST al id de la prueba, muestra advertencias y, al terminar, el estado final y los contadores; los datos se conservan (RF-22)', async () => {
    const { boton, texto, httpMock, socket, store } = await arrancar(estadoRest({ prueba: true }));
    socket().enviar(PRUEBA_INICIADA);
    for (let seq = 0; seq < 5; seq++) {
      socket().enviar(muestra(seq));
    }
    const longitudAntes = store.buffer.longitud;

    boton('Detener').click();
    const peticion = httpMock.expectOne(`${CONFIG.apiUrl}/pruebas/${PRUEBA_ID}/detener`);
    expect(peticion.request.method).toBe('POST');
    peticion.flush({ prueba: pruebaRest('detenida'), advertencias: ['Se perdieron 2 muestras'] });
    expect(texto()).toContain('Se perdieron 2 muestras');

    socket().enviar(PRUEBA_TERMINADA);
    const contenido = texto();
    expect(contenido).toContain('detenida');
    expect(contenido).toContain('Válidas: 38');
    expect(contenido).toContain('Perdidas: 2');
    expect(contenido).toContain('Descartadas: 1');
    expect(contenido).toContain('9.5');
    expect(store.buffer.longitud).toBe(longitudAntes);
    // Tras Detener y tras prueba_terminada se pide /estado (puede haber dos peticiones pendientes)
    httpMock.match(`${CONFIG.apiUrl}/estado`).forEach((p) => p.flush(estadoRest()));
  });

  it('muestra el peso de la última muestra con 3 decimales y "—" sin calibración (RF-28)', async () => {
    const { socket, texto } = await arrancar(estadoRest({ prueba: true }));
    socket().enviar(PRUEBA_INICIADA);
    socket().enviar(muestra(0, { peso_kg: 70.012 }));
    expect(texto()).toContain('70.012 kg');

    socket().enviar(
      muestra(1, {
        conversion: 'sin_calibracion',
        peso_kg: null,
        cop_x_mm: null,
        cop_y_mm: null,
        cop_estado: 'sin_calibracion',
        crudo: { C1: 120500, C2: -84800, C3: 40300, C4: -14900 },
        neto: null,
      }),
    );
    expect(texto()).toContain('—');
    expect(texto()).not.toContain('70.012 kg');
  });

  it('explica los huecos de COP: carga insuficiente, sin calibración con crudo, y celda saturada (RF-29)', async () => {
    const { socket, texto } = await arrancar(estadoRest({ prueba: true }));
    socket().enviar(PRUEBA_INICIADA);

    socket().enviar(muestra(0, { peso_kg: 1.2, cop_x_mm: null, cop_y_mm: null, cop_estado: 'carga_insuficiente' }));
    expect(texto()).toContain('carga insuficiente (< 2 kg)');

    socket().enviar(
      muestra(1, {
        conversion: 'sin_calibracion',
        peso_kg: null,
        cop_x_mm: null,
        cop_y_mm: null,
        cop_estado: 'sin_calibracion',
        crudo: { C1: 120500, C2: -84800, C3: 40300, C4: -14900 },
      }),
    );
    const sinCal = texto();
    expect(sinCal).toContain('prueba sin calibración: no se muestra COP');
    for (const celda of ['C1', 'C2', 'C3', 'C4']) {
      expect(sinCal).toContain(celda);
    }
    expect(sinCal).toContain('120500');

    socket().enviar(muestra(2, { saturada: true, celdas_saturadas: ['C2'] }));
    expect(texto()).toContain('celda C2 saturada');
  });

  it('muestra el estado de conexión del stream y, con contrato 2.0, la incompatibilidad sin agregar muestras (RF-33, RF-34)', async () => {
    const pagina = crear();
    const { httpMock, texto, socket, store } = pagina;
    expect(texto()).toContain('Stream: desconectado');
    await vi.advanceTimersByTimeAsync(0);
    httpMock.expectOne('/config.json').flush(CONFIG);
    httpMock.expectOne(`${CONFIG.apiUrl}/estado`).flush(estadoRest());
    expect(texto()).toContain('Stream: conectando');
    socket().abrir();
    expect(texto()).toContain('Stream: conectado');
    socket().cerrarDesdeServidor();
    expect(texto()).toContain('Stream: desconectado');

    socket().abrir();
    socket().enviar({ ...ESTADO_STREAM, contrato: '2.0' });
    socket().enviar(PRUEBA_INICIADA);
    socket().enviar(muestra(0));
    expect(texto()).toContain('versión de contrato del stream incompatible');
    expect(store.buffer.longitud).toBe(0);
    httpMock.match(`${CONFIG.apiUrl}/estado`).forEach((p) => p.flush(estadoRest()));
    httpMock.verify();
  });

  it('con 7 000 muestras por el stream el buffer conserva 6 000 (RF-30)', async () => {
    const { socket, store } = await arrancar(estadoRest({ prueba: true }));
    socket().enviar(PRUEBA_INICIADA);
    for (let seq = 0; seq < 7000; seq++) {
      socket().enviar(muestra(seq));
    }
    expect(store.buffer.longitud).toBe(6000);
  });

  it('ignora en silencio los textos que no son JSON ni tipos conocidos', async () => {
    const { socket, store } = await arrancar();
    socket().recibirTexto('hola');
    socket().enviar({ tipo: 'otro' });
    expect(store.buffer.longitud).toBe(0);
  });
});
