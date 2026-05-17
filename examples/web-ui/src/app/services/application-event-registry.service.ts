import { Injectable } from '@angular/core';
import { Observable, Subject, filter, map } from 'rxjs';

export interface ApplicationEvent<T = unknown> {
  type: string;
  payload: T;
}

@Injectable({
  providedIn: 'root',
})
export class ApplicationEventRegistry {
  private readonly events$ = new Subject<ApplicationEvent>();

  emit<T>(type: string, payload: T): void {
    this.events$.next({ type, payload });
  }

  on<T>(type: string): Observable<T> {
    return this.events$.pipe(
      filter((event) => event.type === type),
      map((event) => event.payload as T),
    );
  }
}
