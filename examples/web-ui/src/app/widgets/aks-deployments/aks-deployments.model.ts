import { DiagnosticResponse } from '../shared/diagnostic-response.model';

export interface AksDeployment {
  name: string;
  availableReplicas: number;
  totalReplicas: number;
}

export type AksDeploymentsWidgetData = DiagnosticResponse<AksDeployment[]>;

export interface AksDeploymentContainer {
  name: string;
  image: string;
  ports: string[];
}

export interface AksCondition {
  type: string;
  status: string;
  reason: string | null;
  message: string | null;
}

export interface AksDeploymentDetail {
  name: string;
  namespace: string;
  availableReplicas: number;
  totalReplicas: number;
  readyReplicas: number;
  updatedReplicas: number;
  strategy: string;
  labels: Record<string, string>;
  selector: Record<string, string>;
  containers: AksDeploymentContainer[];
  conditions: AksCondition[];
}

export type AksDeploymentDetailWidgetData = DiagnosticResponse<AksDeploymentDetail>;
