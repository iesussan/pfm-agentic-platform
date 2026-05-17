/**
 * Global teardown — qa-e2e@v0.1.0 T2.9.
 */

import { TEST_USERS } from './fixtures/users';
import { deletePdfsForUser } from './helpers/pdfs-api';

async function globalTeardown(): Promise<void> {
  console.log('[global-teardown] Limpiando test users...');
  for (const key of Object.keys(TEST_USERS) as Array<keyof typeof TEST_USERS>) {
    try {
      await deletePdfsForUser(key);
      console.log(`  ✓ ${key}`);
    } catch (err) {
      console.warn(`  ! ${key} cleanup failed (ignored): ${(err as Error).message}`);
    }
  }
  console.log('[global-teardown] Listo.');
}

export default globalTeardown;
