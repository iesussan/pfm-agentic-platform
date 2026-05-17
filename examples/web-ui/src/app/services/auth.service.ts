import { Injectable, inject, signal, computed } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { MsalService } from '@azure/msal-angular';
import { AccountInfo, InteractionRequiredAuthError, SilentRequest } from '@azure/msal-browser';
import { Observable, EMPTY, from, throwError } from 'rxjs';
import { catchError, map } from 'rxjs/operators';
import { environment } from '../../environments/environment';
import { SessionCacheService } from './session-cache.service';

export interface UserAccount {
  homeAccountId: string | undefined;
  name: string;
  email: string;
  initials: string;
  photoUrl: string | null;
}

@Injectable({
  providedIn: 'root'
})
export class AuthService {
  private msalService = inject(MsalService);
  private http = inject(HttpClient);
  private userState = signal<UserAccount | null>(null);
  private msalInitialized = signal<boolean>(false);

  readonly backendApiScopes = [`api://${environment.msal.clientId}/access_as_user`];
  readonly user = this.userState.asReadonly();
  readonly isInitialized = this.msalInitialized.asReadonly();
  readonly isAuthenticated = computed(() => this.userState() !== null);

  async initialize(): Promise<boolean> {
    if (this.msalInitialized()) {
      console.log('[AuthService] Already initialized, skipping');
      return false;
    }

    try {
      console.log('[AuthService] Initializing MSAL...');
      await this.msalService.instance.initialize();
      console.log('[AuthService] MSAL initialized, handling redirect...');
      const response = await this.msalService.instance.handleRedirectPromise();
      console.log('[AuthService] Redirect handled, response:', !!response);

      this.setupAuthListener();
      this.updateUserState();

      const accounts = this.msalService.instance.getAllAccounts();
      console.log('[AuthService] Accounts found:', accounts.length);
      this.msalInitialized.set(true);
      console.log('[AuthService] Initialization complete');
      return !!response;
    } catch (error) {
      console.error('[AuthService] Error initializing auth state:', error);
      this.userState.set(null);
      this.msalInitialized.set(true);
      return false;
    }
  }

  private setupAuthListener(): void {
    this.msalService.instance.addEventCallback((event) => {
      if (event.eventType === 'msal:loginSuccess' || 
          event.eventType === 'msal:logoutSuccess') {
        this.updateUserState();
      }
    });
  }

  private updateUserState(): void {
    const accounts = this.msalService.instance.getAllAccounts();
    const account = accounts.length > 0 ? accounts[0] : null;
    
    if (account) {
      this.userState.set(this.mapAccount(account));
      this.fetchUserPhoto();
    } else {
      this.userState.set(null);
    }
  }

  private mapAccount(account: AccountInfo): UserAccount {
    const name = account.name || 'Usuario';
    const email = account.username || '';
    const initials = name.split(' ')
      .map(n => n.charAt(0))
      .join('')
      .substring(0, 2)
      .toUpperCase();

    return { homeAccountId: account.homeAccountId, name, email, initials, photoUrl: null };
  }

  private fetchUserPhoto(): void {
    if (this.userState()?.photoUrl) return;

    this.http.get('https://graph.microsoft.com/v1.0/me/photo/$value', {
      responseType: 'blob',
    }).pipe(
      map(blob => URL.createObjectURL(blob)),
      catchError(() => from([null])),
    ).subscribe(photoUrl => {
      const current = this.userState();
      if (current) {
        this.userState.set({ ...current, photoUrl });
      }
    });
  }

  private revokePhotoUrl(): void {
    const photoUrl = this.userState()?.photoUrl;
    if (photoUrl) {
      URL.revokeObjectURL(photoUrl);
    }
  }

  getToken$(): Observable<string> {
    if (!this.isAuthenticated()) {
      return throwError(() => new Error('No active session'));
    }
    return this.acquireBackendToken$();
  }

  private acquireBackendToken$(): Observable<string> {
    const accounts = this.msalService.instance.getAllAccounts();
    if (accounts.length === 0) {
      return throwError(() => new Error('No MSAL accounts available'));
    }

    const request: SilentRequest = {
      scopes: this.backendApiScopes,
      account: accounts[0],
    };

    return from(this.msalService.instance.acquireTokenSilent(request)).pipe(
      map(result => result.accessToken),
      catchError(error => {
        if (error instanceof InteractionRequiredAuthError) {
          this.msalService.instance.acquireTokenRedirect(request);
          return EMPTY;
        }
        return throwError(() => error);
      }),
    );
  }

  private sessionCaches: SessionCacheService<unknown>[] = [];

  registerCache(cache: SessionCacheService<unknown>): void {
    this.sessionCaches.push(cache);
  }

  async logout(): Promise<void> {
    this.sessionCaches.forEach(c => c.clear());

    try {
      this.revokePhotoUrl();
      this.userState.set(null);
      await this.msalService.logoutRedirect({
        postLogoutRedirectUri: window.location.origin + '/login'
      });
    } catch (error) {
      console.error('Error during logout:', error);
      throw error;
    }
  }

  refreshAuthState(): void {
    this.updateUserState();
  }
}
