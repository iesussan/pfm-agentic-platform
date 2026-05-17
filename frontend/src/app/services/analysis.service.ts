/**
 * AnalysisService — cliente HTTP del feature `analisis-pdf-bcp-visa`.
 *
 * Endpoints custom (D8):
 *  - POST /analysis/{pdf_id}/run — lanza o devuelve estado/cache.
 *  - GET  /analysis/{pdf_id}     — polling para frontend (D2).
 *
 * Polling: spec define cadencia 2s. La página componente consume `pollUntilDone`
 * que internamente usa `interval + switchMap + takeWhile`.
 */

import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, interval, takeWhile, switchMap, startWith, share } from 'rxjs';
import { environment } from '../../environments/environment';
import { AnalysisDetail, AnalysisRunResponse } from './model/analysis.model';

@Injectable({ providedIn: 'root' })
export class AnalysisService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = `${environment.apiUrl}/analysis`;

  /** Lanza (o consulta) el análisis de un PDF. Idempotente. */
  run(pdfId: string): Observable<AnalysisRunResponse> {
    return this.http.post<AnalysisRunResponse>(`${this.baseUrl}/${pdfId}/run`, {});
  }

  /** Detalle current del análisis (status + payload si completed). */
  get(pdfId: string): Observable<AnalysisDetail> {
    return this.http.get<AnalysisDetail>(`${this.baseUrl}/${pdfId}`);
  }

  /**
   * Emite el detail cada `intervalMs` hasta que `status` sea terminal.
   * Cierra el stream con la emisión final (completed/failed).
   */
  pollUntilDone(pdfId: string, intervalMs = 2000): Observable<AnalysisDetail> {
    return interval(intervalMs).pipe(
      startWith(0),
      switchMap(() => this.get(pdfId)),
      takeWhile((d) => d.status === 'pending' || d.status === 'running', true),
      share(),
    );
  }
}
