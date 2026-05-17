/**
 * Global setup — qa-e2e@v0.1.0 T2.8.
 */

import { TEST_USERS } from './fixtures/users';
import { deletePdfsForUser } from './helpers/pdfs-api';

const API_BASE = process.env.MILUCA_API_BASE ?? 'http://localhost:8000';
const FRONT_BASE = process.env.MILUCA_FRONT_BASE ?? 'http://localhost:4200';

async function assertBackendUp(): Promise<void> {
  const resp = await fetch(`${API_BASE}/health/readiness`).catch(() => null);
  if (!resp || !resp.ok) {
    throw new Error(
      `❌ Backend no responde en ${API_BASE}/health/readiness. ` +
        `Arrancalo con: cd backend/src && MILUCA_CONFIG_PATH=config/playwright.toml uv run uvicorn framework.api.server:app`,
    );
  }
}

async function assertFrontendUp(): Promise<void> {
  const resp = await fetch(FRONT_BASE).catch(() => null);
  if (!resp || !resp.ok) {
    throw new Error(
      `❌ Frontend no responde en ${FRONT_BASE}. ` +
        `Arrancalo con: cd frontend && npx ng serve --port 4200 --host 127.0.0.1`,
    );
  }
}

async function assertTestResolverActive(): Promise<void> {
  const resp = await fetch(`${API_BASE}/pdfs/_test/cleanup`, {
    method: 'POST',
    headers: { Authorization: 'Bearer probe' },
  });
  if (resp.status === 404) {
    throw new Error(
      '❌ Backend NO está usando test resolver. Endpoint _test/cleanup → 404. ' +
        'Re-arrancá el backend con MILUCA_CONFIG_PATH=config/playwright.toml.',
    );
  }
  if (resp.status !== 401 && resp.status !== 204) {
    throw new Error(
      `❌ Respuesta inesperada del probe: HTTP ${resp.status}. Esperado 401 con test resolver activo.`,
    );
  }
}

async function cleanupTestUsers(): Promise<void> {
  for (const key of Object.keys(TEST_USERS) as Array<keyof typeof TEST_USERS>) {
    try {
      await deletePdfsForUser(key);
    } catch (err) {
      console.warn(`[global-setup] cleanup of ${key} returned: ${(err as Error).message}`);
    }
  }
}

async function globalSetup(): Promise<void> {
  console.log('[global-setup] Validando pre-requisitos...');
  await assertBackendUp();
  console.log(`  ✓ Backend OK (${API_BASE})`);
  await assertFrontendUp();
  console.log(`  ✓ Frontend OK (${FRONT_BASE})`);
  await assertTestResolverActive();
  console.log('  ✓ Test resolver activo');
  await cleanupTestUsers();
  console.log(`  ✓ Test users limpios: ${Object.keys(TEST_USERS).join(', ')}`);
  console.log('[global-setup] Listo.');
}

export default globalSetup;
