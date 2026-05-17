/**
 * <app-category-spend-chart> — wrapper Angular sobre NGX Charts pie chart.
 *
 * Confinado al feature analisis-pdf-bcp-visa (D3). Tailwind controla
 * el contenedor; NGX Charts el SVG interno.
 *
 * Accessibility: el chart NO es la única fuente de info — el componente
 * sibling CategorySpendListComponent presenta la misma data en tabla.
 */

import {
  ChangeDetectionStrategy,
  Component,
  computed,
  input,
} from '@angular/core';
import { Color, LegendPosition, NgxChartsModule, ScaleType } from '@swimlane/ngx-charts';
import { CategorySpend, Currency } from '../../../services/model/analysis.model';

interface ChartDatum {
  name: string;
  value: number;
}

const CATEGORY_PALETTE: Record<string, string> = {
  'Alimentación': '#0ea5e9',
  'Restaurantes': '#f97316',
  'Salud': '#ef4444',
  'Bienestar': '#10b981',
  'Transporte': '#3b82f6',
  'Suscripciones': '#a855f7',
  'Viajes': '#f59e0b',
  'Hogar y servicios': '#14b8a6',
  'Compras': '#ec4899',
  'Entretenimiento': '#8b5cf6',
  'Educación': '#22c55e',
  'Cargos bancarios': '#64748b',
  'Otros': '#94a3b8',
};

@Component({
  selector: 'app-category-spend-chart',
  standalone: true,
  imports: [NgxChartsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (chartData().length === 0) {
      <p class="text-sm text-slate-500 py-8 text-center">
        No hay consumo registrado en {{ currency() }}.
      </p>
    } @else {
      <div class="h-72" aria-hidden="true">
        <ngx-charts-pie-chart
          [view]="[viewWidth, 280]"
          [results]="chartData()"
          [scheme]="schemeConfig()"
          [doughnut]="true"
          [labels]="false"
          [legend]="true"
          [legendPosition]="legendPosition"
        />
      </div>
    }
  `,
})
export class CategorySpendChartComponent {
  readonly data = input.required<CategorySpend[]>();
  readonly currency = input.required<Currency>();

  protected readonly viewWidth = 360;
  protected readonly legendPosition = LegendPosition.Below;

  protected chartData = computed<ChartDatum[]>(() => {
    return this.data()
      .map((c) => {
        const value =
          this.currency() === 'PEN'
            ? Number.parseFloat(c.total_soles)
            : Number.parseFloat(c.total_usd);
        return { name: c.categoria_l1, value };
      })
      .filter((d) => d.value > 0);
  });

  protected schemeConfig = computed<Color>(() => ({
    name: 'miluca-categorias',
    selectable: true,
    group: ScaleType.Ordinal,
    domain: this.chartData().map(
      (d) => CATEGORY_PALETTE[d.name] ?? CATEGORY_PALETTE['Otros'],
    ),
  }));
}
