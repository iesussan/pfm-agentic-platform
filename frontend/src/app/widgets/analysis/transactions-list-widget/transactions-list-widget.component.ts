/**
 * <app-transactions-list> — listado simple de transacciones categorizadas.
 *
 * Filtro opcional por categoria_l1 vía dropdown nativo (mobile-friendly).
 * Sin sorting/búsqueda en v0.1.0 — diferido a v0.2.0.
 */

import {
  ChangeDetectionStrategy,
  Component,
  computed,
  input,
  signal,
} from '@angular/core';
import { DatePipe } from '@angular/common';
import { CategoriaL1, Transaction } from '../../../services/model/analysis.model';

@Component({
  selector: 'app-transactions-list',
  standalone: true,
  imports: [DatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section
      class="bg-white rounded-xl shadow-sm p-4 sm:p-6"
      aria-labelledby="tx-list-title"
    >
      <header class="flex items-center justify-between gap-3 mb-4">
        <div>
          <h2 id="tx-list-title" class="text-base font-semibold text-slate-900">
            Transacciones
          </h2>
          <p class="text-xs text-slate-500 mt-0.5">
            {{ filteredTx().length }} de {{ transactions().length }}
          </p>
        </div>
        <select
          class="rounded-lg border border-slate-200 text-sm py-1.5 px-3 bg-white"
          aria-label="Filtrar por categoría"
          (change)="onFilterChange($event)"
        >
          <option value="">Todas las categorías</option>
          @for (cat of availableCategories(); track cat) {
            <option [value]="cat" [selected]="filter() === cat">{{ cat }}</option>
          }
        </select>
      </header>

      @if (filteredTx().length === 0) {
        <p class="text-sm text-slate-500 py-8 text-center">
          No hay transacciones que mostrar.
        </p>
      } @else {
        <ul role="list" class="divide-y divide-slate-100">
          @for (tx of filteredTx(); track txKey(tx)) {
            <li class="py-3 flex items-start justify-between gap-3">
              <div class="min-w-0 flex-1">
                <p class="text-sm font-medium text-slate-900 truncate">
                  {{ tx.merchant_normalized }}
                </p>
                <p class="text-xs text-slate-500 mt-0.5 truncate">
                  {{ tx.categoria_l1 }} · {{ tx.categoria_l2 }}
                  @if (tx.city) { · {{ tx.city }} }
                </p>
                <p class="text-[11px] text-slate-400 mt-0.5">
                  {{ tx.fecha_consumo | date: 'dd MMM yyyy' }}
                </p>
              </div>
              <div class="text-right shrink-0">
                <p
                  class="text-sm font-semibold"
                  [class.text-emerald-600]="tx.tipo_operacion === 'PAGO'"
                  [class.text-slate-900]="tx.tipo_operacion !== 'PAGO'"
                >
                  {{ formatAmount(tx) }}
                </p>
                <p class="text-[10px] uppercase tracking-wide text-slate-400 mt-0.5">
                  {{ tx.tipo_operacion }}
                </p>
              </div>
            </li>
          }
        </ul>
      }
    </section>
  `,
})
export class TransactionsListWidgetComponent {
  readonly transactions = input.required<Transaction[]>();

  protected filter = signal<CategoriaL1 | ''>('');

  protected availableCategories = computed<CategoriaL1[]>(() => {
    const set = new Set<CategoriaL1>();
    for (const tx of this.transactions()) set.add(tx.categoria_l1);
    return [...set].sort();
  });

  protected filteredTx = computed(() => {
    const f = this.filter();
    if (!f) return this.transactions();
    return this.transactions().filter((tx) => tx.categoria_l1 === f);
  });

  protected onFilterChange(event: Event): void {
    const value = (event.target as HTMLSelectElement).value as CategoriaL1 | '';
    this.filter.set(value);
  }

  protected txKey(tx: Transaction): string {
    return `${tx.fecha_consumo}-${tx.descripcion}-${tx.monto}-${tx.currency}`;
  }

  protected formatAmount(tx: Transaction): string {
    const symbol = tx.currency === 'PEN' ? 'S/' : '$';
    return `${symbol} ${tx.monto}`;
  }
}
