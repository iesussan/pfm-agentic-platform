/**
 * AuthGoogleService — encapsula GIS SDK lifecycle.
 *
 * Carga lazy el script de Google Identity Services, inicializa el client_id
 * y expone `renderButton(elem, callback)` para que el componente de login
 * dibuje el botón nativo Sign-in with Google. La callback recibe el
 * `credential` (id_token) que el AuthService persiste y usa como Bearer.
 */

import { Injectable, signal } from '@angular/core';
import { environment } from '../../environments/environment';

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (config: GISInitConfig) => void;
          renderButton: (parent: HTMLElement, opts: GISButtonOpts) => void;
          prompt: () => void;
          disableAutoSelect: () => void;
        };
      };
    };
  }
}

interface GISInitConfig {
  client_id: string;
  callback: (response: GISCredentialResponse) => void;
  auto_select?: boolean;
  cancel_on_tap_outside?: boolean;
  use_fedcm_for_prompt?: boolean;
}

interface GISCredentialResponse {
  credential: string;
  select_by?: string;
}

interface GISButtonOpts {
  type?: 'standard' | 'icon';
  theme?: 'outline' | 'filled_blue' | 'filled_black';
  size?: 'large' | 'medium' | 'small';
  text?: 'signin_with' | 'signup_with' | 'continue_with' | 'signin';
  shape?: 'rectangular' | 'pill' | 'circle' | 'square';
  logo_alignment?: 'left' | 'center';
  width?: string | number;
  locale?: string;
}

const GIS_SCRIPT_URL = 'https://accounts.google.com/gsi/client';

@Injectable({ providedIn: 'root' })
export class AuthGoogleService {
  private readonly initialized = signal(false);
  private credentialCallback?: (idToken: string) => void;

  /** Carga el script de GIS y lo inicializa una sola vez. */
  async initialize(onCredential: (idToken: string) => void): Promise<void> {
    this.credentialCallback = onCredential;

    if (this.initialized()) {
      return;
    }
    if (!environment.googleClientId) {
      console.warn('[AuthGoogleService] googleClientId vacío — login Google deshabilitado');
      return;
    }

    await this.loadScript();

    window.google?.accounts.id.initialize({
      client_id: environment.googleClientId,
      callback: (resp) => this.onGISCredential(resp),
      auto_select: false,
      cancel_on_tap_outside: true,
      use_fedcm_for_prompt: true,
    });
    this.initialized.set(true);
  }

  /** Renderiza el botón nativo de Google en el `parent` element provisto. */
  renderButton(parent: HTMLElement): void {
    if (!this.initialized() || !window.google) {
      return;
    }
    window.google.accounts.id.renderButton(parent, {
      type: 'standard',
      theme: 'outline',
      size: 'large',
      text: 'continue_with',
      shape: 'pill',
      logo_alignment: 'left',
      width: '320',
      locale: 'es',
    });
  }

  /** Limpia auto-select para que el próximo intent sea explícito. */
  signOut(): void {
    window.google?.accounts.id.disableAutoSelect();
  }

  /** Indica si GIS está activo y configurado. */
  isReady(): boolean {
    return this.initialized();
  }

  private onGISCredential(response: GISCredentialResponse): void {
    if (this.credentialCallback) {
      this.credentialCallback(response.credential);
    }
  }

  private loadScript(): Promise<void> {
    return new Promise((resolve, reject) => {
      const existing = document.querySelector(`script[src="${GIS_SCRIPT_URL}"]`);
      if (existing) {
        resolve();
        return;
      }
      const script = document.createElement('script');
      script.src = GIS_SCRIPT_URL;
      script.async = true;
      script.defer = true;
      script.onload = () => resolve();
      script.onerror = () => reject(new Error('failed to load GIS SDK'));
      document.head.appendChild(script);
    });
  }
}
