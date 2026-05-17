import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpHeaders, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../environments/environment';

@Injectable({
  providedIn: 'root',
})
export class ExportService {
  private http = inject(HttpClient);
  private baseUrl = environment.assistantApiUrl;

  exportRankings(workshopId: string, format: 'csv' | 'pdf'): Observable<Blob> {
    const mimeType = format === 'csv' ? 'text/csv' : 'application/pdf';
    const headers = new HttpHeaders({ Accept: mimeType });
    return this.http.post(
      `${this.baseUrl}/assistant/reporting/rankings/${workshopId}`,
      null,
      { headers, responseType: 'blob' },
    );
  }

  exportEvaluations(view: 'participant'|'instructor', format: 'csv' | 'pdf'): Observable<Blob> {
    const mimeType = format === 'csv' ? 'text/csv' : 'application/pdf';
    const headers = new HttpHeaders({ Accept: mimeType });
    const params = new HttpParams().set('view', view);
    return this.http.post(
      `${this.baseUrl}/assistant/reporting/evaluations`,
      null,
      { headers, params, responseType: 'blob' },
    );
  }
}
