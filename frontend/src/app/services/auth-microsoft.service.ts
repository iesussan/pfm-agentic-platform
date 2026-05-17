/**
 * AuthMicrosoftService — encapsula MSAL Angular lifecycle.
 *
 * Inicializa MSAL en el bootstrap, maneja el redirect callback, expone
 * `loginRedirect()` y `getActiveIdToken()`. Configurado para single-tenant
 * Entra (audience `AzureADMyOrg`) — usuarios externos al tenant deben
 * usar Google.
 */

import { Injectable, inject, signal } from '@angular/core';
import { MsalService } from '@azure/msal-angular';
import {
  AccountInfo,
  AuthenticationResult,
  EventType,
  RedirectRequest,
} from '@azure/msal-browser';
import { firstValueFrom } from 'rxjs';

@Injectable({ providedIn: 'root' })
export class AuthMicrosoftService {
  private readonly msal = inject(MsalService);
  private readonly initialized = signal(false);

  /** Espera a que MSAL termine handshake del redirect (si lo hay).
   *
   * Devuelve la AccountInfo activa (con idToken) si:
   *   - Estamos llegando de un redirect post-login (handleRedirectObservable
   *     captura el token nuevo).
   *   - Ya había una sesión MSAL en el storage (browser SSO).
   * Else null.
   */
  async initialize(): Promise<AccountInfo | null> {
    await firstValueFrom(this.msal.initialize());

    let result: AuthenticationResult | null = null;
    try {
      result = await firstValueFrom(this.msal.handleRedirectObservable());
      if (result) {
        console.info('[AuthMicrosoftService] redirect handled', {
          username: result.account?.username,
          hasIdToken: !!result.idToken,
        });
      }
    } catch (err) {
      console.error('[AuthMicrosoftService] handleRedirectObservable failed', err);
    }

    this.initialized.set(true);

    // 1. Si hay AuthenticationResult del redirect → set active + return
    if (result?.account) {
      this.msal.instance.setActiveAccount(result.account);
      // El AccountInfo del result no tiene idToken; viene del result mismo.
      return { ...result.account, idToken: result.idToken } as AccountInfo;
    }

    // 2. Si hay account ya cacheada (SSO previo)
    const accounts = this.msal.instance.getAllAccounts();
    if (accounts.length > 0) {
      this.msal.instance.setActiveAccount(accounts[0]);
      console.info('[AuthMicrosoftService] using existing cached account', {
        username: accounts[0].username,
      });
      return accounts[0];
    }

    return null;
  }

  /** Inicia login redirect Microsoft (single-tenant). */
  async loginRedirect(): Promise<void> {
    const request: RedirectRequest = {
      scopes: ['openid', 'email', 'profile'],
    };
    // loginRedirect navega al provider; promise no resuelve normalmente.
    await firstValueFrom(this.msal.loginRedirect(request));
  }

  /** Retorna el id_token de la cuenta activa, o null. */
  getActiveIdToken(): string | null {
    const account = this.msal.instance.getActiveAccount();
    return account?.idToken ?? null;
  }

  /** Retorna la AccountInfo activa o null. */
  getActiveAccount(): AccountInfo | null {
    return this.msal.instance.getActiveAccount();
  }

  /** Logout local-only (D11): clears MSAL cache + active account sin navegar
   * a Microsoft. El usuario queda signed-out en miluca pero sigue logged-in
   * globalmente en MS (browser SSO). Server-side revoke se difiere a v0.2.0.
   *
   * Esto evita el comportamiento UX disruptivo del `logoutRedirect()` que lleva
   * al usuario a `login.microsoftonline.com/.../logoutsession` y muestra
   * "You signed out of your account" sin retornar a miluca (a menos que
   * `postLogoutRedirectUri` esté correctamente configurado, lo cual requiere
   * registrar la URL adicional en el App Registration). Ver plan §2.6.9.
   */
  async logout(): Promise<void> {
    try {
      this.msal.instance.setActiveAccount(null);
      // clearCache es async desde MSAL Browser 3.x
      await this.msal.instance.clearCache();
    } catch (err) {
      console.warn('[AuthMicrosoftService] clearCache fallo (ignorando)', err);
    }
  }

  isReady(): boolean {
    return this.initialized();
  }
}
