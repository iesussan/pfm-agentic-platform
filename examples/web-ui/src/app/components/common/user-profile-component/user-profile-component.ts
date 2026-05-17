import { Component, ChangeDetectionStrategy, inject, signal, computed, ElementRef, ViewChild, input } from '@angular/core';
import { Router } from '@angular/router';
import { AuthService } from '@app/services/auth.service';

@Component({
  selector: 'app-user-profile',
  template: `
    <div class="flex justify-end">
      @if (authService.isAuthenticated()) {
        <!-- User profile dropdown -->
        <div class="relative" #profileDropdown>
          <button 
            (click)="toggleProfileDropdown()"
            [class]="profileButtonClass()"
          >
            @if (user()!.photoUrl) {
              <img [src]="user()!.photoUrl" alt="" class="w-8 h-8 rounded-full object-cover" referrerpolicy="no-referrer" />
            } @else {
              <div [class]="avatarClass()">
                {{ user()!.initials }}
              </div>
            }
            <span class="font-semibold hidden sm:inline">{{ user()!.name }}</span>
            <i class="fas fa-chevron-down text-sm transition-transform" [class.rotate-180]="isProfileDropdownOpen()"></i>
          </button>
          
          @if (isProfileDropdownOpen()) {
            <div class="absolute right-0 mt-2 w-64 bg-white rounded-lg shadow-2xl border-2 border-gray-200 overflow-hidden z-50">
              <div class="bg-linear-to-r from-teal-600 to-cyan-600 text-white p-4">
                <div class="flex items-center gap-3">
                  @if (user()!.photoUrl) {
                    <img [src]="user()!.photoUrl" alt="" class="w-12 h-12 rounded-full object-cover" referrerpolicy="no-referrer" />
                  } @else {
                    <div class="w-12 h-12 bg-white/30 rounded-full flex items-center justify-center font-bold">
                      {{ user()!.initials }}
                    </div>
                  }
                  <div class="flex-1 min-w-0">
                    <p class="font-semibold truncate">{{ user()!.name }}</p>
                    <p class="text-xs text-teal-100 truncate">{{ user()!.email }}</p>
                  </div>
                </div>
              </div>
              <div class="p-2">
                <button 
                  (click)="logout()"
                  class="w-full flex items-center gap-3 px-4 py-2 text-gray-700 hover:bg-red-50 rounded-md transition-colors duration-150 group">
                  <i class="fas fa-sign-out-alt text-red-600 group-hover:text-red-700"></i>
                  <span class="font-medium group-hover:text-red-700" i18n="@@auth-logout">Cerrar Sesión</span>
                </button>
              </div>
            </div>
          }
        </div>
      } @else {
        <!-- Not logged in — show login button -->
        <button 
          (click)="navigateToLogin()"
          [class]="loginButtonClass()"
        >
          <div [class]="badgeClass()">
            <i class="fas fa-sign-in-alt text-white" [class.text-lg]="variant() === 'light'" [class.text-base]="variant() === 'dark'"></i>
          </div>
          <div class="flex flex-col items-start">
            <span [class]="accessLabelClass()" i18n="@@auth-access">Acceso</span>
            <span [class]="portalLabelClass()" i18n="@@auth-login">Iniciar Sesión</span>
          </div>
          <i class="fas fa-arrow-right ml-2 group-hover:translate-x-1 transition-transform" [class.text-teal-600]="variant() === 'light'" [class.text-white]="variant() === 'dark'"></i>
        </button>
      }
    </div>
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: {
    '(document:click)': 'onDocumentClick($event)'
  },
  styles: []
})
export class UserProfileComponent {
  private router = inject(Router);
  protected authService = inject(AuthService);
  
  @ViewChild('profileDropdown', { read: ElementRef }) profileDropdown?: ElementRef;
  
  variant = input<'light' | 'dark'>('light');
  
  isProfileDropdownOpen = signal<boolean>(false);
  
  user = this.authService.user;
  
  loginButtonClass = computed(() => {
    const baseClasses = 'group relative flex items-center gap-3 rounded-lg transition-all duration-200 font-semibold shadow-xl hover:shadow-2xl';
    if (this.variant() === 'dark') {
      return `${baseClasses} px-4 py-2 bg-white/20 backdrop-blur-sm border-2 border-white/40 text-white hover:bg-white/30 hover:border-white/60 hover:scale-105`;
    }
    return `${baseClasses} px-5 py-3 bg-white text-teal-700 hover:bg-white/95 hover:scale-105`;
  });
  
  profileButtonClass = computed(() => {
    const baseClasses = 'flex items-center gap-3 px-4 py-2 rounded-lg transition-all duration-200 shadow-lg';
    if (this.variant() === 'dark') {
      return `${baseClasses} bg-white/20 backdrop-blur-sm border-2 border-white/40 text-white hover:bg-white/30 hover:border-white/60`;
    }
    return `${baseClasses} bg-white border-2 border-gray-200 text-gray-800 hover:bg-gray-50`;
  });
  
  avatarClass = computed(() => {
    const baseClasses = 'w-8 h-8 rounded-full flex items-center justify-center font-bold text-sm';
    if (this.variant() === 'dark') {
      return `${baseClasses} bg-white/30 text-white`;
    }
    return `${baseClasses} bg-linear-to-br from-teal-600 to-cyan-600 text-white`;
  });
  
  badgeClass = computed(() => {
    const baseClasses = 'flex items-center justify-center rounded-lg shadow-lg transition-all';
    if (this.variant() === 'dark') {
      return `${baseClasses} w-8 h-8 bg-white/30 group-hover:bg-white/40`;
    }
    return `${baseClasses} w-10 h-10 bg-linear-to-br from-teal-600 to-cyan-600 group-hover:from-teal-700 group-hover:to-cyan-700`;
  });
  
  accessLabelClass = computed(() => {
    const baseClasses = 'text-xs font-medium uppercase tracking-wider';
    if (this.variant() === 'dark') {
      return `${baseClasses} text-teal-200`;
    }
    return `${baseClasses} text-teal-600`;
  });
  
  portalLabelClass = computed(() => {
    const baseClasses = 'text-sm font-bold';
    if (this.variant() === 'dark') {
      return `${baseClasses} text-white`;
    }
    return `${baseClasses} text-gray-800`;
  });

  onDocumentClick(event: Event): void {
    const clickedInsideProfile = this.profileDropdown?.nativeElement.contains(event.target);
    
    if (!clickedInsideProfile && this.isProfileDropdownOpen()) {
      this.isProfileDropdownOpen.set(false);
    }
  }

  toggleProfileDropdown(): void {
    this.isProfileDropdownOpen.update(value => !value);
  }

  navigateToLogin(): void {
    this.router.navigate(['/login']);
  }

  async logout(): Promise<void> {
    try {
      await this.authService.logout();
    } catch (error) {
      console.error('Error during logout:', error);
    }
  }
}
