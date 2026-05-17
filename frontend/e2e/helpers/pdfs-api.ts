/**
 * Helpers HTTP para setup/teardown — qa-e2e@v0.1.0 T2.7.
 */

import { TestUserKey } from '../fixtures/users';
import { makeUserJwt } from './auth';

const API_BASE = process.env.MILUCA_API_BASE ?? 'http://localhost:8000';

interface PdfDetail {
  id: string;
  bank: string;
  card_type: string;
  card_last4: string | null;
  period_start: string | null;
  period_end: string | null;
  payment_due_date: string | null;
  status: string;
  uploaded_at: string;
  original_name: string;
  sha256: string;
  size_bytes: number;
  blob_path: string;
}

interface PdfList {
  items: PdfDetail[];
  total: number;
  limit: number;
  offset: number;
}

function authHeader(userKey: TestUserKey): { Authorization: string } {
  return { Authorization: `Bearer ${makeUserJwt(userKey)}` };
}

export async function uploadPdfViaApi(
  userKey: TestUserKey,
  filename: string,
  contents: Buffer,
  mimeType: string = 'application/pdf',
): Promise<PdfDetail> {
  const form = new FormData();
  const blob = new Blob([contents], { type: mimeType });
  form.append('file', blob, filename);
  const resp = await fetch(`${API_BASE}/pdfs`, {
    method: 'POST',
    headers: authHeader(userKey),
    body: form,
  });
  if (!resp.ok) {
    const body = await resp.text();
    throw new Error(`uploadPdfViaApi failed: ${resp.status} ${body}`);
  }
  return (await resp.json()) as PdfDetail;
}

export async function tryUploadPdf(
  userKey: TestUserKey,
  filename: string,
  contents: Buffer,
  mimeType: string,
): Promise<Response> {
  const form = new FormData();
  const blob = new Blob([contents], { type: mimeType });
  form.append('file', blob, filename);
  return fetch(`${API_BASE}/pdfs`, {
    method: 'POST',
    headers: authHeader(userKey),
    body: form,
  });
}

export async function listPdfsViaApi(userKey: TestUserKey): Promise<PdfList> {
  const resp = await fetch(`${API_BASE}/pdfs`, { headers: authHeader(userKey) });
  if (!resp.ok) throw new Error(`listPdfsViaApi failed: ${resp.status}`);
  return (await resp.json()) as PdfList;
}

export async function deletePdfsForUser(userKey: TestUserKey): Promise<void> {
  const resp = await fetch(`${API_BASE}/pdfs/_test/cleanup`, {
    method: 'POST',
    headers: authHeader(userKey),
  });
  if (resp.status === 404) {
    throw new Error(
      'deletePdfsForUser: endpoint _test/cleanup returned 404. ' +
        'Backend probablemente no tiene MILUCA_CONFIG_PATH=config/playwright.toml.',
    );
  }
  if (!resp.ok && resp.status !== 204) {
    throw new Error(`deletePdfsForUser failed: ${resp.status} ${await resp.text()}`);
  }
}
