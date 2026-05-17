/**
 * <analysis-page> — ruta `/app/analysis/:pdfId`.
 *
 * Estados UI:
 *  - loading (request inicial al backend)
 *  - not_found (404 del backend → muestra mensaje + botón "Analizar")
 *  - pending_or_running (polling activo con spinner + barra de progreso indeterminada)
 *  - completed (renderiza widgets)
 *  - failed (muestra error + botón "Reintentar")
 *
 * Polling: 2s vía `AnalysisService.pollUntilDone`. Se cancela en destroy
 * automáticamente vía `takeUntilDestroyed`.
 */

import { CommonModule } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  inject,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { HttpErrorResponse } from '@angular/common/http';
import { catchError, finalize, of } from 'rxjs';
import { AnalysisService } from '../../services/analysis.service';
import { AnalysisDetail } from '../../services/model/analysis.model';
import { CategorySpendWidgetComponent } from '../../widgets/analysis/category-spend-widget/category-spend-widget.component';
import { TransactionsListWidgetComponent } from '../../widgets/analysis/transactions-list-widget/transactions-list-widget.component';

type ViewState = 'loading' | 'not_found' | 'pending_or_running' | 'completed' | 'failed';

@Component({
  selector: 'app-analysis-page',
  standalone: true,
  imports: [
    CommonModule,
    RouterLink,
    CategorySpendWidgetComponent,
    TransactionsListWidgetComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="space-y-4 max-w-3xl mx-auto">
      <header class="flex items-center gap-3">
        <a
          routerLink="/app/pdfs"
          class="w-9 h-9 rounded-full text-slate-500 hover:bg-slate-100 hover:text-indigo-600 flex items-center justify-center"
          aria-label="Volver a mis PDFs"
        >
          <i class="fa-solid fa-arrow-left"></i>
        </a>
        <div>
          <h1 class="text-lg font-semibold text-slate-900">Análisis del estado de cuenta</h1>
          @if (state() === 'completed' && detail()?.payload?.header; as h) {
            <p class="text-xs text-slate-500 mt-0.5">
              Tarjeta •••• {{ h.card_last4 }} · Ciclo {{ h.period_start }} → {{ h.period_end }}
            </p>
          }
        </div>
      </header>

      @switch (state()) {
        @case ('loading') {
          <div class="bg-white rounded-xl shadow-sm p-8 text-center">
            <i class="fa-solid fa-circle-notch fa-spin text-2xl text-indigo-500"></i>
            <p class="mt-3 text-sm text-slate-500">Cargando análisis...</p>
          </div>
        }
        @case ('not_found') {
          <div class="bg-white rounded-xl shadow-sm p-8 text-center">
            <i class="fa-solid fa-file-circle-question text-3xl text-slate-300"></i>
            <p class="mt-3 text-sm text-slate-700">Aún no has analizado este PDF.</p>
            <button
              type="button"
              class="mt-4 inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700"
              (click)="runAnalysis()"
              [disabled]="actionLoading()"
            >
              @if (actionLoading()) {
                <i class="fa-solid fa-circle-notch fa-spin"></i>
              } @else {
                <i class="fa-solid fa-bolt"></i>
              }
              Analizar este estado de cuenta
            </button>
          </div>
        }
        @case ('pending_or_running') {
          <div class="bg-white rounded-xl shadow-sm p-8">
            <div class="flex items-center gap-3">
              <i class="fa-solid fa-circle-notch fa-spin text-xl text-indigo-500"></i>
              <div>
                <p class="text-sm font-medium text-slate-900">Analizando tu estado de cuenta...</p>
                <p class="text-xs text-slate-500 mt-0.5">
                  Esto puede tardar entre 5 y 15 segundos.
                </p>
              </div>
            </div>
            <div class="mt-4 h-1 rounded-full bg-slate-100 overflow-hidden" aria-hidden="true">
              <div class="h-full w-1/3 bg-indigo-500 animate-pulse"></div>
            </div>
          </div>
        }
        @case ('failed') {
          <div class="bg-white rounded-xl shadow-sm p-6">
            <div class="flex items-start gap-3">
              <i class="fa-solid fa-triangle-exclamation text-2xl text-red-500"></i>
              <div class="min-w-0 flex-1">
                <p class="text-sm font-medium text-slate-900">El análisis falló</p>
                <p class="text-xs text-slate-500 mt-1 break-words">
                  {{ detail()?.error_message ?? 'Error desconocido.' }}
                </p>
                <button
                  type="button"
                  class="mt-3 inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700"
                  (click)="runAnalysis()"
                  [disabled]="actionLoading()"
                >
                  <i class="fa-solid fa-rotate-right"></i>
                  Reintentar análisis
                </button>
              </div>
            </div>
          </div>
        }
        @case ('completed') {
          @if (detail()?.payload; as payload) {
            <app-category-spend-widget [summary]="payload.summary" />
            <app-transactions-list [transactions]="payload.transactions" />
            <footer class="text-[11px] text-slate-400 px-2">
              Generado {{ detail()?.completed_at }} ·
              modelo {{ payload.model_versions['categorizer'] }} ·
              prompt {{ payload.prompt_versions['categorizer'] }}
            </footer>
          }
        }
      }
    </div>
  `,
})
export class AnalysisPage {
  private readonly route = inject(ActivatedRoute);
  private readonly destroyRef = inject(DestroyRef);
  private readonly service = inject(AnalysisService);

  protected readonly detail = signal<AnalysisDetail | null>(null);
  protected readonly state = signal<ViewState>('loading');
  protected readonly actionLoading = signal<boolean>(false);

  private readonly pdfId = computed(
    () => this.route.snapshot.paramMap.get('pdfId') ?? '',
  );

  constructor() {
    this.loadInitial();
  }

  protected runAnalysis(): void {
    this.actionLoading.set(true);
    this.service
      .run(this.pdfId())
      .pipe(
        catchError((err: HttpErrorResponse) => {
          this.state.set('failed');
          this.detail.set({
            analysis_id: '',
            pdf_id: this.pdfId(),
            workflow_run_id: '',
            status: 'failed',
            started_at: new Date().toISOString(),
            completed_at: null,
            error_message: err.error?.detail ?? err.message,
            payload: null,
            steps: {},
          });
          return of(null);
        }),
        finalize(() => this.actionLoading.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe((res) => {
        if (!res) return;
        if (res.status === 'completed' && res.payload) {
          this.state.set('completed');
          this.detail.set({
            analysis_id: res.analysis_id,
            pdf_id: res.pdf_id,
            workflow_run_id: res.workflow_run_id,
            status: 'completed',
            started_at: res.started_at,
            completed_at: new Date().toISOString(),
            error_message: null,
            payload: res.payload,
            steps: {},
          });
        } else {
          this.startPolling();
        }
      });
  }

  private loadInitial(): void {
    this.state.set('loading');
    this.service
      .get(this.pdfId())
      .pipe(
        catchError((err: HttpErrorResponse) => {
          if (err.status === 404) {
            this.state.set('not_found');
          } else {
            this.state.set('failed');
            this.detail.set({
              analysis_id: '',
              pdf_id: this.pdfId(),
              workflow_run_id: '',
              status: 'failed',
              started_at: new Date().toISOString(),
              completed_at: null,
              error_message: err.error?.detail ?? err.message,
              payload: null,
              steps: {},
            });
          }
          return of(null);
        }),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe((d) => {
        if (!d) return;
        this.detail.set(d);
        this.mapStatus(d);
        if (d.status === 'pending' || d.status === 'running') {
          this.startPolling();
        }
      });
  }

  private startPolling(): void {
    this.state.set('pending_or_running');
    this.service
      .pollUntilDone(this.pdfId())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (d) => {
          this.detail.set(d);
          this.mapStatus(d);
        },
        error: () => {
          this.state.set('failed');
        },
      });
  }

  private mapStatus(d: AnalysisDetail): void {
    switch (d.status) {
      case 'pending':
      case 'running':
        this.state.set('pending_or_running');
        break;
      case 'completed':
        this.state.set('completed');
        break;
      case 'failed':
        this.state.set('failed');
        break;
    }
  }
}
