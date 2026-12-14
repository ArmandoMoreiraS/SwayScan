import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, catchError, map, of, shareReplay } from 'rxjs';
import { environment } from '../../../environments/environment';

/**
 * Configuración del frontend en tiempo de ejecución. La URL del backend se lee de
 * `/config.json` (generado en el contenedor) y, si no está disponible, se usa `environment.apiUrl`.
 * Se cachea para no pedir `config.json` en cada consulta.
 */
@Injectable({ providedIn: 'root' })
export class ConfigService {
  private readonly http = inject(HttpClient);

  /** URL base del backend (sin barra final garantizada por quien la usa). */
  readonly apiUrl$: Observable<string> = this.http.get<{ apiUrl: string }>('/config.json').pipe(
    map((config) => config.apiUrl),
    catchError(() => of(environment.apiUrl)),
    shareReplay(1),
  );
}
