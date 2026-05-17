import {
  Component,
  ChangeDetectionStrategy,
  inject,
  signal,
  computed,
  effect,
  ElementRef,
  viewChild,
} from '@angular/core';
import { OnboardingService } from '@app/services/onboarding.service';

interface HighlightRect {
  top: number;
  left: number;
  width: number;
  height: number;
}

@Component({
  selector: 'app-onboarding-overlay',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (onboarding.active()) {
      <div class="fixed inset-0 z-[9999]" #overlay>

        <!-- Backdrop with cutout -->
        <svg class="absolute inset-0 w-full h-full" xmlns="http://www.w3.org/2000/svg">
          <defs>
            <mask id="onboarding-mask">
              <rect width="100%" height="100%" fill="white"/>
              @if (highlight()) {
                <rect
                  [attr.x]="highlight()!.left - 8"
                  [attr.y]="highlight()!.top - 8"
                  [attr.width]="highlight()!.width + 16"
                  [attr.height]="highlight()!.height + 16"
                  rx="16" ry="16"
                  fill="black"/>
              }
            </mask>
          </defs>
          <rect width="100%" height="100%" fill="rgba(3,7,18,0.80)" mask="url(#onboarding-mask)"/>
        </svg>

        <!-- Highlight ring -->
        @if (highlight()) {
          <div
            class="absolute rounded-2xl ring-2 ring-teal-400/60 shadow-[0_0_30px_rgba(20,184,166,0.25)] pointer-events-none transition-all duration-500 ease-out"
            [style.top.px]="highlight()!.top - 8"
            [style.left.px]="highlight()!.left - 8"
            [style.width.px]="highlight()!.width + 16"
            [style.height.px]="highlight()!.height + 16">
          </div>
        }

        <!-- Card -->
        <div
          class="absolute transition-all duration-500 ease-out"
          [style.top.px]="cardPosition().top"
          [style.left.px]="cardPosition().left"
          [class]="isModal() ? 'inset-0 flex items-center justify-center' : ''">

          <!-- Arrow (only for highlight steps) -->
          @if (!isModal() && highlight()) {
            @if (cardPlacement() === 'above') {
              <div
                class="absolute w-4 h-4 bg-gray-800 border-b-2 border-r-2 border-teal-500/50 rotate-45 -bottom-2 left-8 z-10">
              </div>
            } @else if (cardPlacement() === 'right') {
              <div
                class="absolute w-4 h-4 bg-gray-800 border-b-2 border-l-2 border-teal-500/50 rotate-45 top-8 -left-2 z-10">
              </div>
            } @else {
              <div
                class="absolute w-4 h-4 bg-gray-800 border-t-2 border-l-2 border-teal-500/50 rotate-45 -top-2 left-8 z-10">
              </div>
            }
          }

          <div class="relative w-full max-w-md bg-gray-800 border border-teal-500/30 rounded-2xl shadow-2xl shadow-teal-900/20 overflow-hidden"
               [class.animate-fade-in-up]="true">

            <!-- Gradient accent bar -->
            <div class="h-1 bg-linear-to-r from-teal-500 via-cyan-400 to-teal-500"></div>

            <div class="p-6">
              <!-- Icon -->
              @if (step()?.icon) {
                <div class="flex justify-center mb-4">
                  <div class="w-14 h-14 rounded-2xl flex items-center justify-center"
                       [class]="step()!.iconGradient ?? 'bg-linear-to-br from-teal-600 to-cyan-700'">
                    <i [class]="step()!.icon + ' text-2xl text-white'"></i>
                  </div>
                </div>
              }

              <!-- Title -->
              <h3 class="text-lg font-bold text-gray-100 text-center mb-2">
                {{ step()!.title }}
              </h3>

              <!-- Description -->
              <p class="text-sm text-gray-400 text-center leading-relaxed mb-6">
                {{ step()!.description }}
              </p>

              <!-- Progress dots -->
              <div class="flex justify-center gap-1.5 mb-5">
                @for (dot of dotsArray(); track $index) {
                  <div
                    class="h-1.5 rounded-full transition-all duration-300"
                    [class]="$index === onboarding.stepIndex()
                      ? 'w-6 bg-teal-400'
                      : $index < onboarding.stepIndex()
                        ? 'w-1.5 bg-teal-600'
                        : 'w-1.5 bg-gray-600'">
                  </div>
                }
              </div>

              <!-- Actions -->
              <div class="flex items-center justify-between">
                <button
                  (click)="onboarding.skip()"
                  class="text-xs text-gray-500 hover:text-gray-300 transition-colors cursor-pointer">
                  Omitir
                </button>

                <button
                  (click)="onboarding.next()"
                  class="px-5 py-2 bg-linear-to-r from-teal-600 to-cyan-600 hover:from-teal-500 hover:to-cyan-500 text-white text-sm font-semibold rounded-lg transition-all duration-200 shadow-lg shadow-teal-900/30 cursor-pointer">
                  {{ isLastStep() ? 'Comenzar' : 'Siguiente' }}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    }
  `,
  styles: [`
    @keyframes fadeInUp {
      from { opacity: 0; transform: translateY(12px); }
      to { opacity: 1; transform: translateY(0); }
    }
    .animate-fade-in-up {
      animation: fadeInUp 0.4s ease-out;
    }
  `],
})
export class OnboardingOverlayComponent {
  protected readonly onboarding = inject(OnboardingService);
  private readonly overlayEl = viewChild<ElementRef>('overlay');

  protected readonly step = this.onboarding.step;
  protected readonly isModal = computed(() => this.step()?.type === 'modal');
  protected readonly isLastStep = computed(
    () => this.onboarding.stepIndex() === this.onboarding.totalSteps() - 1,
  );
  protected readonly dotsArray = computed(() =>
    Array.from({ length: this.onboarding.totalSteps() }),
  );

  protected readonly highlight = signal<HighlightRect | null>(null);
  protected readonly cardPosition = signal<{ top: number; left: number }>({ top: 0, left: 0 });
  protected readonly cardPlacement = signal<'above' | 'below' | 'right'>('below');

  constructor() {
    effect(() => {
      const currentStep = this.step();
      if (!currentStep) {
        this.highlight.set(null);
        return;
      }

      if (currentStep.type === 'modal') {
        this.highlight.set(null);
        this.cardPosition.set({ top: 0, left: 0 });
        return;
      }

      // Give the DOM a tick to settle
      const placement = currentStep.cardPlacement ?? 'auto';
      requestAnimationFrame(() => this.positionHighlight(currentStep.targetSelector!, placement));
    });
  }

  private positionHighlight(selector: string, placement: 'auto' | 'above' | 'below' | 'right'): void {
    const target = document.querySelector(selector);
    if (!target) {
      this.highlight.set(null);
      this.cardPosition.set({ top: 0, left: 0 });
      return;
    }

    const rect = target.getBoundingClientRect();
    const hl: HighlightRect = {
      top: rect.top + window.scrollY,
      left: rect.left + window.scrollX,
      width: rect.width,
      height: rect.height,
    };
    this.highlight.set(hl);

    const CARD_HEIGHT_ESTIMATE = 280;
    const CARD_WIDTH_ESTIMATE = 400;
    const GAP = 20;
    const spaceBelow = window.innerHeight - rect.bottom;

    let resolvedPlacement: 'above' | 'below' | 'right';
    if (placement === 'auto') {
      resolvedPlacement = spaceBelow >= CARD_HEIGHT_ESTIMATE + GAP ? 'below' : 'above';
    } else {
      resolvedPlacement = placement;
    }

    this.cardPlacement.set(resolvedPlacement);

    let cardTop: number;
    let cardLeft: number;

    if (resolvedPlacement === 'right') {
      cardLeft = hl.left + hl.width + GAP;
      cardTop = hl.top;
      // Ensure card doesn't overflow right edge
      if (cardLeft + CARD_WIDTH_ESTIMATE > window.innerWidth) {
        cardLeft = Math.max(16, hl.left - CARD_WIDTH_ESTIMATE - GAP);
      }
    } else if (resolvedPlacement === 'above') {
      cardLeft = Math.max(16, hl.left);
      cardTop = hl.top - CARD_HEIGHT_ESTIMATE - GAP;
    } else {
      cardLeft = Math.max(16, hl.left);
      cardTop = hl.top + hl.height + GAP;
    }

    this.cardPosition.set({ top: cardTop, left: cardLeft });
  }
}
