/**
 * delete.spec.ts — qa-e2e@v0.1.0 T3.5
 *
 * Cubre criterio gestion-pdfs AC 11:
 *   - DELETE oculta el PDF de la lista (soft-delete)
 */

import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { makeUserJwt } from '../../helpers/auth';
import { deletePdfsForUser, listPdfsViaApi, uploadPdfViaApi } from '../../helpers/pdfs-api';

const SAMPLE_PDF = resolve(__dirname, '../../fixtures/pdfs/Enero2026.PDF.pdf');

test.describe('delete — gestion-pdfs AC 11', () => {
  test.beforeEach(async () => {
    await deletePdfsForUser('userA');
  });

  test('AC-11: DELETE oculta el PDF de subsiguientes GET /pdfs', async () => {
    const bytes = readFileSync(SAMPLE_PDF);
    const pdf = await uploadPdfViaApi('userA', 'a.pdf', bytes);

    const before = await listPdfsViaApi('userA');
    expect(before.total).toBe(1);

    const delResp = await fetch(`http://localhost:8000/pdfs/${pdf.id}`, {
      method: 'DELETE',
      headers: { Authorization: `Bearer ${makeUserJwt('userA')}` },
    });
    expect(delResp.status).toBe(204);

    const after = await listPdfsViaApi('userA');
    expect(after.total).toBe(0);
    expect(after.items.find((p) => p.id === pdf.id)).toBeUndefined();
  });
});
