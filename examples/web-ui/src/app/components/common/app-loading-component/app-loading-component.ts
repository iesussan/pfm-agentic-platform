import { Component } from '@angular/core';
import { PlatformLogoComponent } from '../platform-logo/platform-logo';

@Component({
  selector: 'app-loading',
  imports: [PlatformLogoComponent],
  templateUrl: './app-loading-component.html',
  styles: [`
    /* Animación de la barra de progreso */
    @keyframes pulse-width {
      0% { width: 20%; opacity: 0.7; }
      25% { width: 45%; opacity: 0.9; }
      50% { width: 70%; opacity: 1; }
      75% { width: 85%; opacity: 0.9; }
      100% { width: 100%; opacity: 0.8; }
    }
    
    .animate-pulse-width {
      animation: pulse-width 2.5s ease-in-out infinite;
    }

    /* Animación suave de entrada */
    :host {
      animation: fadeInUp 0.6s ease-out;
    }
    
    @keyframes fadeInUp {
      from {
        opacity: 0;
        transform: translateY(20px);
      }
      to {
        opacity: 1;
        transform: translateY(0);
      }
    }

    /* Animación del logo */
    .mx-auto {
      animation: logoGlow 3s ease-in-out infinite;
    }

    @keyframes logoGlow {
      0%, 100% { box-shadow: 0 0 20px rgba(20, 184, 166, 0.3), 0 0 30px rgba(6, 182, 212, 0.2); }
      50% { box-shadow: 0 0 30px rgba(20, 184, 166, 0.6), 0 0 40px rgba(6, 182, 212, 0.4); }
    }
  `]
})
export class LoadingComponent {
}