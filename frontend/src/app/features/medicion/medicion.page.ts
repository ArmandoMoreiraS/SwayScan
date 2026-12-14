import { ChangeDetectionStrategy, Component, OnDestroy, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { StreamService } from '../../core/services/stream.service';
import { MedicionStore } from './medicion.store';
import { TrayectoriaComponent } from './plotter/trayectoria.component';
import { TiempoComponent } from './plotter/tiempo.component';

/** Condiciones de la prueba (RF-21, texto de la constitución). */
const CONDICIONES = [
  { valor: 1, texto: 'Ojos abiertos / superficie rígida' },
  { valor: 2, texto: 'Ojos cerrados / superficie rígida' },
  { valor: 3, texto: 'Ojos abiertos / superficie blanda (espuma)' },
  { valor: 4, texto: 'Ojos cerrados / superficie blanda (espuma)' },
];

/** Duración inicial del formulario (s); solo comodidad de la interfaz (D-011). */
const DURACION_INICIAL_S = '30';

/**
 * Pantalla de medición (RF-18..RF-34): estado del dispositivo, controles y gráficas del COP.
 * Abre el stream al crearse y lo cierra al destruirse. No calcula nada: presenta lo que recibe.
 */
@Component({
  selector: 'app-medicion-page',
  imports: [DatePipe, TrayectoriaComponent, TiempoComponent],
  providers: [MedicionStore],
  templateUrl: './medicion.page.html',
  styleUrl: './medicion.page.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class MedicionPage implements OnDestroy {
  protected readonly store = inject(MedicionStore);
  private readonly stream = inject(StreamService);

  protected readonly condiciones = CONDICIONES;
  protected readonly celdas = ['C1', 'C2', 'C3', 'C4'];
  /** Condición elegida en el selector. */
  protected readonly condicion = signal(1);
  /** Duración escrita en el campo, tal cual (se valida al iniciar). */
  protected readonly duracionTexto = signal(DURACION_INICIAL_S);
  /** Vista de la trayectoria: plataforma completa o ajustada. */
  protected readonly vista = signal<'completa' | 'ajustada'>('completa');

  constructor() {
    this.stream.abrir();
  }

  ngOnDestroy(): void {
    this.stream.cerrar();
  }

  protected tarar(): void {
    this.store.tarar();
  }

  protected iniciar(): void {
    this.store.iniciar(this.condicion(), Number(this.duracionTexto()));
  }

  protected detener(): void {
    this.store.detener();
  }

  protected alCambiarCondicion(valor: string): void {
    this.condicion.set(Number(valor));
  }

  protected alCambiarDuracion(valor: string): void {
    this.duracionTexto.set(valor);
  }

  protected alCambiarVista(valor: string): void {
    this.vista.set(valor === 'ajustada' ? 'ajustada' : 'completa');
  }
}
