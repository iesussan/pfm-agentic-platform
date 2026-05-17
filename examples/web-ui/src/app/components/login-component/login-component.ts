import { Component, inject, signal } from '@angular/core';
import { MsalService } from '@azure/msal-angular';
import { Router } from '@angular/router';
import { AuthService } from '@app/services/auth.service';
import { environment } from '@env/environment';
import { PlatformLogoComponent } from '@app/components/common/platform-logo/platform-logo';

@Component({
  selector: 'app-login',
  imports: [PlatformLogoComponent],
  templateUrl: './login-component.html',
  styles: []
})
export class LoginComponent {
  private readonly msalService = inject(MsalService);
  private readonly authService = inject(AuthService);
  private readonly router = inject(Router);

  protected readonly isLoading = signal(false);
  protected readonly errorMessage = signal<string | null>(null);

  async loginWithEntraId(): Promise<void> {
    if (this.isLoading()) return;

    try {
      this.isLoading.set(true);
      this.errorMessage.set(null);
      await this.msalService.instance.clearCache();
      await this.msalService.loginRedirect({
        scopes: [`api://${environment.msal.clientId}/access_as_user`],
        prompt: 'select_account',
        redirectStartPage: window.location.origin + '/app',
      });
    } catch (error: unknown) {
      const msalError = error as { errorCode?: string };
      console.error('Login error:', error);
      if (msalError.errorCode === 'interaction_in_progress') {
        this.errorMessage.set('Ya hay un proceso de inicio de sesión en curso. Por favor espera...');
        try {
          await this.msalService.instance.handleRedirectPromise();
        } catch (handleError) {
          console.error('Error handling redirect:', handleError);
        }
      } else if (msalError.errorCode === 'user_cancelled') {
        this.errorMessage.set('Inicio de sesión cancelado por el usuario.');
      } else {
        this.errorMessage.set('Error al iniciar sesión. Por favor, inténtalo de nuevo.');
      }
      this.isLoading.set(false);
    }
  }
}
