import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  effect,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { Router } from '@angular/router';
import { AuthService } from '../../services/auth.service';
import { environment } from '../../../environments/environment';

@Component({
  selector: 'app-login',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './login-component.css',
  templateUrl: './login-component.html',
})
export class LoginComponent {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly googleBtnHost = viewChild<ElementRef<HTMLDivElement>>('googleBtn');

  protected readonly googleEnabled = signal(!!environment.googleClientId);
  protected readonly googleRendered = signal(false);

  constructor() {
    // Redirect inmediato si ya está autenticado.
    effect(() => {
      if (this.auth.isAuthenticated()) {
        this.router.navigateByUrl('/app');
      }
    });

    // Render del botón GIS reactivo: cuando el viewChild + auth.isInitialized
    // están listos, renderiza una sola vez.
    effect(() => {
      const host = this.googleBtnHost()?.nativeElement;
      const ready = this.auth.isInitialized();
      if (!host || !ready || this.googleRendered() || !this.googleEnabled()) {
        return;
      }
      try {
        this.auth.renderGoogleButton(host);
        this.googleRendered.set(true);
      } catch (err) {
        console.error('[LoginComponent] failed to render Google button', err);
      }
    });
  }

  async loginMicrosoft(): Promise<void> {
    await this.auth.loginMicrosoft();
  }
}
