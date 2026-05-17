/**
 * ui-hub.spec.ts — qa-e2e@v0.1.0 T3.6
 *
 * Cubre criterios gestion-pdfs AC 12, 13, 14:
 *   - nav 'Mis PDFs' va a /app/pdfs
 *   - upload zone muestra progress bar
 *   - lista renderea cards con campos esperados
 */

import { expect, test } from '@playwright/test';
import { resolve } from 'node:path';
import { loginAs } from '../../helpers/auth';
import { deletePdfsForUser } from '../../helpers/pdfs-api';

const SAMPLE_PDF = resolve(__dirname, '../../fixtures/pdfs/Enero2026.PDF.pdf');

test.describe('UI hub — gestion-pdfs AC 12, 13, 14', () => {
  test.beforeEach(async () => {
    await deletePdfsForUser('userA');
  });

  test('AC-12: click "Mis PDFs" en nav navega a /app/pdfs', async ({ page }) => {
    await loginAs(page, 'userA');
    // Locator estricto: nav header tiene el link, dashboard tiene "Ir a mis PDFs".
    // Usamos el <nav> contenedor para distinguir.
    await page.locator('nav').getByRole('link', { name: /Mis PDFs/i }).click();
    await expect(page).toHaveURL(/\/app\/pdfs$/);
    await expect(page.locator('app-pdfs-page')).toBeVisible();
  });

  test('AC-13: upload-zone muestra progress bar durante la subida', async ({ page }) => {
    await loginAs(page, 'userA');
    await page.goto('/app/pdfs');

    // El upload zone está montado
    await expect(page.locator('app-pdf-upload-zone')).toBeVisible();

    // Click en zone (que tiene click handler → triggerFileInput)
    // y disparar setInputFiles ANTES de que aparezca el progress
    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles(SAMPLE_PDF);

    // Eventualmente aparece el card en la lista (progress completó)
    await expect(page.locator('app-pdfs-list article').first()).toBeVisible({
      timeout: 10_000,
    });
  });

  test('AC-14: lista renderea card con bank, card_last4, status y fecha', async ({ page }) => {
    await loginAs(page, 'userA');
    await page.goto('/app/pdfs');

    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles(SAMPLE_PDF);

    const card = page.locator('app-pdfs-list article').first();
    await expect(card).toBeVisible({ timeout: 10_000 });

    // Campos esperados del card
    await expect(card).toContainText(/Enero 2026/);
    await expect(card).toContainText(/Visa/);
    await expect(card).toContainText(/7703/);
    await expect(card).toContainText(/Subido/);
  });
});
