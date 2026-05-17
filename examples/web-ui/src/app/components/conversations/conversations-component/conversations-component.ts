import { Component, ChangeDetectionStrategy, signal, computed, inject, afterNextRender, DestroyRef } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { ConversationsListComponent } from '@app/components/conversations/conversations-list-component/conversations-list-component';
import { NavToolbarComponent } from '@app/components/common/nav-toolbar-component/nav-toolbar-component';
import { PlatformLogoComponent } from '@app/components/common/platform-logo/platform-logo';
import { OnboardingOverlayComponent } from '@app/components/common/onboarding-overlay/onboarding-overlay';
import { OnboardingService, OnboardingTour } from '@app/services/onboarding.service';
import { AuthService } from '@app/services/auth.service';
import { RouterModule } from '@angular/router';

@Component({
  selector: 'app-conversations',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ConversationsListComponent, RouterModule, NavToolbarComponent, PlatformLogoComponent, OnboardingOverlayComponent],
  templateUrl: './conversations-component.html'
})
export class ConversationsComponent {
  private route = inject(ActivatedRoute);
  private onboarding = inject(OnboardingService);
  private auth = inject(AuthService);
  private destroyRef = inject(DestroyRef);

  private mdQuery = window.matchMedia('(min-width: 768px)');
  drawerOpen = signal(this.mdQuery.matches);

  assistantBasePath = computed(() => {
    const assistantId = this.route.snapshot.paramMap.get('assistantId') ?? '';
    return `/app/${assistantId}`;
  });

  private readonly conversationsTour: OnboardingTour = {
    id: 'conversations-welcome',
    steps: [
      {
        type: 'modal',
        icon: 'fas fa-comments',
        iconGradient: 'bg-linear-to-br from-teal-600 to-cyan-700',
        title: '¡Bienvenido al Chat!',
        description: 'Aquí podrás conversar con tu asistente de IA. Te mostraremos las áreas principales para que te orientes rápidamente.',
      },
      {
        type: 'highlight',
        targetSelector: '[data-onboarding="new-conversation"]',
        cardPlacement: 'below',
        icon: 'fas fa-plus-circle',
        iconGradient: 'bg-linear-to-br from-teal-600 to-cyan-700',
        title: 'Nueva Conversación',
        description: 'Haz clic aquí para iniciar una nueva conversación con el asistente. Cada conversación se guarda automáticamente.',
      },
      {
        type: 'highlight',
        targetSelector: '[data-onboarding="conversations-list"]',
        cardPlacement: 'right',
        icon: 'fas fa-list',
        iconGradient: 'bg-linear-to-br from-blue-600 to-indigo-700',
        title: 'Historial de Conversaciones',
        description: 'Aquí se listan todas tus conversaciones anteriores. Selecciona cualquiera para retomarla donde la dejaste.',
      },
      {
        type: 'highlight',
        targetSelector: '[data-onboarding="chat-input"]',
        cardPlacement: 'above',
        icon: 'fas fa-paper-plane',
        iconGradient: 'bg-linear-to-br from-purple-600 to-fuchsia-700',
        title: 'Área de Mensajes',
        description: 'Escribe tu mensaje aquí y presiona Enter para enviarlo. El asistente responderá en tiempo real con streaming.',
      },
      {
        type: 'modal',
        icon: 'fas fa-check-circle',
        iconGradient: 'bg-linear-to-br from-emerald-600 to-teal-700',
        title: '¡Listo para conversar!',
        description: 'Ya conoces las herramientas principales. Escribe tu primer mensaje para comenzar. ¡Buena suerte!',
      },
    ],
  };

  constructor() {
    const onBreakpointChange = (e: MediaQueryListEvent) => {
      if (!e.matches) {
        this.drawerOpen.set(false);
      }
    };
    this.mdQuery.addEventListener('change', onBreakpointChange);
    this.destroyRef.onDestroy(() => this.mdQuery.removeEventListener('change', onBreakpointChange));

    afterNextRender(() => {
      if (this.auth.isAuthenticated()) {
        this.onboarding.startTour(this.conversationsTour);
      }
    });
  }

  toggleDrawer(): void {
    this.drawerOpen.update(v => !v);
  }
}
