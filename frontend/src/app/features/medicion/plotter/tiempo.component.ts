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
import { crearPlanificador, dibujarSerieTiempo, prepararLienzo } from './dibujo';
import { rangoVertical, segmentar } from './series';

/**
 * Serie temporal de una coordenada del COP (x = ML o y = AP), de 0 a la duración de la prueba
 * (RF-27). Solo dibuja los valores que recibe.
 */
@Component({
  selector: 'app-tiempo',
  template: '<canvas #lienzo class="lienzo" role="img" aria-label="Serie temporal del centro de presión"></canvas>',
  styleUrl: './plotter.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class TiempoComponent {
  /** Muestras de la prueba (solo lectura). */
  readonly datos = input<readonly MsgMuestra[]>([]);
  /** Versión del buffer: cambia con cada muestra y dispara un redibujado. */
  readonly version = input(0);
  /** Duración de la prueba en segundos; el eje de tiempo va de 0 a este valor. */
  readonly duracionS = input(0);
  /** Coordenada a representar: `x` = ML, `y` = AP. */
  readonly eje = input<'x' | 'y'>('x');

  private readonly lienzo = viewChild.required<ElementRef<HTMLCanvasElement>>('lienzo');
  private readonly planificador = crearPlanificador(() => this.redibujar());

  constructor() {
    effect(() => {
      this.datos();
      this.version();
      this.duracionS();
      this.eje();
      this.planificador.programar();
    });
    inject(DestroyRef).onDestroy(() => this.planificador.cancelar());
  }

  /** Dibuja la serie del eje elegido. Sin contexto 2D no hace nada. */
  private redibujar(): void {
    const preparado = prepararLienzo(this.lienzo().nativeElement);
    if (preparado === null) {
      return;
    }
    const datos = this.datos();
    const valor = this.eje() === 'x'
      ? (m: MsgMuestra): number | null => m.cop_x_mm
      : (m: MsgMuestra): number | null => m.cop_y_mm;
    const tramos = segmentar(datos);
    const valores: number[] = [];
    for (const tramo of tramos) {
      for (const muestra of tramo) {
        const v = valor(muestra);
        if (v !== null) {
          valores.push(v);
        }
      }
    }
    const tMax = Math.max(this.duracionS(), datos.at(-1)?.t_s ?? 0);
    const titulo = this.eje() === 'x' ? 'COP en ML (x)' : 'COP en AP (y)';
    dibujarSerieTiempo(
      preparado.ctx,
      preparado.ancho,
      preparado.alto,
      tramos,
      tMax,
      rangoVertical(valores),
      titulo,
      'mm',
      valor,
    );
  }
}
