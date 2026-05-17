/**
 * PdfsService — cliente HTTP del feature gestion-pdfs.
 *
 * Upload soporta `reportProgress` para mostrar progress bar en el componente.
 * Resto de endpoints son single response.
 */

import { HttpClient, HttpEvent } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { environment } from '../../environments/environment';
import { PdfDetail, PdfDownloadUrl, PdfList } from './model/pdf.model';

@Injectable({ providedIn: 'root' })
export class PdfsService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/pdfs`;

  /** Sube un PDF. Retorna HttpEvent stream para `reportProgress`. */
  upload(file: File): Observable<HttpEvent<PdfDetail>> {
    const formData = new FormData();
    formData.append('file', file, file.name);
    return this.http.post<PdfDetail>(this.baseUrl, formData, {
      reportProgress: true,
      observe: 'events',
    });
  }

  /** Lista paginada de PDFs del usuario actual. */
  list(limit = 50, offset = 0): Observable<PdfList> {
    return this.http.get<PdfList>(this.baseUrl, {
      params: { limit, offset },
    });
  }

  /** Detalle de un PDF específico. */
  get(pdfId: string): Observable<PdfDetail> {
    return this.http.get<PdfDetail>(`${this.baseUrl}/${pdfId}`);
  }

  /** URL SAS para descargar el PDF directamente del Blob (5 min TTL). */
  downloadUrl(pdfId: string): Observable<PdfDownloadUrl> {
    return this.http.get<PdfDownloadUrl>(`${this.baseUrl}/${pdfId}/download`);
  }

  /** Soft-delete del PDF. */
  delete(pdfId: string): Observable<void> {
    return this.http.delete<void>(`${this.baseUrl}/${pdfId}`);
  }
}
