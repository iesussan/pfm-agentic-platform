/**
 * <pdfs-list> — lista de PDFs en cards mobile-first.
 *
 * Inputs: `items`, `loading`.
 * Outputs: `download`, `delete` (cada uno emite el pdf id).
 *
 * D15: etiqueta = formatPeriodEs(period_end) (mes de cierre).
 * D16: muestra payment_due_date como "Pagas hasta: 23 feb 2026".
 * D17: badge del banco vía SVG local en /banks/<bank-code>-logo.svg.
 */

import {
  ChangeDetectionStrategy,
  Component,
  input,
  output,
} from '@angular/core';
import { DatePipe } from '@angular/common';
import { RouterLink } from '@angular/router';
import { PdfStatus, PdfSummary } from '../../services/model/pdf.model';
import {
  formatPeriodEs,
  formatPeriodRangeShortEs,
  formatShortDateEs,
} from '../../services/util/date-format';

@Component({
  selector: 'app-pdfs-list',
  standalone: true,
  imports: [DatePipe, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (loading()) {
      <div class="space-y-3">
        @for (i of [1, 2, 3]; track i) {
          <div class="bg-white rounded-xl shadow-sm p-4 animate-pulse">
            <div class="h-4 bg-slate-200 rounded w-1/3 mb-2"></div>
            <div class="h-3 bg-slate-100 rounded w-1/2"></div>
          </div>
        }
      </div>
    } @else if (items().length === 0) {
      <div class="bg-white rounded-xl shadow-sm p-8 text-center">
        <i class="fa-solid fa-folder-open text-4xl text-slate-300"></i>
        <p class="mt-3 text-sm text-slate-500">Aún no has subido ningún PDF.</p>
        <p class="text-xs text-slate-400 mt-1">Arrastra tu primer estado de cuenta arriba ↑</p>
      </div>
    } @else {
      <div class="space-y-3">
        @for (pdf of items(); track pdf.id) {
          <article class="bg-white rounded-xl shadow-sm p-4 flex items-center gap-4">
            <!-- D17 — logo del banco como badge local -->
            <img
              [src]="bankLogo(pdf.bank)"
              [alt]="pdf.bank + ' logo'"
              class="w-10 h-10 shrink-0 object-contain"
            />
            <div class="flex-1 min-w-0">
              <p class="font-medium text-slate-900 truncate">
                {{ formatPeriod(pdf) }}
              </p>
              <p class="text-xs text-slate-500 mt-0.5 truncate">
                {{ pdf.card_type }}
                @if (pdf.card_last4) { · •••• {{ pdf.card_last4 }} }
                @if (paymentDueLabel(pdf); as due) {
                  · <span class="text-slate-700">Pagas hasta: <strong>{{ due }}</strong></span>
                }
              </p>
              <p class="text-[11px] text-slate-400 mt-0.5 truncate">
                @if (cycleLabel(pdf); as cycle) {
                  Ciclo {{ cycle }} ·
                }
                Subido {{ pdf.uploaded_at | date: 'dd MMM yyyy' }}
              </p>
              <span
                class="inline-flex items-center px-2 py-0.5 mt-1.5 rounded-full text-[10px] font-medium"
                [class.bg-slate-100]="pdf.status === 'uploaded'"
                [class.text-slate-700]="pdf.status === 'uploaded'"
                [class.bg-indigo-100]="pdf.status === 'analyzing'"
                [class.text-indigo-700]="pdf.status === 'analyzing'"
                [class.bg-green-100]="pdf.status === 'analyzed'"
                [class.text-green-700]="pdf.status === 'analyzed'"
                [class.bg-red-100]="pdf.status === 'failed'"
                [class.text-red-700]="pdf.status === 'failed'"
              >
                {{ statusLabel(pdf.status) }}
              </span>
            </div>
            <div class="flex items-center gap-1 shrink-0">
              <a
                [routerLink]="['/app/analysis', pdf.id]"
                class="w-9 h-9 rounded-full text-slate-500 hover:bg-indigo-50 hover:text-indigo-600 transition flex items-center justify-center"
                title="Analizar"
                aria-label="Analizar este PDF"
              >
                <i class="fa-solid fa-bolt"></i>
              </a>
              <button
                type="button"
                class="w-9 h-9 rounded-full text-slate-500 hover:bg-slate-100 hover:text-indigo-600 transition"
                title="Descargar"
                (click)="download.emit(pdf.id)"
              >
                <i class="fa-solid fa-download"></i>
              </button>
              <button
                type="button"
                class="w-9 h-9 rounded-full text-slate-500 hover:bg-red-50 hover:text-red-600 transition"
                title="Eliminar"
                (click)="confirmDelete(pdf.id)"
              >
                <i class="fa-solid fa-trash"></i>
              </button>
            </div>
          </article>
        }
      </div>
    }
  `,
})
export class PdfsList {
  readonly items = input.required<PdfSummary[]>();
  readonly loading = input<boolean>(false);

  readonly download = output<string>();
  readonly delete = output<string>();

  /** D15 — etiqueta del statement = mes de cierre del ciclo. */
  protected formatPeriod(pdf: PdfSummary): string {
    const label = formatPeriodEs(pdf.period_end);
    if (label) return label;
    return pdf.original_name;
  }

  /** D16 — fecha límite máxima de pago en formato corto. */
  protected paymentDueLabel(pdf: PdfSummary): string | null {
    return formatShortDateEs(pdf.payment_due_date);
  }

  /** Rango del ciclo en formato corto (sin año, el título ya lo lleva). */
  protected cycleLabel(pdf: PdfSummary): string | null {
    return formatPeriodRangeShortEs(pdf.period_start, pdf.period_end);
  }

  /** D17 — ruta al SVG local del banco. */
  protected bankLogo(bank: string): string {
    return `/banks/${bank.toLowerCase()}-logo.svg`;
  }

  protected statusLabel(status: PdfStatus): string {
    switch (status) {
      case 'uploaded':
        return 'Subido';
      case 'analyzing':
        return 'Analizando';
      case 'analyzed':
        return 'Analizado';
      case 'failed':
        return 'Falló';
      case 'deleted':
        return 'Eliminado';
    }
  }

  protected confirmDelete(pdfId: string): void {
    if (confirm('¿Eliminar este PDF? Podrás re-subirlo después.')) {
      this.delete.emit(pdfId);
    }
  }
}
