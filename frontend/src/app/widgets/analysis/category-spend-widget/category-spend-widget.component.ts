/**
 * <app-category-spend-widget> — combina chart + lista textual.
 *
 * Layout responsive: en desktop chart a la izquierda, lista a la derecha.
 * En mobile el chart va arriba y la lista debajo.
 *
 * Toggle de moneda PEN/USD via segmented control.
 */

import {
  ChangeDetectionStrategy,
  Component,
  computed,
  input,
  signal,
} from '@angular/core';
import { CategorySpendChartComponent } from './category-spend-chart.component';
import { CategorySpendListComponent } from './category-spend-list.component';
import { AnalysisSummary, Currency } from '../../../services/model/analysis.model';

@Component({
  selector: 'app-category-spend-widget',
  standalone: true,
  imports: [CategorySpendChartComponent, CategorySpendListComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section
      class="bg-white rounded-xl shadow-sm p-4 sm:p-6"
      aria-labelledby="category-spend-title"
    >
      <header class="flex items-center justify-between gap-3 mb-4">
        <div>
          <h2 id="category-spend-title" class="text-base font-semibold text-slate-900">
            Gasto por categoría
          </h2>
          <p class="text-xs text-slate-500 mt-0.5">
            Total {{ totalLabel() }} en {{ currency() }} ·
            {{ summary().total_transactions }} transacciones
          </p>
        </div>
        @if (hasBothCurrencies()) {
          <div class="inline-flex bg-slate-100 rounded-lg p-0.5" role="tablist">
            <button
              type="button"
              role="tab"
              [attr.aria-selected]="currency() === 'PEN'"
              class="px-3 py-1 rounded-md text-xs font-medium transition"
              [class.bg-white]="currency() === 'PEN'"
              [class.shadow-sm]="currency() === 'PEN'"
              [class.text-slate-900]="currency() === 'PEN'"
              [class.text-slate-500]="currency() !== 'PEN'"
              (click)="setCurrency('PEN')"
            >
              S/
            </button>
            <button
              type="button"
              role="tab"
              [attr.aria-selected]="currency() === 'USD'"
              class="px-3 py-1 rounded-md text-xs font-medium transition"
              [class.bg-white]="currency() === 'USD'"
              [class.shadow-sm]="currency() === 'USD'"
              [class.text-slate-900]="currency() === 'USD'"
              [class.text-slate-500]="currency() !== 'USD'"
              (click)="setCurrency('USD')"
            >
              $
            </button>
          </div>
        }
      </header>

      <div class="grid sm:grid-cols-2 gap-4 items-start">
        <app-category-spend-chart
          [data]="summary().by_category_l1"
          [currency]="currency()"
        />
        <app-category-spend-list
          [data]="summary().by_category_l1"
          [currency]="currency()"
        />
      </div>
    </section>
  `,
})
export class CategorySpendWidgetComponent {
  readonly summary = input.required<AnalysisSummary>();

  private readonly userCurrency = signal<Currency | null>(null);

  protected hasBothCurrencies = computed(() => {
    return (
      Number.parseFloat(this.summary().total_consumo_soles) > 0 &&
      Number.parseFloat(this.summary().total_consumo_usd) > 0
    );
  });

  protected currency = computed<Currency>(() => {
    const user = this.userCurrency();
    if (user) return user;
    const pen = Number.parseFloat(this.summary().total_consumo_soles);
    return pen > 0 ? 'PEN' : 'USD';
  });

  protected totalLabel = computed(() => {
    return this.currency() === 'PEN'
      ? `S/ ${this.summary().total_consumo_soles}`
      : `$ ${this.summary().total_consumo_usd}`;
  });

  protected setCurrency(c: Currency): void {
    this.userCurrency.set(c);
  }
}
