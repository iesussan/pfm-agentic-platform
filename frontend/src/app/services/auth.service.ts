/**
 * AuthService — coordinador de auth para miluca (Modelo A federación pura).
 *
 * Orquesta los dos providers (GIS Google + MSAL Microsoft) y expone un
 * estado unificado vía signals. El backend NO emite tokens propios; este
 * service mantiene el `id_token` del proveedor activo en localStorage y
 * lo provee al `authInterceptor` para inyectarlo como `Authorization: Bearer`.
 *
 * Photos:
 *   - Google: viene en el claim `picture` del id_token (decodificado JS).
 *   - Microsoft: iniciales del display_name (Modelo A v0.1.0 no llama Graph).
 */

import { Injectable, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { AuthGoogleService } from './auth-google.service';
import { AuthMicrosoftService } from './auth-microsoft.service';

export type AuthProvider = 'google' | 'microsoft';

export interface UserAccount {
  email: string;
  name: string;
  initials: string;
  provider: AuthProvider;
  pictureUrl: string | null;
}

const STORAGE_TOKEN_KEY = 'miluca.auth.token';
const STORAGE_PROVIDER_KEY = 'miluca.auth.provider';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly google = inject(AuthGoogleService);
  private readonly microsoft = inject(AuthMicrosoftService);
  private readonly router = inject(Router);

  private readonly _initialized = signal(false);
  private readonly _user = signal<UserAccount | null>(null);
  private readonly _token = signal<string | null>(null);

  readonly isInitialized = this._initialized.asReadonly();
  readonly user = this._user.asReadonly();
  readonly isAuthenticated = computed(() => this._user() !== null);

  /** Bootstrap: inicializa Microsoft (handle redirect) y Google (lazy load).
   *
   * Se llama desde `provideAppInitializer` en app.config. Errores en uno de los
   * proveedores NO bloquean al otro — cada init se aísla en try/catch.
   */
  async initialize(): Promise<void> {
    // Microsoft init — aislado. Si falla no bloquea el botón Google.
    try {
      const msAccount = await this.microsoft.initialize();
      if (msAccount?.idToken) {
        console.info('[AuthService] microsoft account detected from redirect');
        this.setSession(msAccount.idToken, 'microsoft');
        // Si veníamos del redirect callback, navega a /app.
        this.router.navigateByUrl('/app');
      } else {
        // No hay redirect en curso → restaurar sesión anterior si existe.
        this.restoreFromStorage();
      }
    } catch (err) {
      console.error('[AuthService] microsoft initialize failed', err);
      // Aun así, intentar restaurar sesión local
      this.restoreFromStorage();
    }

    // Google init — aislado. Si falla, solo pierdes Google login.
    try {
      await this.google.initialize((idToken) => this.handleGoogleCredential(idToken));
    } catch (err) {
      console.error('[AuthService] google initialize failed', err);
    }

    this._initialized.set(true);
    console.info('[AuthService] initialization complete', {
      authenticated: this.isAuthenticated(),
      provider: this._user()?.provider ?? null,
    });
  }

  /** Llamado por GIS callback cuando el usuario clickea Continue with Google. */
  private handleGoogleCredential(idToken: string): void {
    console.info('[AuthService] google credential received');
    this.setSession(idToken, 'google');
    this.router.navigateByUrl('/app');
  }

  /** Inicia el flujo Microsoft (redirect). */
  async loginMicrosoft(): Promise<void> {
    console.info('[AuthService] starting microsoft loginRedirect');
    await this.microsoft.loginRedirect();
  }

  /** Renderiza el botón nativo de Google en el elemento dado. */
  renderGoogleButton(parent: HTMLElement): void {
    this.google.renderButton(parent);
  }

  /** Logout local-only (D11): limpia storage local + provider local cache.
   *
   * En v0.1.0 NO hacemos server-side revoke ni redirect a Microsoft logout
   * endpoint. Razones:
   *   - D11: "Logout stateless v0.1.0 — Frontend-only".
   *   - Evita el page "You signed out of your account" de Microsoft que
   *     atrapa al usuario fuera de miluca (ver plan §2.6.9).
   *   - Más rápido (sin round-trip al provider).
   *
   * El usuario queda signed-out en miluca pero sigue logged-in globalmente
   * en su provider (browser SSO). Re-clic del botón Microsoft hace auto-login
   * silencioso. Esto es aceptable para v0.1.0; v0.2.0 evaluará server-side
   * revoke + blacklist.
   */
  async logout(): Promise<void> {
    const provider = this._user()?.provider;
    console.info('[AuthService] logout', { provider });

    // Clear local app session FIRST (signal updates → effect navigation reactiva)
    this.clearSession();
    this._user.set(null);
    this._token.set(null);

    // Limpiar provider local caches en paralelo (no bloqueamos navegación)
    if (provider === 'microsoft') {
      // No await — el clearCache es solo housekeeping local
      this.microsoft.logout().catch((err) => {
        console.warn('[AuthService] microsoft logout cleanup failed', err);
      });
    }
    if (provider === 'google') {
      this.google.signOut();
    }

    this.router.navigateByUrl('/login');
  }

  /** Retorna el token activo (id_token externo) — usado por authInterceptor. */
  getToken(): string | null {
    return this._token();
  }

  // ------------------------------------------------------------------
  // Internals
  // ------------------------------------------------------------------
  private setSession(idToken: string, provider: AuthProvider): void {
    const user = this.deriveUserFromToken(idToken, provider);
    if (!user) {
      console.warn('[AuthService] no se pudo derivar usuario del token', {
        provider,
        tokenPreview: idToken.slice(0, 24) + '...',
      });
      this.clearSession();
      return;
    }
    this._token.set(idToken);
    this._user.set(user);
    localStorage.setItem(STORAGE_TOKEN_KEY, idToken);
    localStorage.setItem(STORAGE_PROVIDER_KEY, provider);
  }

  private restoreFromStorage(): void {
    const token = localStorage.getItem(STORAGE_TOKEN_KEY);
    const provider = localStorage.getItem(STORAGE_PROVIDER_KEY) as AuthProvider | null;
    if (!token || !provider) {
      return;
    }
    if (this.isTokenExpired(token)) {
      this.clearSession();
      return;
    }
    const user = this.deriveUserFromToken(token, provider);
    if (user) {
      this._token.set(token);
      this._user.set(user);
    }
  }

  private clearSession(): void {
    localStorage.removeItem(STORAGE_TOKEN_KEY);
    localStorage.removeItem(STORAGE_PROVIDER_KEY);
  }

  private deriveUserFromToken(token: string, provider: AuthProvider): UserAccount | null {
    const claims = this.decodeJwtPayload(token);
    if (!claims) return null;

    const email = (claims['email'] as string) ?? (claims['preferred_username'] as string) ?? '';
    const name = (claims['name'] as string) ?? email.split('@')[0] ?? '';
    const initials = this.computeInitials(name);
    const pictureUrl = provider === 'google' ? ((claims['picture'] as string) ?? null) : null;

    return { email, name, initials, provider, pictureUrl };
  }

  private isTokenExpired(token: string): boolean {
    const claims = this.decodeJwtPayload(token);
    if (!claims || typeof claims['exp'] !== 'number') return true;
    return claims['exp'] * 1000 < Date.now();
  }

  private decodeJwtPayload(token: string): Record<string, unknown> | null {
    try {
      const parts = token.split('.');
      if (parts.length !== 3) return null;
      // base64url-safe decode con padding
      let payload = parts[1].replace(/-/g, '+').replace(/_/g, '/');
      while (payload.length % 4) {
        payload += '=';
      }
      return JSON.parse(decodeURIComponent(escape(atob(payload)))) as Record<string, unknown>;
    } catch {
      try {
        // fallback simple si la decodificación con UTF-8 falla
        return JSON.parse(atob(token.split('.')[1])) as Record<string, unknown>;
      } catch {
        return null;
      }
    }
  }

  private computeInitials(name: string): string {
    const parts = name.trim().split(/\s+/);
    if (parts.length === 0 || !parts[0]) return '?';
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  }
}
