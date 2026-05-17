import { Component, ChangeDetectionStrategy, inject, OnInit, afterNextRender } from '@angular/core';
import { RouterLink } from '@angular/router';
import { NavToolbarComponent } from '@app/components/common/nav-toolbar-component/nav-toolbar-component';
import { OnboardingOverlayComponent } from '@app/components/common/onboarding-overlay/onboarding-overlay';
import { OnboardingService, OnboardingTour } from '@app/services/onboarding.service';
import { AuthService } from '@app/services/auth.service';

interface AssistantCard {
  id: string;
  title: string;
  description: string;
  icon: string;
  gradient: string;
}

@Component({
  selector: 'app-home',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, NavToolbarComponent, OnboardingOverlayComponent],
  template: `
    <div class="min-h-screen bg-gray-950">
      <!-- Toolbar -->
      <app-nav-toolbar-component>
        <i class="fas fa-home"></i>
        <span>Inicio</span>
      </app-nav-toolbar-component>

      <!-- Hero Section -->
      <div class="flex flex-col items-center justify-center px-6 pt-16 pb-10">
        <div class="bg-teal-900/30 border border-teal-700/30 rounded-full px-4 py-1.5 mb-6">
          <span class="text-teal-400 text-xs font-semibold tracking-wider uppercase">Agentic Platform Engineering</span>
        </div>
        <h1 class="text-4xl md:text-5xl font-extrabold text-gray-100 text-center leading-tight mb-4">
          Bienvenido a la <span class="text-transparent bg-clip-text bg-linear-to-r from-teal-400 to-cyan-400">Plataforma</span>
        </h1>
        <p class="text-gray-400 text-center max-w-xl text-lg">
          Selecciona un asistente para comenzar una conversación con IA especializada.
        </p>
      </div>

      <!-- Cards Grid -->
      <div class="max-w-5xl mx-auto px-6 pb-20">
        <div class="grid grid-cols-1 md:grid-cols-3 gap-6">
          @for (card of cards; track card.id) {
            <a
              [routerLink]="['/app', card.id]"
              [attr.data-onboarding]="card.id"
              class="group relative bg-gray-900 border border-gray-800 rounded-2xl p-6 flex flex-col items-center text-center transition-all duration-300 hover:border-teal-500/50 hover:shadow-lg hover:shadow-teal-500/10 hover:-translate-y-1">

              <!-- Icon -->
              <div class="w-16 h-16 rounded-2xl flex items-center justify-center mb-5 transition-all duration-300 group-hover:scale-110"
                   [class]="card.gradient">
                <i [class]="card.icon + ' text-2xl text-white'"></i>
              </div>

              <!-- Title -->
              <h3 class="text-lg font-bold text-gray-100 mb-2 group-hover:text-teal-400 transition-colors">
                {{ card.title }}
              </h3>

              <!-- Description -->
              <p class="text-sm text-gray-500 leading-relaxed flex-1">
                {{ card.description }}
              </p>

              <!-- Arrow indicator -->
              <div class="mt-5 flex items-center gap-1 text-xs font-semibold text-teal-500 opacity-0 group-hover:opacity-100 transition-opacity duration-300">
                <span>Iniciar</span>
                <i class="fas fa-arrow-right text-[10px]"></i>
              </div>

              <!-- Glow effect on hover -->
              <div class="absolute inset-0 rounded-2xl bg-linear-to-b from-teal-500/5 to-transparent opacity-0 group-hover:opacity-100 transition-opacity duration-300 pointer-events-none"></div>
            </a>
          }
        </div>
      </div>
    </div>

    <app-onboarding-overlay />
  `,
})
export class HomeComponent implements OnInit {
  private readonly onboarding = inject(OnboardingService);
  private readonly auth = inject(AuthService);

  readonly cards: AssistantCard[] = [
    {
      id: 'aks',
      title: 'AKS Assistant',
      description: 'Asistente especializado en Azure Kubernetes Service para gestión de clústeres, pods y despliegues.',
      icon: 'fas fa-dharmachakra',
      gradient: 'bg-linear-to-br from-blue-600 to-indigo-700',
    },
    {
      id: 'iaac',
      title: 'IaaC Assistant',
      description: 'Asistente de Infraestructura como Código para automatización de recursos con Terraform',
      icon: 'fas fa-layer-group',
      gradient: 'bg-linear-to-br from-purple-600 to-fuchsia-700',
    },
    {
      id: 'onboarding',
      title: 'Onboarding Assistant',
      description: 'Asistente de onboarding para nuevos desarrolladores, genera tu arquetipo según el stack tecnológico.',
      icon: 'fas fa-code',
      gradient: 'bg-linear-to-br from-teal-600 to-emerald-700',
    },
  ];

  private readonly welcomeTour: OnboardingTour = {
    id: 'home-welcome',
    steps: [
      {
        type: 'modal',
        icon: 'fas fa-rocket',
        iconGradient: 'bg-linear-to-br from-teal-600 to-cyan-700',
        title: '¡Bienvenido a la Plataforma!',
        description: 'Te guiaremos por las principales funcionalidades para que puedas sacar el máximo provecho de nuestros asistentes de IA.',
      },
      ...this.cards.map(card => ({
        type: 'highlight' as const,
        targetSelector: `[data-onboarding="${card.id}"]`,
        cardPlacement: 'above' as const,
        icon: card.icon,
        iconGradient: card.gradient,
        title: card.title,
        description: card.description,
      })),
      {
        type: 'modal',
        icon: 'fas fa-check-circle',
        iconGradient: 'bg-linear-to-br from-emerald-600 to-teal-700',
        title: '¡Todo listo!',
        description: 'Ya conoces los asistentes disponibles. Selecciona cualquiera para comenzar una conversación. ¡Buena suerte!',
      },
    ],
  };

  constructor() {
    afterNextRender(() => {
      if (this.auth.isAuthenticated()) {
        this.onboarding.startTour(this.welcomeTour);
      }
    });
  }

  ngOnInit(): void {}
}
