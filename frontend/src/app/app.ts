import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { AuthService } from './services/auth.service';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (auth.isInitialized()) {
      <router-outlet />
    } @else {
      <div class="flex h-screen items-center justify-center bg-slate-50">
        <div class="text-center">
          <i class="fa-solid fa-coins text-5xl text-indigo-500 animate-pulse"></i>
          <p class="mt-4 text-slate-600 text-sm">Cargando miluca…</p>
        </div>
      </div>
    }
  `,
})
export class App {
  protected readonly auth = inject(AuthService);
}
