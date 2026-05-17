/**
 * <app-category-spend-list> — lista textual de gasto por categoría.
 *
 * Cumple D10 (lista textual obligatoria) + a11y: el chart NO es la única
 * fuente de información. Esta lista es semánticamente significativa para
 * screen readers y mobile.
 */

import {
  ChangeDetectionStrategy,
  Component,
  computed,
  input,
} from '@angular/core';
import { CategorySpend, Currency } from '../../../services/model/analysis.model';

@Component({
  selector: 'app-category-spend-list',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (rows().length === 0) {
      <p class="text-xs text-slate-400">Sin datos en {{ currency() }}.</p>
    } @else {
      <ul role="list" class="divide-y divide-slate-100">
        @for (row of rows(); track row.categoria_l1) {
          <li class="py-2.5 flex items-center justify-between gap-3">
            <div class="min-w-0 flex-1">
              <p class="text-sm font-medium text-slate-900 truncate">
                {{ row.categoria_l1 }}
              </p>
              <p class="text-xs text-slate-500 mt-0.5">
                {{ row.n_transactions }}
                {{ row.n_transactions === 1 ? 'transacción' : 'transacciones' }}
              </p>
            </div>
            <div class="text-right shrink-0">
              <p class="text-sm font-semibold text-slate-900">
                {{ formatAmount(row) }}
              </p>
              <p class="text-xs text-slate-500 mt-0.5">{{ row.percentage }}%</p>
            </div>
          </li>
        }
      </ul>
    }
  `,
})
export class CategorySpendListComponent {
  readonly data = input.required<CategorySpend[]>();
  readonly currency = input.required<Currency>();

  protected rows = computed(() => {
    return this.data()
      .filter((c) => {
        const value =
          this.currency() === 'PEN'
            ? Number.parseFloat(c.total_soles)
            : Number.parseFloat(c.total_usd);
        return value > 0;
      });
  });

  protected formatAmount(row: CategorySpend): string {
    const amount =
      this.currency() === 'PEN' ? row.total_soles : row.total_usd;
    const symbol = this.currency() === 'PEN' ? 'S/' : '$';
    return `${symbol} ${amount}`;
  }
}
