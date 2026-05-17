/**
 * Marker interface: every widget data type extends this.
 */
export interface WidgetData {}

/**
 * Descriptor that travels inside an SSE tool_result event.
 * `type` acts as discriminator for the WidgetRegistry.
 * `data` is the deserialised result (T).
 */
export interface WidgetConfig<T extends WidgetData> {
  type: string;
  data: T;
}

/**
 * Payload emitted by a widget when the user triggers an action.
 */
export interface WidgetAction {
  actionId: string;
  payload: unknown;
}
