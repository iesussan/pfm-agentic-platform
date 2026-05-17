/**
 * Modelos del feature `analisis-pdf-bcp-visa@v0.1.0`.
 *
 * Mapean 1-a-1 con los Pydantic models del backend (workflows.monthly_analysis.models +
 * app.analysis.schemas). Categoria L1 es enum cerrado (D6).
 */

export type AnalysisStatus = 'pending' | 'running' | 'completed' | 'failed';

export type CategoriaL1 =
  | 'Alimentación'
  | 'Restaurantes'
  | 'Salud'
  | 'Bienestar'
  | 'Transporte'
  | 'Suscripciones'
  | 'Viajes'
  | 'Hogar y servicios'
  | 'Compras'
  | 'Entretenimiento'
  | 'Educación'
  | 'Cargos bancarios'
  | 'Otros';

export type TipoOperacion = 'CONSUMO' | 'PAGO';
export type Currency = 'PEN' | 'USD';

export interface StatementHeader {
  card_last4: string;
  period_start: string;
  period_end: string;
  payment_due_date: string;
  linea_credito_soles: string;
  linea_utilizada_soles: string;
  credito_disponible_soles: string;
  pago_minimo_soles: string;
  pago_minimo_usd: string;
  pago_total_soles: string;
  pago_total_usd: string;
  tea_compras_soles: string;
  tea_compras_usd: string;
}

export interface Transaction {
  fecha_proceso: string;
  fecha_consumo: string;
  descripcion: string;
  tipo_operacion: TipoOperacion;
  monto: string;
  currency: Currency;
  merchant_normalized: string;
  city: string | null;
  categoria_l1: CategoriaL1;
  categoria_l2: string;
}

export interface CategorySpend {
  categoria_l1: CategoriaL1;
  total_soles: string;
  total_usd: string;
  n_transactions: number;
  percentage: string;
}

export interface AnalysisSummary {
  total_transactions: number;
  total_consumo_soles: string;
  total_consumo_usd: string;
  by_category_l1: CategorySpend[];
  period_start: string;
  period_end: string;
}

export interface MonthlyAnalysisPayload {
  header: StatementHeader;
  transactions: Transaction[];
  summary: AnalysisSummary;
  generated_at: string;
  model_versions: Record<string, string>;
  prompt_versions: Record<string, string>;
}

export interface AnalysisRunResponse {
  analysis_id: string;
  pdf_id: string;
  workflow_run_id: string;
  status: AnalysisStatus;
  started_at: string;
  cached: boolean;
  payload: MonthlyAnalysisPayload | null;
}

export interface AnalysisDetail {
  analysis_id: string;
  pdf_id: string;
  workflow_run_id: string;
  status: AnalysisStatus;
  started_at: string;
  completed_at: string | null;
  error_message: string | null;
  payload: MonthlyAnalysisPayload | null;
  steps: Record<string, unknown>;
}
