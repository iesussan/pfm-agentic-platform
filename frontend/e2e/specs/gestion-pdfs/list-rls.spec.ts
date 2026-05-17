/**
 * list-rls.spec.ts — qa-e2e@v0.1.0 T3.3
 *
 * Cubre criterios gestion-pdfs AC 8, 9:
 *   - userA NO ve PDFs de userB
 *   - userA pide pdf de userB → 404
 */

import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { makeUserJwt } from '../../helpers/auth';
import { deletePdfsForUser, listPdfsViaApi, uploadPdfViaApi } from '../../helpers/pdfs-api';

const SAMPLE_PDF = resolve(__dirname, '../../fixtures/pdfs/Enero2026.PDF.pdf');

test.describe('RLS — gestion-pdfs AC 8, 9', () => {
  test.beforeEach(async () => {
    await deletePdfsForUser('userA');
    await deletePdfsForUser('userB');
  });

  test('AC-8: userA no ve PDFs de userB', async () => {
    const bytes = readFileSync(SAMPLE_PDF);
    await uploadPdfViaApi('userB', 'b.pdf', bytes);

    const listA = await listPdfsViaApi('userA');
    expect(listA.total).toBe(0);
    expect(listA.items).toHaveLength(0);

    const listB = await listPdfsViaApi('userB');
    expect(listB.total).toBe(1);
  });

  test('AC-9: userA pide pdf_id de userB → 404', async () => {
    const bytes = readFileSync(SAMPLE_PDF);
    const pdfB = await uploadPdfViaApi('userB', 'b.pdf', bytes);

    const resp = await fetch(`http://localhost:8000/pdfs/${pdfB.id}`, {
      headers: { Authorization: `Bearer ${makeUserJwt('userA')}` },
    });
    expect(resp.status).toBe(404);
  });
});
