import { DiagnosticResponse } from '../shared/diagnostic-response.model';

export interface AksPod {
  name: string;
  phase: string;
  ip: string;
  restarts: number;
  containerCount: number;
}

export type AksPodsWidgetData = DiagnosticResponse<AksPod[]>;

export interface AksPodContainer {
  name: string;
  image: string;
  ready: boolean;
  restarts: number;
  state: string;
}

export interface AksCondition {
  type: string;
  status: string;
  reason: string | null;
  message: string | null;
}

export interface AksPodDetail {
  name: string;
  namespace: string;
  phase: string;
  reason: string | null;
  ip: string;
  nodeName: string;
  serviceAccount: string;
  startTime: string;
  labels: Record<string, string>;
  containers: AksPodContainer[];
  conditions: AksCondition[];
}

export type AksPodDetailWidgetData = DiagnosticResponse<AksPodDetail>;

export interface AksLogContent {
  content: string;
}

export type AksPodLogsWidgetData = DiagnosticResponse<AksLogContent>;
