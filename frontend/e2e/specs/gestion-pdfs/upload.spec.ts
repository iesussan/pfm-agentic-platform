/**
 * upload.spec.ts — qa-e2e@v0.1.0 T3.1
 *
 * Cubre criterios gestion-pdfs AC 2, 3, 4, 5:
 *   - PDF válido drag-drop (click flow → setInputFiles del input hidden)
 *   - non-PDF rechazado
 *   - >10MB rechazado
 *   - magic bytes inválidos
 */

import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { loginAs } from '../../helpers/auth';
import { tryUploadPdf, listPdfsViaApi, deletePdfsForUser } from '../../helpers/pdfs-api';
import { makeInvalidMagicPdf, makeLargePdf, makeNonPdf } from '../../fixtures/factories';

const SAMPLE_PDF = resolve(__dirname, '../../fixtures/pdfs/Enero2026.PDF.pdf');

test.describe('upload — gestion-pdfs AC 2-5', () => {
  test.beforeEach(async () => {
    await deletePdfsForUser('userA');
  });

  test('AC-2: PDF válido vía UI input → aparece en la lista', async ({ page }) => {
    await loginAs(page, 'userA');
    await page.goto('/app/pdfs');
    await expect(page).toHaveURL(/\/app\/pdfs$/);

    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles(SAMPLE_PDF);

    const card = page.locator('app-pdfs-list article').first();
    await expect(card).toBeVisible({ timeout: 10_000 });
    await expect(card).toContainText(/Enero 2026/);
  });

  test('AC-3: archivo .txt → backend retorna 400', async () => {
    const nonPdf = makeNonPdf();
    const resp = await tryUploadPdf('userA', nonPdf.name, nonPdf.buffer, nonPdf.mimeType);
    expect(resp.status).toBe(400);
  });

  test('AC-4: archivo > 10MB → backend retorna 413', async () => {
    const large = makeLargePdf(11);
    const resp = await tryUploadPdf('userA', large.name, large.buffer, large.mimeType);
    expect(resp.status).toBe(413);
  });

  test('AC-5: extensión .pdf sin magic bytes → backend retorna 400', async () => {
    const invalid = makeInvalidMagicPdf();
    const resp = await tryUploadPdf('userA', invalid.name, invalid.buffer, invalid.mimeType);
    expect(resp.status).toBe(400);
  });
});
