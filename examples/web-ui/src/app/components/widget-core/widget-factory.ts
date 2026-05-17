import { ComponentRef, Injectable, ViewContainerRef, inject } from '@angular/core';
import { WidgetRegistry } from './widget-registry';
import { BaseWidget } from './base-widget';
import { WidgetConfig, WidgetData } from './widget.model';

/**
 * Creates widget component instances and inserts them into a ViewContainerRef.
 *
 * Analogous to the renderControls() loop inside JsonControlRegistry:
 *  1. Look up the component type in the WidgetRegistry
 *  2. Create the component dynamically
 *  3. Set the `config` input with the parsed data
 */
@Injectable({ providedIn: 'root' })
export class WidgetFactory {
  private registry = inject(WidgetRegistry);

  /**
   * Build a widget from an SSE tool_result payload and append it to a container.
   *
   * @param toolType  - tool type string (e.g. 'listAksDeployments')
   * @param resultJson - the raw `result` string from the SSE event (JSON-escaped)
   * @param container  - Angular ViewContainerRef where the widget will be rendered
   * @returns the ComponentRef, or null if no widget is registered for `toolType`
   */
  create(
    toolType: string,
    resultJson: string,
    container: ViewContainerRef,
  ): ComponentRef<BaseWidget<WidgetData>> | null {
    const widgetType = this.registry.resolve(toolType);
    if (!widgetType) return null;

    const data = JSON.parse(resultJson);
    const config: WidgetConfig<WidgetData> = { type: toolType, data };

    const ref = container.createComponent(widgetType);
    ref.setInput('config', config);
    return ref;
  }
}
