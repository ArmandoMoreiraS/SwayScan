import { Component, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterOutlet } from '@angular/router';
import { switchMap, timer } from 'rxjs';
import { EstadoBackend, HealthService } from './core/services/health.service';

/** Intervalo de refresco del estado del backend (ms). */
const INTERVALO_SALUD_MS = 5000;

@Component({
  selector: 'app-root',
  imports: [RouterOutlet],
  templateUrl: './app.html',
  styleUrl: './app.scss'
})
export class App {
  private readonly health = inject(HealthService);

  /** Último estado conocido del backend; `null` mientras se consulta por primera vez. */
  protected readonly estadoBackend = signal<EstadoBackend | null>(null);

  constructor() {
    timer(0, INTERVALO_SALUD_MS)
      .pipe(
        switchMap(() => this.health.consultar()),
        takeUntilDestroyed()
      )
      .subscribe((estado) => this.estadoBackend.set(estado));
  }
}
