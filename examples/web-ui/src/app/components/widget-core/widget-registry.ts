import { Injectable, Type } from '@angular/core';
import { BaseWidget } from './base-widget';
import { WidgetData } from './widget.model';

/**
 * Central map that resolves a tool type string → concrete widget component.
 *
 * Analogous to JsonControlRegistry.controlSolvers from FORM_CONTROL.
 *
 * Usage:
 *   registry.register('listAksDeployments', AksDeploymentsWidget);
 *   const comp = registry.resolve('listAksDeployments');
 */
@Injectable({ providedIn: 'root' })
export class WidgetRegistry {
  private readonly widgets = new Map<string, Type<BaseWidget<WidgetData>>>();

  register(toolType: string, component: Type<BaseWidget<any>>): void {
    this.widgets.set(toolType, component);
  }

  resolve(toolType: string): Type<BaseWidget<WidgetData>> | undefined {
    return this.widgets.get(toolType);
  }

  has(toolType: string): boolean {
    return this.widgets.has(toolType);
  }

  /** Returns all registered tool type keys (useful for showcase). */
  keys(): string[] {
    return [...this.widgets.keys()];
  }
}
