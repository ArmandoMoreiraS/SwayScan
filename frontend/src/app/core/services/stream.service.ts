import { Injectable, InjectionToken, OnDestroy, inject, signal } from '@angular/core';
import { Observable, Subject, take } from 'rxjs';
import { MensajeStream, contratoCompatible, decodificarMensaje } from '../models/stream';
import { ConfigService } from './config.service';

/** Estado de la conexión con el stream del backend. */
export type EstadoConexion = 'conectando' | 'conectado' | 'desconectado';

/** Espera fija entre un cierre y el siguiente intento de conexión (ms). */
const ESPERA_RECONEXION_MS = 2000;

/**
 * Fábrica de WebSocket. Por defecto crea un `WebSocket` real; los tests inyectan una falsa.
 */
export const WEBSOCKET_FACTORY = new InjectionToken<(url: string) => WebSocket>('WEBSOCKET_FACTORY', {
  providedIn: 'root',
  factory: () => (url: string) => new WebSocket(url),
});

/** Convierte la URL HTTP del backend en la del stream (`ws://` o `wss://` + `/ws/stream`). */
export function urlStream(apiUrl: string): string {
  return apiUrl.replace(/\/+$/, '').replace(/^http/, 'ws') + '/ws/stream';
}

/**
 * Cliente del stream `/ws/stream` (contrato ws-stream 1.0). Solo recibe y reenvía los mensajes
 * decodificados: no calcula nada sobre los datos. Reintenta la conexión a los 2 s de cada cierre
 * mientras esté abierto por `abrir()`.
 */
@Injectable({ providedIn: 'root' })
export class StreamService implements OnDestroy {
  private readonly config = inject(ConfigService);
  private readonly fabrica = inject(WEBSOCKET_FACTORY);

  private readonly conexionSenal = signal<EstadoConexion>('desconectado');
  /** Estado de la conexión. */
  readonly conexion = this.conexionSenal.asReadonly();

  private readonly incompatibleSenal = signal(false);
  /** `true` si el backend anuncia un contrato de otra versión mayor. */
  readonly incompatible = this.incompatibleSenal.asReadonly();

  private readonly mensajesSubject = new Subject<MensajeStream>();
  /** Solo mensajes decodificados; los desconocidos no salen. */
  readonly mensajes$: Observable<MensajeStream> = this.mensajesSubject.asObservable();

  private socket?: WebSocket;
  private abierto = false;
  private temporizador?: ReturnType<typeof setTimeout>;
  private pidiendoUrl = false;

  /** Abre la conexión. Idempotente: si ya hay socket, intento pendiente o reintento programado, no hace nada. */
  abrir(): void {
    this.abierto = true;
    if (this.socket || this.pidiendoUrl || this.temporizador !== undefined) {
      return;
    }
    this.conectar();
  }

  /** Cierra la conexión y cancela el reintento pendiente. */
  cerrar(): void {
    this.abierto = false;
    clearTimeout(this.temporizador);
    this.temporizador = undefined;
    const socket = this.socket;
    this.socket = undefined;
    socket?.close();
    this.conexionSenal.set('desconectado');
  }

  ngOnDestroy(): void {
    this.cerrar();
    this.mensajesSubject.complete();
  }

  /** Pide la URL del backend y crea el socket. Un fallo al crearlo programa un reintento. */
  private conectar(): void {
    this.pidiendoUrl = true;
    this.config.apiUrl$.pipe(take(1)).subscribe((apiUrl) => {
      this.pidiendoUrl = false;
      if (!this.abierto) {
        return;
      }
      try {
        const socket = this.fabrica(urlStream(apiUrl));
        this.socket = socket;
        this.conexionSenal.set('conectando');
        socket.onopen = () => this.conexionSenal.set('conectado');
        socket.onmessage = (ev: MessageEvent) => this.procesar(ev.data);
        socket.onclose = () => this.alCerrar(socket);
        socket.onerror = () => this.alCerrar(socket);
      } catch {
        this.conexionSenal.set('desconectado');
        this.programarReconexion();
      }
    });
  }

  /** Decodifica un mensaje y lo emite; un `estado` de otra versión mayor marca incompatibilidad. */
  private procesar(texto: string): void {
    const mensaje = decodificarMensaje(texto);
    if (mensaje === null) {
      return;
    }
    if (mensaje.tipo === 'estado') {
      const compatible = contratoCompatible(mensaje.contrato);
      this.incompatibleSenal.set(!compatible);
      if (!compatible) {
        return;
      }
    }
    this.mensajesSubject.next(mensaje);
  }

  /** Un socket cerrado o con error pasa a desconectado y programa un único reintento. */
  private alCerrar(socket: WebSocket): void {
    if (this.socket !== socket) {
      return;
    }
    this.socket = undefined;
    this.conexionSenal.set('desconectado');
    this.programarReconexion();
  }

  private programarReconexion(): void {
    if (!this.abierto || this.temporizador !== undefined) {
      return;
    }
    this.temporizador = setTimeout(() => {
      this.temporizador = undefined;
      if (this.abierto) {
        this.conectar();
      }
    }, ESPERA_RECONEXION_MS);
  }
}
