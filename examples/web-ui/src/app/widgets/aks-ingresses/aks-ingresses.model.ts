import { DiagnosticResponse } from '../shared/diagnostic-response.model';

export interface AksIngress {
  name: string;
  ingressClassName: string;
  hosts: string[];
  address: string;
}

export type AksIngressesWidgetData = DiagnosticResponse<AksIngress[]>;

export interface AksIngressPath {
  path: string;
  pathType: string;
  serviceName: string;
  servicePort: number;
}

export interface AksIngressRule {
  host: string;
  paths: AksIngressPath[];
}

export interface AksIngressTls {
  hosts: string[];
  secretName: string;
}

export interface AksIngressDetail {
  name: string;
  namespace: string;
  ingressClassName: string;
  rules: AksIngressRule[];
  tls: AksIngressTls[];
  labels: Record<string, string>;
  annotations: Record<string, string>;
}

export type AksIngressDetailWidgetData = DiagnosticResponse<AksIngressDetail>;
