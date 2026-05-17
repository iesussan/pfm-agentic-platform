import { Component, inject, OnInit } from '@angular/core';
import { Router, RouterOutlet } from '@angular/router';
import { AuthService } from './services/auth.service';
import { LoadingComponent } from './components/common/app-loading-component/app-loading-component';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, LoadingComponent],
  template: `
    @if (!authService.isInitialized()) {
      <app-loading></app-loading>
    } @else {
      <router-outlet></router-outlet>
    }
  `,
  styles: ''
})
export class App implements OnInit {
  protected readonly authService = inject(AuthService);
  private readonly router = inject(Router);

  async ngOnInit() {
    console.log('[App] ngOnInit | url:', this.router.url, '| initialized:', this.authService.isInitialized(), '| authenticated:', this.authService.isAuthenticated());
    if (this.router.url.includes('/login') && this.authService.isAuthenticated()) {
      await this.router.navigate(['/app'], { replaceUrl: true });
    }
  }
}
