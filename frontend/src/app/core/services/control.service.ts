import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, switchMap, take } from 'rxjs';
import { EstadoRest, PruebaRest, ResultadoTara } from '../models/rest';
import { ConfigService } from './config.service';

/**
 * Comandos de control del backend (REST v1.2): estado, tara, iniciar y detener.
 * No captura errores (los traduce quien llama con `traducirError`) y no decide si se puede medir.
 */
@Injectable({ providedIn: 'root' })
export class ControlService {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ConfigService);

  /** `GET {apiUrl}/estado`. */
  estado(): Observable<EstadoRest> {
    return this.config.apiUrl$.pipe(
      take(1),
      switchMap((url) => this.http.get<EstadoRest>(`${url}/estado`)),
    );
  }

  /** `POST {apiUrl}/dispositivo/tarar`, sin cuerpo. */
  tarar(): Observable<ResultadoTara> {
    return this.config.apiUrl$.pipe(
      take(1),
      switchMap((url) => this.http.post<ResultadoTara>(`${url}/dispositivo/tarar`, null)),
    );
  }

  /** `POST {apiUrl}/pruebas` con la condición (1–4) y la duración en segundos. */
  iniciar(condicion: number, duracionS: number): Observable<{ prueba: PruebaRest }> {
    return this.config.apiUrl$.pipe(
      take(1),
      switchMap((url) =>
        this.http.post<{ prueba: PruebaRest }>(`${url}/pruebas`, {
          condicion,
          duracion_s: duracionS,
        }),
      ),
    );
  }

  /** `POST {apiUrl}/pruebas/{id}/detener`, sin cuerpo. */
  detener(pruebaId: string): Observable<{ prueba: PruebaRest; advertencias: string[] }> {
    return this.config.apiUrl$.pipe(
      take(1),
      switchMap((url) =>
        this.http.post<{ prueba: PruebaRest; advertencias: string[] }>(
          `${url}/pruebas/${pruebaId}/detener`,
          null,
        ),
      ),
    );
  }
}
