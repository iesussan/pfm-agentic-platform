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
} from '@angular/core';
import { WidgetRegistry } from './widget-registry';
import { BaseWidget } from './base-widget';
import type { WidgetAction, WidgetConfig, WidgetData } from './widget.model';

/**
 * Inline outlet that renders a single widget inside the chat message flow.
 *
 * Creates the widget component imperatively so we can subscribe to its
 * `widgetAction` output and re-emit it to the parent.
 */
@Component({
  selector: 'widget-outlet',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<ng-container #anchor />`,
})
export class WidgetOutletComponent {
  private registry = inject(WidgetRegistry);
  private destroyRef = inject(DestroyRef);

  toolType = input.required<string>();
  resultJson = input.required<string>();

  widgetAction = output<WidgetAction>();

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

      ref.instance.widgetAction.subscribe((action: WidgetAction) => {
        this.widgetAction.emit(action);
      });
    });

    this.destroyRef.onDestroy(() => this.destroyCurrent());
  }

  private destroyCurrent(): void {
    if (this.currentRef) {
      this.currentRef.destroy();
      this.currentRef = null;
    }
  }
}
