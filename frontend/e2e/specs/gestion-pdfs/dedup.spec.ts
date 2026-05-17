/**
 * dedup.spec.ts — qa-e2e@v0.1.0 T3.2
 *
 * Cubre criterios gestion-pdfs AC 6, 7:
 *   - re-upload mismo SHA → retorna id existente
 *   - re-upload tras delete → reactiva (status='uploaded')
 */

import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { deletePdfsForUser, listPdfsViaApi, uploadPdfViaApi } from '../../helpers/pdfs-api';

const SAMPLE_PDF = resolve(__dirname, '../../fixtures/pdfs/Enero2026.PDF.pdf');

test.describe('dedup — gestion-pdfs AC 6, 7', () => {
  test.beforeEach(async () => {
    await deletePdfsForUser('userA');
  });

  test('AC-6: re-upload mismo PDF retorna mismo id, no duplica', async () => {
    const bytes = readFileSync(SAMPLE_PDF);

    const first = await uploadPdfViaApi('userA', 'a.pdf', bytes);
    const second = await uploadPdfViaApi('userA', 'a-rename.pdf', bytes);

    expect(second.id).toBe(first.id);
    expect(second.sha256).toBe(first.sha256);

    const list = await listPdfsViaApi('userA');
    expect(list.total).toBe(1);
  });

  test('AC-7: re-upload tras delete reactiva el PDF (status=uploaded)', async () => {
    const bytes = readFileSync(SAMPLE_PDF);
    const first = await uploadPdfViaApi('userA', 'a.pdf', bytes);

    // Soft-delete via DELETE endpoint
    const delResp = await fetch(`http://localhost:8000/pdfs/${first.id}`, {
      method: 'DELETE',
      headers: {
        Authorization: `Bearer ${await (await import('../../helpers/auth')).makeUserJwt('userA')}`,
      },
    });
    expect(delResp.status).toBe(204);

    // Re-upload mismo bytes
    const reactivated = await uploadPdfViaApi('userA', 'a-back.pdf', bytes);
    expect(reactivated.id).toBe(first.id);
    expect(reactivated.status).toBe('uploaded');
    expect(reactivated.deleted_at).toBeNull();
  });
});
