/**
 * dashboard-dual-state.spec.ts — qa-e2e@v0.1.0 T3.8
 *
 * Cubre criterio gestion-pdfs AC 18 (D12 dual-state):
 *   - Estado A: sin PDFs muestra "Sube tu primer PDF"
 *   - Estado B: con PDFs muestra "Tus estados de cuenta"
 *   - Transición: borrar el único PDF vuelve a Estado A
 */

import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { loginAs } from '../../helpers/auth';
import { deletePdfsForUser, uploadPdfViaApi } from '../../helpers/pdfs-api';

const SAMPLE_PDF = resolve(__dirname, '../../fixtures/pdfs/Enero2026.PDF.pdf');

test.describe('dashboard dual-state — gestion-pdfs AC 18 / D12', () => {
  test.beforeEach(async () => {
    await deletePdfsForUser('userA');
  });

  test('Estado A: usuario sin PDFs ve "Sube tu primer PDF"', async ({ page }) => {
    await loginAs(page, 'userA');
    await expect(page.getByRole('heading', { name: /Sube tu primer PDF/i })).toBeVisible();
    // El heading de Estado B NO debe aparecer (distingue de copy "tus estados de cuenta BCP Visa")
    await expect(page.getByRole('heading', { name: /Tus estados de cuenta/i })).not.toBeVisible();
  });

  test('Estado B: usuario con PDFs ve "Tus estados de cuenta" con último período', async ({
    page,
  }) => {
    const bytes = readFileSync(SAMPLE_PDF);
    await uploadPdfViaApi('userA', 'a.pdf', bytes);

    await loginAs(page, 'userA');
    await expect(page.getByRole('heading', { name: /Tus estados de cuenta/i })).toBeVisible();
    await expect(page.getByText(/Tienes\s+1\s+PDF/i)).toBeVisible();
    await expect(page.getByText(/Enero 2026/)).toBeVisible();
    // El heading "Sube tu primer PDF" NO debe aparecer
    await expect(page.getByRole('heading', { name: /Sube tu primer PDF/i })).not.toBeVisible();
  });

  test('Transición B → A: borrar el único PDF vuelve a Estado A', async ({ page }) => {
    const bytes = readFileSync(SAMPLE_PDF);
    await uploadPdfViaApi('userA', 'a.pdf', bytes);

    await loginAs(page, 'userA');
    await expect(page.getByText(/Tus estados de cuenta/i)).toBeVisible();

    // Navegar a /app/pdfs y eliminar
    await page.locator('nav').getByRole('link', { name: /Mis PDFs/i }).click();

    // Accept the confirm() dialog
    page.once('dialog', (dialog) => dialog.accept());
    await page.locator('button[title="Eliminar"]').first().click();

    // Volver al dashboard
    await page.locator('nav').getByRole('link', { name: /Inicio/i }).click();
    await expect(page.getByText(/Sube tu primer PDF/i)).toBeVisible({ timeout: 5_000 });
  });
});
