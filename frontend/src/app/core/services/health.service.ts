import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, catchError, map, of, switchMap, timeout } from 'rxjs';
import { ConfigService } from './config.service';

/** Estado de una base de datos según el backend (contrato REST v1 de salud). */
export type EstadoBd = 'disponible' | 'no_disponible';

/** Respuesta de `GET /health` del backend. */
export interface Salud {
  estado: 'ok' | 'degradado';
  postgres: EstadoBd;
  mongo: EstadoBd;
}

/** Resultado de consultar el backend: alcanzable (con salud) o no alcanzable. */
export type EstadoBackend = { alcanzable: true; salud: Salud } | { alcanzable: false };

/** Tiempo máximo de espera de `/health` antes de dar el backend por no alcanzable. */
const TIMEOUT_SALUD_MS = 5000;

/**
 * Consulta el estado del backend. Nunca propaga errores: si el backend no responde
 * devuelve `{ alcanzable: false }`.
 */
@Injectable({ providedIn: 'root' })
export class HealthService {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ConfigService);

  /** Pide `/health` al backend y devuelve su estado. */
  consultar(): Observable<EstadoBackend> {
    return this.config.apiUrl$.pipe(
      switchMap((apiUrl) =>
        this.http.get<Salud>(`${apiUrl}/health`).pipe(
          timeout(TIMEOUT_SALUD_MS),
          map((salud): EstadoBackend => ({ alcanzable: true, salud })),
          catchError(() => of<EstadoBackend>({ alcanzable: false })),
        ),
      ),
    );
  }
}
