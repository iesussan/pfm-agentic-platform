/**
 * <pdf-upload-zone> — drag-and-drop o click-to-browse para subir PDFs.
 *
 * Signals: `dragging`, `uploading`, `progress`, `error`.
 * Output: `uploaded` cuando el upload se completa (incluye PdfDetail).
 * Emite también `pdf-uploaded` vía ApplicationEventRegistry (D3 + D5).
 */

import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  inject,
  output,
  signal,
  viewChild,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { HttpEventType } from '@angular/common/http';
import { ApplicationEventRegistry } from '../../services/application-event-registry.service';
import { PdfsService } from '../../services/pdfs.service';
import { PdfDetail } from '../../services/model/pdf.model';

@Component({
  selector: 'app-pdf-upload-zone',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div
      class="border-2 border-dashed rounded-xl p-8 text-center transition cursor-pointer"
      [class.border-indigo-400]="dragging()"
      [class.bg-indigo-50]="dragging()"
      [class.border-slate-300]="!dragging()"
      [class.bg-white]="!dragging()"
      (click)="triggerFileInput()"
      (dragover)="onDragOver($event)"
      (dragleave)="onDragLeave($event)"
      (drop)="onDrop($event)"
    >
      <input
        #fileInput
        type="file"
        accept="application/pdf"
        class="hidden"
        (change)="onFileSelected($event)"
      />

      @if (uploading()) {
        <div class="space-y-3">
          <i class="fa-solid fa-arrow-up-from-bracket text-3xl text-indigo-500 animate-pulse"></i>
          <p class="text-sm text-slate-700">Subiendo... {{ progress() }}%</p>
          <div class="w-full bg-slate-200 rounded-full h-2 overflow-hidden">
            <div
              class="bg-indigo-500 h-full transition-all duration-200"
              [style.width.%]="progress()"
            ></div>
          </div>
        </div>
      } @else {
        <i class="fa-solid fa-cloud-arrow-up text-4xl text-indigo-500"></i>
        <h3 class="mt-3 font-medium text-slate-900">Arrastra tu PDF aquí</h3>
        <p class="text-sm text-slate-500 mt-1">
          o haz click para seleccionar (BCP Visa · máx. 10 MB)
        </p>
      }

      @if (error()) {
        <p class="mt-3 text-sm text-red-600">
          <i class="fa-solid fa-circle-exclamation mr-1"></i>{{ error() }}
        </p>
      }
    </div>
  `,
})
export class PdfUploadZone {
  private readonly pdfs = inject(PdfsService);
  private readonly events = inject(ApplicationEventRegistry);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly fileInputRef = viewChild<ElementRef<HTMLInputElement>>('fileInput');
  protected readonly dragging = signal(false);
  protected readonly uploading = signal(false);
  protected readonly progress = signal(0);
  protected readonly error = signal<string | null>(null);

  readonly uploaded = output<PdfDetail>();

  protected triggerFileInput(): void {
    this.fileInputRef()?.nativeElement.click();
  }

  onDragOver(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(true);
  }

  onDragLeave(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(false);
  }

  onDrop(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(false);
    const file = event.dataTransfer?.files?.[0];
    if (file) {
      this.upload(file);
    }
  }

  onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (file) {
      this.upload(file);
    }
    input.value = '';
  }

  private upload(file: File): void {
    if (file.type !== 'application/pdf' && !file.name.toLowerCase().endsWith('.pdf')) {
      this.error.set('El archivo debe ser un PDF (.pdf)');
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      this.error.set('El archivo excede 10 MB');
      return;
    }

    this.error.set(null);
    this.uploading.set(true);
    this.progress.set(0);

    this.pdfs
      .upload(file)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (event) => {
          if (event.type === HttpEventType.UploadProgress && event.total) {
            this.progress.set(Math.round((100 * event.loaded) / event.total));
          } else if (event.type === HttpEventType.Response && event.body) {
            this.uploading.set(false);
            this.progress.set(100);
            this.uploaded.emit(event.body);
            this.events.emit({ type: 'pdf-uploaded', pdfId: event.body.id });
          }
        },
        error: (err) => {
          this.uploading.set(false);
          this.progress.set(0);
          const detail = err?.error?.detail;
          this.error.set(
            typeof detail === 'string'
              ? detail
              : 'Error al subir el archivo. Inténtalo de nuevo.',
          );
        },
      });
  }
}
