import { Injectable, signal, computed } from '@angular/core';

export interface OnboardingStep {
  type: 'modal' | 'highlight';
  /** CSS selector of the element to highlight (only for 'highlight' type) */
  targetSelector?: string;
  /** Where to place the tooltip card relative to the target. Defaults to 'auto'. */
  cardPlacement?: 'auto' | 'above' | 'below' | 'right';
  icon?: string;
  iconGradient?: string;
  title: string;
  description: string;
}

export interface OnboardingTour {
  id: string;
  steps: OnboardingStep[];
}

const STORAGE_PREFIX = 'onboarding_completed_';

@Injectable({
  providedIn: 'root',
})
export class OnboardingService {
  private readonly currentTour = signal<OnboardingTour | null>(null);
  private readonly currentStepIndex = signal(0);

  readonly active = computed(() => this.currentTour() !== null);
  readonly step = computed(() => {
    const tour = this.currentTour();
    return tour ? tour.steps[this.currentStepIndex()] ?? null : null;
  });
  readonly stepIndex = this.currentStepIndex.asReadonly();
  readonly totalSteps = computed(() => this.currentTour()?.steps.length ?? 0);

  /** Start a tour only if the user hasn't completed it yet. */
  startTour(tour: OnboardingTour): void {
    if (this.isTourCompleted(tour.id)) return;
    this.currentTour.set(tour);
    this.currentStepIndex.set(0);
  }

  /** Force-start a tour regardless of completion state (e.g. "replay tour"). */
  forceStartTour(tour: OnboardingTour): void {
    this.currentTour.set(tour);
    this.currentStepIndex.set(0);
  }

  next(): void {
    const tour = this.currentTour();
    if (!tour) return;

    const nextIdx = this.currentStepIndex() + 1;
    if (nextIdx < tour.steps.length) {
      this.currentStepIndex.set(nextIdx);
    } else {
      this.completeTour();
    }
  }

  skip(): void {
    this.completeTour();
  }

  isTourCompleted(tourId: string): boolean {
    try {
      return localStorage.getItem(STORAGE_PREFIX + tourId) === 'true';
    } catch {
      return false;
    }
  }

  resetTour(tourId: string): void {
    try {
      localStorage.removeItem(STORAGE_PREFIX + tourId);
    } catch { /* noop */ }
  }

  private completeTour(): void {
    const tour = this.currentTour();
    if (tour) {
      try {
        localStorage.setItem(STORAGE_PREFIX + tour.id, 'true');
      } catch { /* noop */ }
    }
    this.currentTour.set(null);
    this.currentStepIndex.set(0);
  }
}
