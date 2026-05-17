import { DiagnosticResponse } from '../shared/diagnostic-response.model';

export interface AksCertificate {
  name: string;
  namespace: string;
  type: string;
  domains: string[];
  issuer: string;
  subject: string;
  notBefore: string;
  notAfter: string;
  isExpired: boolean;
  daysUntilExpiration: number;
  serialNumber: string;
  signatureAlgorithm: string;
  parseError: boolean;
  errorMessage: string | null;
}

export type AksCertificatesWidgetData = DiagnosticResponse<AksCertificate[]>;
export type AksCertificateDetailWidgetData = DiagnosticResponse<AksCertificate>;
