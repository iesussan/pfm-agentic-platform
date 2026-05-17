/**
 * <pdfs-page> — página `/app/pdfs`.
 *
 * Compone <pdf-upload-zone> arriba + <pdfs-list> debajo + maneja eventos.
 */

import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { PdfsService } from '../../services/pdfs.service';
import { ApplicationEventRegistry } from '../../services/application-event-registry.service';
import { PdfDetail, PdfSummary } from '../../services/model/pdf.model';
import { PdfUploadZone } from '../pdf-upload-zone/pdf-upload-zone';
import { PdfsList } from '../pdfs-list/pdfs-list';

@Component({
  selector: 'app-pdfs-page',
  standalone: true,
  imports: [PdfUploadZone, PdfsList],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="space-y-6">
      <header>
        <h1 class="text-xl font-semibold text-slate-900">Mis PDFs</h1>
        <p class="text-sm text-slate-500 mt-1">
          Sube tus estados de cuenta BCP Visa. miluca los procesa y los deja listos para análisis.
        </p>
      </header>

      <app-pdf-upload-zone (uploaded)="onUploaded($event)" />

      <section>
        <h2 class="text-sm font-semibold text-slate-700 mb-3 uppercase tracking-wide">
          Tus archivos
        </h2>
        <app-pdfs-list
          [items]="pdfs()"
          [loading]="loading()"
          (download)="onDownload($event)"
          (delete)="onDelete($event)"
        />
      </section>

      @if (error()) {
        <div class="bg-red-50 border border-red-200 rounded-xl p-4 text-sm text-red-700">
          <i class="fa-solid fa-circle-exclamation mr-1.5"></i>{{ error() }}
        </div>
      }
    </div>
  `,
})
export class PdfsPage {
  private readonly pdfsService = inject(PdfsService);
  private readonly events = inject(ApplicationEventRegistry);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly pdfs = signal<PdfSummary[]>([]);
  protected readonly loading = signal(true);
  protected readonly error = signal<string | null>(null);

  constructor() {
    this.loadPdfs();
  }

  private loadPdfs(): void {
    this.loading.set(true);
    this.pdfsService
      .list()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (list) => {
          this.pdfs.set(list.items);
          this.loading.set(false);
        },
        error: (err) => {
          this.error.set(err?.error?.detail ?? 'No se pudo cargar la lista de PDFs');
          this.loading.set(false);
        },
      });
  }

  protected onUploaded(_pdf: PdfDetail): void {
    this.loadPdfs();
  }

  protected onDownload(pdfId: string): void {
    this.pdfsService
      .downloadUrl(pdfId)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (info) => {
          window.open(info.url, '_blank', 'noopener,noreferrer');
        },
        error: () => this.error.set('No se pudo generar la URL de descarga'),
      });
  }

  protected onDelete(pdfId: string): void {
    this.pdfsService
      .delete(pdfId)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: () => {
          this.pdfs.update((items) => items.filter((p) => p.id !== pdfId));
          this.events.emit({ type: 'pdf-deleted', pdfId });
        },
        error: () => this.error.set('No se pudo eliminar el PDF'),
      });
  }
}
