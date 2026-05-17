/**
 * ApplicationEventRegistry — pub/sub mínimo cross-feature.
 *
 * Patrón decidido en D5 spec gestion-pdfs: hook listo para que el feature
 * `analisis-pdf-bcp-visa` se enchufe (subscribe a `pdf-uploaded`) sin tocar
 * gestion-pdfs cuando llegue.
 *
 * v0.1.0: solo `pdf-uploaded`. Discriminated union ampliable feature por feature.
 */

import { Injectable } from '@angular/core';
import { Observable, Subject, filter, map } from 'rxjs';

export interface PdfUploadedEvent {
  type: 'pdf-uploaded';
  pdfId: string;
}

export interface PdfDeletedEvent {
  type: 'pdf-deleted';
  pdfId: string;
}

// Discriminated union — agregar nuevos tipos aquí cuando lleguen features.
export type ApplicationEvent = PdfUploadedEvent | PdfDeletedEvent;

@Injectable({ providedIn: 'root' })
export class ApplicationEventRegistry {
  private readonly events$ = new Subject<ApplicationEvent>();

  /** Emite un evento. Cualquier subscriber registrado lo recibe. */
  emit(event: ApplicationEvent): void {
    this.events$.next(event);
  }

  /** Subscribirse a un tipo específico de evento. */
  on<T extends ApplicationEvent['type']>(
    type: T,
  ): Observable<Extract<ApplicationEvent, { type: T }>> {
    return this.events$.pipe(
      filter((e): e is Extract<ApplicationEvent, { type: T }> => e.type === type),
      map((e) => e),
    );
  }
}
