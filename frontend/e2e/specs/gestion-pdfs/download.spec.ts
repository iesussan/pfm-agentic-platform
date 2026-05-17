/**
 * download.spec.ts — qa-e2e@v0.1.0 T3.4
 *
 * Cubre criterio gestion-pdfs AC 10:
 *   - URL SAS descarga el PDF original con bytes idénticos al fixture
 */

import { expect, test } from '@playwright/test';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { makeUserJwt } from '../../helpers/auth';
import { deletePdfsForUser, uploadPdfViaApi } from '../../helpers/pdfs-api';

const SAMPLE_PDF = resolve(__dirname, '../../fixtures/pdfs/Enero2026.PDF.pdf');

function sha256(buf: Buffer): string {
  return createHash('sha256').update(buf).digest('hex');
}

test.describe('download — gestion-pdfs AC 10', () => {
  test.beforeEach(async () => {
    await deletePdfsForUser('userA');
  });

  test('AC-10: URL SAS retorna el PDF con bytes idénticos al fixture', async () => {
    const original = readFileSync(SAMPLE_PDF);
    const pdf = await uploadPdfViaApi('userA', 'original.pdf', original);

    const urlResp = await fetch(`http://localhost:8000/pdfs/${pdf.id}/download`, {
      headers: { Authorization: `Bearer ${makeUserJwt('userA')}` },
    });
    expect(urlResp.status).toBe(200);
    const info = (await urlResp.json()) as { url: string; expires_at: string; ttl_seconds: number };
    expect(info.url).toMatch(/^http/);
    expect(info.ttl_seconds).toBeLessThanOrEqual(300);

    const blobResp = await fetch(info.url);
    expect(blobResp.status).toBe(200);
    const downloaded = Buffer.from(await blobResp.arrayBuffer());

    expect(sha256(downloaded)).toBe(sha256(original));
  });
});
