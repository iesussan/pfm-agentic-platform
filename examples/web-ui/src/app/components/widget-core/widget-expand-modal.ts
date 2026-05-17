import {
  Component,
  ChangeDetectionStrategy,
  ComponentRef,
  DestroyRef,
  ViewContainerRef,
  effect,
  inject,
  input,
  output,
  viewChild,
  signal,
} from '@angular/core';
import { WidgetRegistry } from './widget-registry';
import { BaseWidget } from './base-widget';
import type { WidgetConfig, WidgetData } from './widget.model';

/**
 * Full-screen modal that renders a widget in expanded mode.
 *
 * Receives the same `toolType` + `resultJson` as WidgetOutlet,
 * creates the widget dynamically, and sets `expanded = true`
 * so the widget can remove height constraints.
 */
@Component({
  selector: 'widget-expand-modal',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <!-- Backdrop -->
    <div
      class="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4 sm:p-8"
      (click)="onBackdropClick($event)"
      (keydown.escape)="close.emit()"
    >
      <!-- Modal container -->
      <div class="relative w-full max-w-5xl max-h-[90vh] flex flex-col rounded-2xl bg-gray-900 border border-gray-700 shadow-2xl overflow-hidden">
        <!-- Close bar -->
        <div class="flex items-center justify-between px-4 py-2 bg-gray-800 border-b border-gray-700">
          <span class="text-xs text-gray-400 font-medium uppercase tracking-wider">Expanded View</span>
          <button
            (click)="close.emit()"
            class="w-7 h-7 flex items-center justify-center rounded-lg text-gray-400 hover:text-white hover:bg-gray-700 transition-colors"
          >
            <i class="fas fa-times text-sm"></i>
          </button>
        </div>
        <!-- Widget host -->
        <div class="flex-1 overflow-auto p-4">
          <ng-container #anchor />
        </div>
      </div>
    </div>
  `,
})
export class WidgetExpandModalComponent {
  private registry = inject(WidgetRegistry);
  private destroyRef = inject(DestroyRef);

  toolType = input.required<string>();
  resultJson = input.required<string>();

  close = output<void>();

  private anchor = viewChild('anchor', { read: ViewContainerRef });
  private currentRef: ComponentRef<BaseWidget<WidgetData>> | null = null;

  constructor() {
    effect(() => {
      const container = this.anchor();
      const type = this.toolType();
      const json = this.resultJson();
      if (!container) return;

      this.destroyCurrent();

      const widgetType = this.registry.resolve(type);
      if (!widgetType) return;

      const ref = container.createComponent(widgetType);
      this.currentRef = ref;

      const config: WidgetConfig<any> = { type, data: JSON.parse(json) };
      ref.setInput('config', config);
      ref.setInput('expanded', true);
    });

    this.destroyRef.onDestroy(() => this.destroyCurrent());
  }

  protected onBackdropClick(event: MouseEvent): void {
    if (event.target === event.currentTarget) {
      this.close.emit();
    }
  }

  private destroyCurrent(): void {
    if (this.currentRef) {
      this.currentRef.destroy();
      this.currentRef = null;
    }
  }
}
