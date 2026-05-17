import { Injectable, signal, computed } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { inject } from '@angular/core';
import { Observable, tap } from 'rxjs';
import { environment } from '../../environments/environment';
import { RegisterRequest, TokenResponse } from './model/assistant-api.model';

const TOKEN_KEY = 'participant_token';
const PARTICIPANT_KEY = 'participant_info';

@Injectable({
  providedIn: 'root',
})
export class AccountsService {
  private http = inject(HttpClient);
  private baseUrl = environment.assistantApiUrl;

  private tokenState = signal<string | null>(localStorage.getItem(TOKEN_KEY));
  private participantState = signal<TokenResponse | null>(
    this.loadStoredParticipant()
  );

  readonly token = this.tokenState.asReadonly();
  readonly participant = this.participantState.asReadonly();
  readonly isLoggedIn = computed(() => this.tokenState() !== null);

  register(request: RegisterRequest): Observable<TokenResponse> {
    return this.http
      .post<TokenResponse>(`${this.baseUrl}/assistant/accounts/register`, request)
      .pipe(
        tap((response) => {
          this.storeSession(response);
        })
      );
  }

  getToken(): string | null {
    return this.tokenState();
  }

  clearSession(): void {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(PARTICIPANT_KEY);
    this.tokenState.set(null);
    this.participantState.set(null);
  }

  private storeSession(response: TokenResponse): void {
    localStorage.setItem(TOKEN_KEY, response.token);
    localStorage.setItem(PARTICIPANT_KEY, JSON.stringify(response));
    this.tokenState.set(response.token);
    this.participantState.set(response);
  }

  private loadStoredParticipant(): TokenResponse | null {
    const stored = localStorage.getItem(PARTICIPANT_KEY);
    if (!stored) return null;
    try {
      return JSON.parse(stored) as TokenResponse;
    } catch {
      return null;
    }
  }
}
