import { Component, input, output } from '@angular/core';
import { WidgetAction, WidgetConfig, WidgetData } from './widget.model';

/**
 * Abstract base component that every concrete widget extends.
 *
 * Follows the same pattern as ControlSolver<T> from FORM_CONTROL:
 * - The registry creates the component dynamically
 * - It injects `config` with the parsed WidgetConfig<T>
 * - The concrete widget reads `config().data` to render its UI
 */
@Component({ template: '' })
export abstract class BaseWidget<T extends WidgetData> {
  /** Injected by the WidgetFactory after creation */
  config = input.required<WidgetConfig<T>>();

  /** True when rendered inside the expand modal */
  expanded = input(false);

  /** Emits actions triggered by user interactions inside the widget */
  widgetAction = output<WidgetAction>();

  /** Helper to emit a widget action */
  protected onWidgetAction(actionId: string, payload: unknown = {}): void {
    this.widgetAction.emit({ actionId, payload });
  }
}
