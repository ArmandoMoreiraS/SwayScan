import { Injectable, OnDestroy } from '@angular/core';
import { Observable, Subject } from 'rxjs';
import { environment } from '../../../environments/environment';

/** Muestra del ESP32 (contrato con el backend). TODO(spec): ajustar al esquema final. */
export interface Muestra {
  tiempo_ms: number;
  celdas: [number, number, number, number];
  total_kg: number;
}

@Injectable({ providedIn: 'root' })
export class RealtimeService implements OnDestroy {
  private socket?: WebSocket;
  private readonly muestrasSubject = new Subject<Muestra>();

  /** Flujo de muestras en tiempo real. */
  readonly muestras$: Observable<Muestra> = this.muestrasSubject.asObservable();

  connect(url: string = environment.wsUrl): void {
    if (this.socket && this.socket.readyState <= WebSocket.OPEN) return;
    this.socket = new WebSocket(url);
    this.socket.onmessage = (ev) => {
      try {
        this.muestrasSubject.next(JSON.parse(ev.data) as Muestra);
      } catch {
        // mensaje no JSON: ignorar
      }
    };
    // TODO(spec): reconexión, manejo de errores y estado de conexión.
  }

  disconnect(): void {
    this.socket?.close();
    this.socket = undefined;
  }

  ngOnDestroy(): void {
    this.disconnect();
    this.muestrasSubject.complete();
  }
}
