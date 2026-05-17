import { WidgetData } from '@app/components/widget-core';

/**
 * Envelope returned by every MCP tool in the noctua-mcp-server.
 * The actual payload lives in the `data` field.
 */
export interface DiagnosticResponse<T> extends WidgetData {
  resourceGroup: string;
  clusterName: string;
  namespace: string;
  data: T;
}
