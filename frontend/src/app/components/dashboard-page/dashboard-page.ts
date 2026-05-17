/**
 * <dashboard-page> — home `/app` (D12 dual-state).
 *
 * Consulta `GET /pdfs?limit=1` al montar para decidir:
 *   - Empty state (Estado A): sin PDFs → card "Sube tu primer PDF" + CTA.
 *   - Populated state (Estado B): con PDFs → card "Tus estados de cuenta" +
 *     count + último período + CTA "Ver mis PDFs".
 *   - Loading state (Estado C): skeleton del card.
 *
 * Se suscribe a `ApplicationEventRegistry` para refresh reactivo sin
 * recargar:
 *   - `pdf-uploaded` → re-fetch (puede pasar de A → B).
 *   - `pdf-deleted` → re-fetch (puede pasar de B → A si era el único).
 *
 * Ver spec.md §3.8.1 + plan.md §2.6.5 (F) + CHANGELOG D12.
 */

import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  signal,
} from '@angular/core';
import { RouterLink } from '@angular/router';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { merge } from 'rxjs';
import { AuthService } from '../../services/auth.service';
import { PdfsService } from '../../services/pdfs.service';
import { ApplicationEventRegistry } from '../../services/application-event-registry.service';
import { PdfSummary } from '../../services/model/pdf.model';
import { formatPeriodEs } from '../../services/util/date-format';

@Component({
  selector: 'app-dashboard-page',
  standalone: true,
  imports: [RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="space-y-6">
      <section class="bg-white rounded-xl shadow-sm p-6">
        <h1 class="text-xl font-semibold text-slate-900">
          Hola {{ auth.user()?.name ?? 'usuario' }} 👋
        </h1>
        <p class="text-sm text-slate-600 mt-1">
          Autenticado vía <strong>{{ auth.user()?.provider }}</strong>.
        </p>
      </section>

      @if (loading()) {
        <!-- Estado C — skeleton -->
        <section class="bg-slate-200 animate-pulse rounded-xl h-48"></section>
      } @else if (hasPdfs()) {
        <!-- Estado B — populated (con PDFs) -->
        <section
          class="bg-gradient-to-br from-emerald-500 to-teal-600 text-white rounded-xl shadow-lg p-6"
        >
          <i class="fa-solid fa-folder-open text-4xl opacity-90"></i>
          <h2 class="text-xl font-semibold mt-3">Tus estados de cuenta</h2>
          <p class="mt-2 text-sm text-emerald-50">
            Tienes <strong>{{ totalCount() }}</strong>
            {{ totalCount() === 1 ? 'PDF subido' : 'PDFs subidos' }}.
            @if (latestPeriodLabel(); as label) {
              Último período: <strong>{{ label }}</strong
              >.
            }
          </p>
          <div class="flex flex-wrap items-center gap-3 mt-4">
            <a
              routerLink="/app/pdfs"
              class="inline-flex items-center gap-2 px-4 py-2.5 rounded-full bg-white text-emerald-700 text-sm font-medium hover:bg-emerald-50 transition"
            >
              <i class="fa-solid fa-list"></i>
              Ver mis PDFs
            </a>
            <a
              routerLink="/app/pdfs"
              class="inline-flex items-center gap-2 px-3 py-2 text-sm text-white/90 hover:text-white underline-offset-2 hover:underline"
            >
              <i class="fa-solid fa-plus"></i>
              Subir otro PDF
            </a>
          </div>
        </section>
      } @else {
        <!-- Estado A — empty (sin PDFs) -->
        <section
          class="bg-gradient-to-br from-indigo-500 to-purple-600 text-white rounded-xl shadow-lg p-6"
        >
          <i class="fa-solid fa-file-pdf text-4xl opacity-90"></i>
          <h2 class="text-xl font-semibold mt-3">Sube tu primer PDF</h2>
          <p class="mt-2 text-sm text-indigo-100">
            miluca analiza tus estados de cuenta BCP Visa y te muestra dónde se va tu plata.
          </p>
          <a
            routerLink="/app/pdfs"
            class="inline-flex items-center gap-2 mt-4 px-4 py-2.5 rounded-full bg-white text-indigo-700 text-sm font-medium hover:bg-indigo-50 transition"
          >
            <i class="fa-solid fa-arrow-up-from-bracket"></i>
            Ir a mis PDFs
          </a>
        </section>
      }

      <section class="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div class="bg-white rounded-xl shadow-sm p-5 text-center text-slate-500">
          <i class="fa-solid fa-chart-pie text-2xl text-slate-400"></i>
          <p class="mt-2 text-sm">Análisis automático</p>
          <p class="text-xs text-slate-400 mt-1">Próximamente</p>
        </div>
        <div class="bg-white rounded-xl shadow-sm p-5 text-center text-slate-500">
          <i class="fa-solid fa-piggy-bank text-2xl text-slate-400"></i>
          <p class="mt-2 text-sm">Gastos hormiga detectados</p>
          <p class="text-xs text-slate-400 mt-1">Próximamente</p>
        </div>
      </section>
    </div>
  `,
})
export class DashboardPage {
  protected readonly auth = inject(AuthService);
  private readonly pdfsService = inject(PdfsService);
  private readonly events = inject(ApplicationEventRegistry);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly loading = signal(true);
  protected readonly latestPdf = signal<PdfSummary | null>(null);
  protected readonly totalCount = signal(0);
  protected readonly hasPdfs = computed(() => this.totalCount() > 0);

  constructor() {
    this.loadSummary();

    // Refresh reactivo cuando ocurren cambios en otra ruta.
    merge(this.events.on('pdf-uploaded'), this.events.on('pdf-deleted'))
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(() => this.loadSummary());
  }

  private loadSummary(): void {
    this.loading.set(true);
    this.pdfsService
      .list(1, 0)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (list) => {
          this.totalCount.set(list.total);
          this.latestPdf.set(list.items[0] ?? null);
          this.loading.set(false);
        },
        error: (err) => {
          // Fallback a empty state si la API falla (no bloqueamos el dashboard).
          console.warn('[DashboardPage] no se pudo cargar resumen de PDFs', err);
          this.totalCount.set(0);
          this.latestPdf.set(null);
          this.loading.set(false);
        },
      });
  }

  /** Etiqueta del statement = mes de cierre del ciclo (D15). */
  protected latestPeriodLabel(): string | null {
    const pdf = this.latestPdf();
    return formatPeriodEs(pdf?.period_end);
  }
}
