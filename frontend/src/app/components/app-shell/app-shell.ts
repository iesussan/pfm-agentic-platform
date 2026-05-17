import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { AuthService } from '../../services/auth.service';

@Component({
  selector: 'app-app-shell',
  standalone: true,
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="min-h-screen flex flex-col bg-slate-50">
      <!-- Header con nav -->
      <header class="bg-white shadow-sm sticky top-0 z-20">
        <div class="px-4 py-3 flex items-center justify-between max-w-5xl mx-auto">
          <div class="flex items-center gap-3">
            <i class="fa-solid fa-coins text-2xl text-indigo-500"></i>
            <span class="font-semibold text-slate-900">miluca</span>
          </div>
          <div class="flex items-center gap-3">
            @if (auth.user()?.pictureUrl) {
              <img
                [src]="auth.user()!.pictureUrl!"
                class="w-9 h-9 rounded-full object-cover"
                alt="avatar"
                referrerpolicy="no-referrer"
                (error)="onAvatarError($event)"
              />
            } @else {
              <div
                class="w-9 h-9 rounded-full bg-indigo-500 text-white flex items-center justify-center text-sm font-semibold"
              >
                {{ auth.user()?.initials ?? '?' }}
              </div>
            }
            <button
              type="button"
              class="text-sm text-slate-500 hover:text-red-600 transition"
              (click)="logout()"
              title="Cerrar sesión"
            >
              <i class="fa-solid fa-right-from-bracket"></i>
            </button>
          </div>
        </div>
        <!-- Nav tabs (responsive: horizontal scroll en mobile, fila en desktop) -->
        <nav class="px-4 max-w-5xl mx-auto overflow-x-auto">
          <div class="flex gap-1 border-t border-slate-100">
            <a
              routerLink="/app"
              routerLinkActive="border-indigo-500 text-indigo-700"
              [routerLinkActiveOptions]="{ exact: true }"
              class="px-4 py-2.5 text-sm font-medium text-slate-600 border-b-2 border-transparent hover:text-indigo-700 transition whitespace-nowrap"
            >
              <i class="fa-solid fa-house mr-1.5"></i>Inicio
            </a>
            <a
              routerLink="/app/pdfs"
              routerLinkActive="border-indigo-500 text-indigo-700"
              class="px-4 py-2.5 text-sm font-medium text-slate-600 border-b-2 border-transparent hover:text-indigo-700 transition whitespace-nowrap"
            >
              <i class="fa-solid fa-file-pdf mr-1.5"></i>Mis PDFs
            </a>
          </div>
        </nav>
      </header>

      <!-- Outlet de sub-rutas -->
      <main class="flex-1 p-4 sm:p-6 max-w-5xl mx-auto w-full">
        <router-outlet />
      </main>

      <footer class="text-center text-[11px] text-slate-400 py-4">
        miluca · v0.1.0 · made in Perú
      </footer>
    </div>
  `,
})
export class AppShell {
  protected readonly auth = inject(AuthService);

  async logout(): Promise<void> {
    await this.auth.logout();
  }

  /** Si la imagen de avatar falla (CORS / 403 de googleusercontent),
   * oculta el <img> roto para que el fallback de iniciales no aparezca
   * a medias. El binding sigue siendo `pictureUrl` para futuros re-renders. */
  protected onAvatarError(event: Event): void {
    const img = event.target as HTMLImageElement;
    img.style.display = 'none';
    console.warn('[AppShell] avatar load failed, hiding broken image', img.src);
  }
}
