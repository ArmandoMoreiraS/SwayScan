import { Injectable, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { EMPTY, Subject, catchError, concatMap, merge, timer } from 'rxjs';
import { CalibracionVigenteRest, CeroRest, ErrorLegible, EstadoRest } from '../../core/models/rest';
import {
  MensajeStream,
  MsgMuestra,
  MsgPruebaTerminada,
  Origen,
  PruebaEnCurso,
} from '../../core/models/stream';
import { ControlService } from '../../core/services/control.service';
import { StreamService } from '../../core/services/stream.service';
import { traducirError } from '../../core/services/errores';
import { BufferMuestras } from './plotter/series';

/** Intervalo de consulta de `GET /estado` (RF-18, ms). */
const INTERVALO_ESTADO_MS = 2000;

/** Estado del botón Tarar: en espera, en curso o terminado. */
export type EstadoTara = 'idle' | 'enCurso' | 'ok';

/** Operación REST en curso; mientras haya una, los controles quedan deshabilitados. */
export type OperacionEnCurso = 'tarar' | 'iniciar' | 'detener';

/**
 * Estado de la pantalla de medición. Vive mientras vive la página (no es `root`).
 * Presenta lo que llega del backend: no calcula COP, peso ni si se puede medir (eso lo responde el backend con sus 409).
 */
@Injectable()
export class MedicionStore {
  private readonly control = inject(ControlService);
  private readonly stream = inject(StreamService);

  /** Último `GET /estado` recibido; `null` hasta la primera respuesta. */
  readonly estadoRest = signal<EstadoRest | null>(null);
  /** Error de red al consultar `/estado` (se muestra "Backend no alcanzable"). */
  readonly errorRed = signal<ErrorLegible | null>(null);
  /** Prueba en curso según el stream (`null` si no hay). */
  readonly prueba = signal<PruebaEnCurso | null>(null);
  /** Resumen de la última prueba terminada; el buffer de datos se conserva. */
  readonly terminada = signal<MsgPruebaTerminada | null>(null);
  /** Origen de la última prueba anunciada (para "DATOS SIMULADOS"). */
  readonly origenPrueba = signal<Origen | null>(null);
  /** Duración de la última prueba anunciada (s); el eje de tiempo de las gráficas va de 0 a este valor. */
  readonly duracionPrueba = signal(0);
  /** Última muestra recibida de la prueba actual. */
  readonly ultimaMuestra = signal<MsgMuestra | null>(null);
  /** Muestras de la prueba (capacidad fija, RF-30). */
  readonly buffer = new BufferMuestras();
  /** Se incrementa con cada cambio del buffer; las gráficas se redibujan al verlo cambiar. */
  readonly version = signal(0);
  /** Estado de la conexión con el stream. */
  readonly conexion = this.stream.conexion;
  /** `true` si el backend anuncia otra versión mayor del contrato del stream. */
  readonly incompatible = this.stream.incompatible;
  /** Estado del botón Tarar. */
  readonly tara = signal<EstadoTara>('idle');
  /** Operación REST en curso, si la hay. */
  readonly operacion = signal<OperacionEnCurso | null>(null);
  /** Advertencias devueltas por `detener`. */
  readonly advertencias = signal<string[]>([]);
  /** Error legible de la última acción. */
  readonly error = signal<ErrorLegible | null>(null);

  /** Hay dispositivo conectado según el último `GET /estado`. */
  readonly conectado = computed(() => this.estadoRest()?.dispositivo.conectado === true);
  /** Hay una prueba activa según el último `GET /estado`. */
  readonly hayPrueba = computed(() => (this.estadoRest()?.prueba_activa ?? null) !== null);
  /** Tarar habilitado: dispositivo conectado, sin prueba y sin otra operación. */
  readonly puedeTarar = computed(() => this.conectado() && !this.hayPrueba() && this.operacion() === null);
  /** Iniciar habilitado en las mismas condiciones que Tarar. */
  readonly puedeIniciar = computed(() => this.puedeTarar());
  /** Detener habilitado si hay prueba activa y no hay otra operación. */
  readonly puedeDetener = computed(() => this.hayPrueba() && this.operacion() === null);
  /** Hay datos simulados (dispositivo o prueba con origen `simulado`). */
  readonly datosSimulados = computed(
    () => this.estadoRest()?.dispositivo.origen === 'simulado' || this.origenPrueba() === 'simulado',
  );
  /** Calibración vigente del origen del dispositivo (real o simulado). */
  readonly calibracionVigente = computed<CalibracionVigenteRest | null>(() => {
    const estado = this.estadoRest();
    const origen = estado?.dispositivo.origen;
    if (!estado || !origen) {
      return null;
    }
    const vigente = estado.calibracion.vigente;
    return (origen === 'simulado' ? vigente?.simulado : vigente?.real) ?? null;
  });
  /** Cero vigente del origen del dispositivo (real o simulado). */
  readonly ceroVigente = computed<CeroRest | null>(() => {
    const estado = this.estadoRest();
    const origen = estado?.dispositivo.origen;
    if (!estado || !origen || !estado.cero) {
      return null;
    }
    return (origen === 'simulado' ? estado.cero.simulado : estado.cero.real) ?? null;
  });
  /** Peso de la última muestra con 3 decimales, o "—" si no hay peso. */
  readonly pesoTexto = computed(() => {
    const peso = this.ultimaMuestra()?.peso_kg;
    return peso === null || peso === undefined ? '—' : `${peso.toFixed(3)} kg`;
  });
  /** Motivo por el que no se muestra COP en la última muestra (RF-29), o `null`. */
  readonly motivoCop = computed<string | null>(() => {
    const muestra = this.ultimaMuestra();
    if (muestra === null) {
      return null;
    }
    if (muestra.cop_estado === 'carga_insuficiente') {
      return 'carga insuficiente (< 2 kg)';
    }
    if (muestra.cop_estado === 'sin_calibracion') {
      return 'prueba sin calibración: no se muestra COP';
    }
    return null;
  });
  private readonly refresco$ = new Subject<void>();

  constructor() {
    // Consulta `/estado` cada 2 s y cada vez que se pide. concatMap evita cancelar peticiones en vuelo.
    merge(timer(0, INTERVALO_ESTADO_MS), this.refresco$)
      .pipe(
        concatMap(() =>
          this.control.estado().pipe(
            catchError((error: unknown) => {
              this.errorRed.set(traducirError(error));
              return EMPTY;
            }),
          ),
        ),
        takeUntilDestroyed(),
      )
      .subscribe((estado) => {
        this.estadoRest.set(estado);
        this.errorRed.set(null);
      });

    this.stream.mensajes$
      .pipe(takeUntilDestroyed())
      .subscribe((mensaje) => this.procesar(mensaje));
  }

  /** Tarar: `POST /dispositivo/tarar`. */
  tarar(): void {
    this.iniciarOperacion('tarar');
    this.tara.set('enCurso');
    this.control.tarar().subscribe({
      next: () => {
        this.tara.set('ok');
        this.terminarOperacion();
      },
      error: (error: unknown) => {
        this.tara.set('idle');
        this.fallarOperacion(error);
      },
    });
  }

  /**
   * Iniciar: valida la duración antes de llamar (no hace la petición si no es > 0) y luego
   * `POST /pruebas`. El buffer se limpia cuando llega `prueba_iniciada` por el stream.
   */
  iniciar(condicion: number, duracionS: number): void {
    if (!Number.isFinite(duracionS) || duracionS <= 0) {
      this.error.set({
        mensaje: 'Duración no válida',
        indicacion: 'Indique una duración en segundos mayor que 0',
        codigo: null,
      });
      return;
    }
    this.iniciarOperacion('iniciar');
    this.control.iniciar(condicion, duracionS).subscribe({
      next: () => this.terminarOperacion(),
      error: (error: unknown) => this.fallarOperacion(error),
    });
  }

  /** Detener la prueba activa (la del último `GET /estado` o la del stream). */
  detener(): void {
    const id = this.estadoRest()?.prueba_activa?.id ?? this.prueba()?.prueba_id;
    if (id === undefined) {
      this.error.set({ mensaje: 'No hay prueba en curso', indicacion: null, codigo: null });
      return;
    }
    this.iniciarOperacion('detener');
    this.advertencias.set([]);
    this.control.detener(id).subscribe({
      next: (respuesta) => {
        this.advertencias.set(respuesta.advertencias);
        this.terminarOperacion();
      },
      error: (error: unknown) => this.fallarOperacion(error),
    });
  }

  /** Pide un `GET /estado` ahora. */
  refrescar(): void {
    this.refresco$.next();
  }

  /** Aplica un mensaje del stream. */
  private procesar(mensaje: MensajeStream): void {
    switch (mensaje.tipo) {
      case 'estado':
        if (mensaje.prueba === null) {
          this.prueba.set(null);
        } else {
          this.anunciarPrueba(mensaje.prueba);
        }
        this.refrescar();
        break;
      case 'dispositivo':
        this.refrescar();
        break;
      case 'prueba_iniciada':
        this.limpiarBuffer();
        this.anunciarPrueba(mensaje);
        this.terminada.set(null);
        this.refrescar();
        break;
      case 'muestra':
        this.procesarMuestra(mensaje);
        break;
      case 'prueba_terminada':
        this.terminada.set(mensaje);
        this.prueba.set(null);
        this.refrescar();
        break;
    }
  }

  /** Fija la prueba anunciada; si cambia de prueba, limpia el buffer. */
  private anunciarPrueba(prueba: PruebaEnCurso): void {
    if (this.prueba()?.prueba_id !== prueba.prueba_id) {
      this.limpiarBuffer();
    }
    this.prueba.set(prueba);
    this.origenPrueba.set(prueba.origen);
    this.duracionPrueba.set(prueba.duracion_s);
  }

  /** Agrega una muestra de la prueba actual. Con contrato incompatible no se procesan. */
  private procesarMuestra(muestra: MsgMuestra): void {
    if (this.incompatible() || this.prueba()?.prueba_id !== muestra.prueba_id) {
      return;
    }
    this.buffer.push(muestra);
    this.ultimaMuestra.set(muestra);
    this.version.update((v) => v + 1);
  }

  private limpiarBuffer(): void {
    this.buffer.limpiar();
    this.ultimaMuestra.set(null);
    this.version.update((v) => v + 1);
  }

  private iniciarOperacion(operacion: OperacionEnCurso): void {
    this.error.set(null);
    this.operacion.set(operacion);
  }

  private terminarOperacion(): void {
    this.operacion.set(null);
    this.refrescar();
  }

  private fallarOperacion(error: unknown): void {
    this.error.set(traducirError(error));
    this.operacion.set(null);
    this.refrescar();
  }
}
