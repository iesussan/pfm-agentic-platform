import { DiagnosticResponse } from '../shared/diagnostic-response.model';

export interface AksNode {
  name: string;
  status: string;
  roles: string[];
  kubeletVersion: string;
  internalIP: string;
  os: string;
  architecture: string;
}

export type AksNodesWidgetData = DiagnosticResponse<AksNode[]>;

export interface AksCondition {
  type: string;
  status: string;
  reason: string | null;
  message: string | null;
}

export interface AksNodeDetail {
  name: string;
  status: string;
  roles: string[];
  kubeletVersion: string;
  internalIP: string;
  externalIP: string | null;
  os: string;
  architecture: string;
  containerRuntime: string;
  kernelVersion: string;
  allocatableCpu: string;
  allocatableMemory: string;
  capacityCpu: string;
  capacityMemory: string;
  labels: Record<string, string>;
  taints: string[];
  conditions: AksCondition[];
}

export type AksNodeDetailWidgetData = DiagnosticResponse<AksNodeDetail>;
