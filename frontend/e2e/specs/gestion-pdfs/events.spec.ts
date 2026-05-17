/**
 * events.spec.ts — qa-e2e@v0.1.0 T3.7
 *
 * Cubre criterio gestion-pdfs AC 15:
 *   - pdf-uploaded event refresca dashboard sin reload
 */

import { expect, test } from '@playwright/test';
import { resolve } from 'node:path';
import { loginAs } from '../../helpers/auth';
import { deletePdfsForUser } from '../../helpers/pdfs-api';

const SAMPLE_PDF = resolve(__dirname, '../../fixtures/pdfs/Enero2026.PDF.pdf');

test.describe('events — gestion-pdfs AC 15', () => {
  test.beforeEach(async () => {
    await deletePdfsForUser('userA');
  });

  test('AC-15: upload en /app/pdfs actualiza dashboard /app sin reload', async ({ page }) => {
    await loginAs(page, 'userA');

    // 1. Dashboard estado A (sin PDFs)
    await expect(page.getByText(/Sube tu primer PDF/i)).toBeVisible();

    // 2. Navegar a /app/pdfs y subir
    await page.locator('nav').getByRole('link', { name: /Mis PDFs/i }).click();
    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles(SAMPLE_PDF);
    await expect(page.locator('app-pdfs-list article').first()).toBeVisible({
      timeout: 10_000,
    });

    // 3. Volver al dashboard SIN reload (sólo nav click)
    await page.locator('nav').getByRole('link', { name: /Inicio/i }).click();
    await expect(page).toHaveURL(/\/app$/);

    // 4. Estado B visible (ApplicationEventRegistry emite pdf-uploaded → dashboard refetches)
    await expect(page.getByText(/Tus estados de cuenta/i)).toBeVisible({ timeout: 5_000 });
    await expect(page.getByText(/Enero 2026/)).toBeVisible();
  });
});
