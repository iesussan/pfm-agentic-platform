import { DiagnosticResponse } from '../shared/diagnostic-response.model';

export interface AksService {
  name: string;
  type: string;
  clusterIP: string;
  externalIP: string | null;
  ports: string;
}

export type AksServicesWidgetData = DiagnosticResponse<AksService[]>;

export interface AksServicePort {
  name: string;
  port: number;
  targetPort: string;
  protocol: string;
  nodePort: number;
}

export interface AksServiceDetail {
  name: string;
  namespace: string;
  type: string;
  clusterIP: string;
  externalIPs: string[];
  ports: AksServicePort[];
  selector: Record<string, string>;
  sessionAffinity: string;
  labels: Record<string, string>;
}

export type AksServiceDetailWidgetData = DiagnosticResponse<AksServiceDetail>;
