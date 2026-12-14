import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { MensajeStream } from '../models/stream';
import { StreamService, WEBSOCKET_FACTORY, urlStream } from './stream.service';

/** Ejemplos SIMULADOS de los 5 tipos de mensaje (plan 005 §3.1). */
const ESTADO = '{"tipo":"estado","contrato":"1.0","dispositivo":{"conectado":true,"origen":"simulado","firmware":"simulador-0.2"},"prueba":null}';
const DISPOSITIVO = '{"tipo":"dispositivo","conectado":false,"origen":null,"firmware":null}';
const PRUEBA_INICIADA = '{"tipo":"prueba_iniciada","prueba_id":"3f2b","condicion":2,"duracion_s":10.0,"inicio":"2026-12-13T15:00:00+00:00","origen":"simulado","calibracion":"cal-3","conversion":"calibrada"}';
const MUESTRA = '{"tipo":"muestra","prueba_id":"3f2b","seq":12,"t_ms":1200,"t_s":1.2,"origen":"simulado","conversion":"calibrada","peso_kg":70.012,"cop_x_mm":12.3,"cop_y_mm":-4.8,"cop_estado":"ok","saturada":false,"celdas_saturadas":[],"crudo":null,"neto":null}';
const PRUEBA_TERMINADA = '{"tipo":"prueba_terminada","prueba_id":"3f2b","estado":"completada","fin":"2026-12-13T15:00:10+00:00","contadores":{"recibidas":100,"validas":100,"descartadas":0,"invalidas":0,"fuera_de_orden":0,"duplicadas":0,"perdidas":0,"frecuencia_hz":10.0}}';

/** WebSocket falso: el test controla apertura, mensajes y cierres. */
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

  /** Simula la llegada de un mensaje de texto. */
  recibir(texto: string): void {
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

/** Fábrica usada por el servicio; cada test puede sustituirla (por ejemplo, para que falle). */
let fabrica: (url: string) => WebSocket;

describe('urlStream', () => {
  it('convierte http en ws y añade /ws/stream', () => {
    expect(urlStream('http://localhost:8000')).toBe('ws://localhost:8000/ws/stream');
  });

  it('convierte https en wss', () => {
    expect(urlStream('https://x.org')).toBe('wss://x.org/ws/stream');
  });

  it('no duplica la barra final', () => {
    expect(urlStream('http://x:9/')).toBe('ws://x:9/ws/stream');
  });
});

describe('StreamService', () => {
  let servicio: StreamService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    vi.useFakeTimers();
    WebSocketFalso.instancias = [];
    fabrica = (url: string) => new WebSocketFalso(url) as unknown as WebSocket;
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: WEBSOCKET_FACTORY, useValue: (url: string) => fabrica(url) },
      ],
    });
    servicio = TestBed.inject(StreamService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
    vi.useRealTimers();
  });

  /** Abre el servicio y responde `/config.json` para que se cree el socket. */
  function abrirConConfig(): void {
    servicio.abrir();
    httpMock.expectOne('/config.json').flush({ apiUrl: 'http://localhost:8000' });
  }

  /** Socket creado en la posición indicada (0 = el primero). */
  function socket(posicion = 0): WebSocketFalso {
    return WebSocketFalso.instancias[posicion];
  }

  it('abrir() crea un único WebSocket con la URL del stream y pasa a conectado en onopen', () => {
    abrirConConfig();

    expect(WebSocketFalso.instancias.length).toBe(1);
    expect(socket().url).toBe('ws://localhost:8000/ws/stream');
    expect(servicio.conexion()).toBe('conectando');

    socket().abrir();
    expect(servicio.conexion()).toBe('conectado');
  });

  it('abrir() repetido no crea otro WebSocket', () => {
    abrirConConfig();
    servicio.abrir();
    servicio.abrir();

    expect(WebSocketFalso.instancias.length).toBe(1);
  });

  it('decodifica los 5 tipos de mensaje y los emite en mensajes$', () => {
    const recibidos: MensajeStream[] = [];
    servicio.mensajes$.subscribe((m) => recibidos.push(m));
    abrirConConfig();

    for (const texto of [ESTADO, DISPOSITIVO, PRUEBA_INICIADA, MUESTRA, PRUEBA_TERMINADA]) {
      socket().recibir(texto);
    }

    expect(recibidos.map((m) => m.tipo)).toEqual([
      'estado',
      'dispositivo',
      'prueba_iniciada',
      'muestra',
      'prueba_terminada',
    ]);
  });

  it('texto no JSON y tipo desconocido no se emiten ni lanzan error', () => {
    const recibidos: MensajeStream[] = [];
    servicio.mensajes$.subscribe((m) => recibidos.push(m));
    abrirConConfig();

    expect(() => socket().recibir('hola')).not.toThrow();
    expect(() => socket().recibir('{"tipo":"otro"}')).not.toThrow();
    expect(recibidos).toEqual([]);
  });

  it('un estado con contrato 2.0 marca incompatible y no se emite', () => {
    const recibidos: MensajeStream[] = [];
    servicio.mensajes$.subscribe((m) => recibidos.push(m));
    abrirConConfig();

    socket().recibir(ESTADO.replace('"contrato":"1.0"', '"contrato":"2.0"'));

    expect(servicio.incompatible()).toBe(true);
    expect(recibidos).toEqual([]);
  });

  it('un estado con contrato 1.0 deja incompatible en falso', () => {
    abrirConConfig();

    socket().recibir(ESTADO);

    expect(servicio.incompatible()).toBe(false);
  });

  it('tras un cierre del servidor reintenta a los 2000 ms y repite tras un segundo cierre', async () => {
    abrirConConfig();
    socket().abrir();

    socket().cerrarDesdeServidor();
    expect(servicio.conexion()).toBe('desconectado');

    await vi.advanceTimersByTimeAsync(1999);
    expect(WebSocketFalso.instancias.length).toBe(1);

    await vi.advanceTimersByTimeAsync(1);
    expect(WebSocketFalso.instancias.length).toBe(2);
    expect(servicio.conexion()).toBe('conectando');

    socket(1).cerrarDesdeServidor();
    await vi.advanceTimersByTimeAsync(2000);
    expect(WebSocketFalso.instancias.length).toBe(3);
  });

  it('cerrar() cancela el reintento pendiente y cierra el socket', async () => {
    abrirConConfig();
    socket().abrir();
    socket().cerrarDesdeServidor();

    servicio.cerrar();
    await vi.advanceTimersByTimeAsync(10000);

    expect(WebSocketFalso.instancias.length).toBe(1);
    expect(servicio.conexion()).toBe('desconectado');
  });

  it('cerrar() con el socket abierto lo cierra', () => {
    abrirConConfig();
    socket().abrir();

    servicio.cerrar();

    expect(socket().readyState).toBe(3);
    expect(servicio.conexion()).toBe('desconectado');
  });

  it('si la fábrica lanza al crear el socket queda desconectado y reintenta a los 2000 ms', async () => {
    let intentos = 0;
    fabrica = (url: string) => {
      intentos++;
      if (intentos === 1) {
        throw new Error('sin red');
      }
      return new WebSocketFalso(url) as unknown as WebSocket;
    };
    abrirConConfig();

    expect(servicio.conexion()).toBe('desconectado');

    await vi.advanceTimersByTimeAsync(2000);
    expect(intentos).toBe(2);
    expect(servicio.conexion()).toBe('conectando');
    servicio.cerrar();
  });
});
