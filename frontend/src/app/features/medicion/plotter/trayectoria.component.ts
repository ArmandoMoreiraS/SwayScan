import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  effect,
  inject,
  input,
  viewChild,
} from '@angular/core';
import { MsgMuestra } from '../../../core/models/stream';
import {
  ETIQUETAS_TRAYECTORIA,
  crearPlanificador,
  dibujarTrayectoria,
  prepararLienzo,
} from './dibujo';
import { segmentar, vistaAjustada, vistaCompleta } from './series';

/**
 * Trayectoria del COP en el plano X-Y (RF-26). Solo dibuja las muestras que recibe:
 * no calcula COP ni peso.
 */
@Component({
  selector: 'app-trayectoria',
  template: '<canvas #lienzo class="lienzo" role="img" aria-label="Trayectoria del centro de presión"></canvas>',
  styleUrl: './plotter.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class TrayectoriaComponent {
  /** Muestras de la prueba (solo lectura). */
  readonly datos = input<readonly MsgMuestra[]>([]);
  /** Versión del buffer: cambia con cada muestra y dispara un redibujado. */
  readonly version = input(0);
  /** Plataforma completa (±250 mm) o encuadre de la trayectoria. */
  readonly vista = input<'completa' | 'ajustada'>('completa');

  private readonly lienzo = viewChild.required<ElementRef<HTMLCanvasElement>>('lienzo');
  private readonly planificador = crearPlanificador(() => this.redibujar());

  constructor() {
    effect(() => {
      this.datos();
      this.version();
      this.vista();
      this.planificador.programar();
    });
    inject(DestroyRef).onDestroy(() => this.planificador.cancelar());
  }

  /** Dibuja el estado actual en el canvas. Sin contexto 2D no hace nada. */
  private redibujar(): void {
    const preparado = prepararLienzo(this.lienzo().nativeElement);
    if (preparado === null) {
      return;
    }
    const datos = this.datos();
    const vista = this.vista() === 'completa' ? vistaCompleta() : vistaAjustada(datos);
    dibujarTrayectoria(
      preparado.ctx,
      preparado.ancho,
      preparado.alto,
      vista,
      segmentar(datos),
      datos.at(-1) ?? null,
      ETIQUETAS_TRAYECTORIA,
    );
  }
}
