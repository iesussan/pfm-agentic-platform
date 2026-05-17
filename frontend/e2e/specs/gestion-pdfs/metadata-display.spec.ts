/**
 * metadata-display.spec.ts — qa-e2e@v0.1.0 T3.9
 *
 * Cubre criterios gestion-pdfs AC 19, 21, 22, 23, 24:
 *   - AC-19: DB tiene period_start/end/card_last4/payment_due_date exactos (D13/D16)
 *   - AC-21: título card = mes de cierre = "Enero 2026" (D15)
 *   - AC-22: muestra "Pagas hasta: 23 feb 2026" (D16)
 *   - AC-23: renderea bcp-logo.svg local sin fetch externo (D17)
 *   - AC-24: muestra "Ciclo 26 dic 2025 - 25 ene 2026" cross-year (D18)
 */

import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { loginAs } from '../../helpers/auth';
import { deletePdfsForUser, listPdfsViaApi, uploadPdfViaApi } from '../../helpers/pdfs-api';

const SAMPLE_PDF = resolve(__dirname, '../../fixtures/pdfs/Enero2026.PDF.pdf');

test.describe('metadata display — gestion-pdfs AC 19, 21, 22, 23, 24', () => {
  test.beforeEach(async () => {
    await deletePdfsForUser('userA');
  });

  test('AC-19 (D13/D16): DB tiene valores exactos del fixture tras subir', async () => {
    const bytes = readFileSync(SAMPLE_PDF);
    await uploadPdfViaApi('userA', 'Enero2026.PDF.pdf', bytes);

    const list = await listPdfsViaApi('userA');
    expect(list.total).toBe(1);
    const pdf = list.items[0];
    expect(pdf.period_start).toBe('2025-12-26');
    expect(pdf.period_end).toBe('2026-01-25');
    expect(pdf.card_last4).toBe('7703');
    expect(pdf.payment_due_date).toBe('2026-02-23');
  });

  test('AC-21 (D15): título card = "Enero 2026" (mes de cierre, NO "Diciembre 2025")', async ({
    page,
  }) => {
    const bytes = readFileSync(SAMPLE_PDF);
    await uploadPdfViaApi('userA', 'Enero2026.PDF.pdf', bytes);

    await loginAs(page, 'userA');
    await page.locator('nav').getByRole('link', { name: /Mis PDFs/i }).click();

    const card = page.locator('app-pdfs-list article').first();
    await expect(card).toBeVisible();
    // El título es el primer <p class="font-medium"> con texto "Enero 2026" (puede tener whitespace)
    const title = card.locator('p.font-medium').first();
    await expect(title).toHaveText(/Enero 2026/);
    await expect(title).not.toHaveText(/Diciembre/);
  });

  test('AC-22 (D16): muestra "Pagas hasta: 23 feb 2026" en el card', async ({ page }) => {
    const bytes = readFileSync(SAMPLE_PDF);
    await uploadPdfViaApi('userA', 'Enero2026.PDF.pdf', bytes);

    await loginAs(page, 'userA');
    await page.locator('nav').getByRole('link', { name: /Mis PDFs/i }).click();

    const card = page.locator('app-pdfs-list article').first();
    await expect(card).toContainText(/Pagas hasta:\s*23 feb 2026/);
  });

  test('AC-23 (D17): renderea /banks/bcp-logo.svg sin fetch a wikimedia', async ({ page }) => {
    const bytes = readFileSync(SAMPLE_PDF);
    await uploadPdfViaApi('userA', 'Enero2026.PDF.pdf', bytes);

    // Spy: registrar todos los requests a hosts externos
    const externalRequests: string[] = [];
    page.on('request', (req) => {
      const url = req.url();
      if (url.includes('wikimedia') || url.includes('wikipedia')) {
        externalRequests.push(url);
      }
    });

    await loginAs(page, 'userA');
    await page.locator('nav').getByRole('link', { name: /Mis PDFs/i }).click();

    const card = page.locator('app-pdfs-list article').first();
    await expect(card).toBeVisible();

    const logo = card.locator('img[alt*="BCP"]');
    await expect(logo).toHaveAttribute('src', /\/banks\/bcp-logo\.svg/);

    expect(externalRequests).toEqual([]);
  });

  test('AC-24 (D18): muestra "Ciclo 26 dic 2025 - 25 ene 2026" con años explícitos', async ({
    page,
  }) => {
    const bytes = readFileSync(SAMPLE_PDF);
    await uploadPdfViaApi('userA', 'Enero2026.PDF.pdf', bytes);

    await loginAs(page, 'userA');
    await page.locator('nav').getByRole('link', { name: /Mis PDFs/i }).click();

    const card = page.locator('app-pdfs-list article').first();
    await expect(card).toContainText(/Ciclo 26 dic 2025 - 25 ene 2026/);
  });
});
