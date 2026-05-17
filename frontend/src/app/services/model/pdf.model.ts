export type PdfStatus = 'uploaded' | 'analyzing' | 'analyzed' | 'failed' | 'deleted';

export interface PdfSummary {
  id: string;
  bank: string;
  card_type: string;
  card_last4: string | null;
  period_start: string | null;
  period_end: string | null;
  payment_due_date: string | null;
  status: PdfStatus;
  uploaded_at: string;
  original_name: string;
}

export interface PdfDetail extends PdfSummary {
  sha256: string;
  size_bytes: number;
  blob_path: string;
  analyzed_at: string | null;
  deleted_at: string | null;
}

export interface PdfList {
  items: PdfSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface PdfDownloadUrl {
  url: string;
  expires_at: string;
  ttl_seconds: number;
}
