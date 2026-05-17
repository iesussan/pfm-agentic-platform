/**
 * Helper de autenticación E2E — qa-e2e@v0.1.0 T2.6.
 *
 * D6 spec §4: el JWT debe ser estructuralmente válido (3 partes con dots)
 * para que `AuthService.decodeJwtPayload()` del frontend no lo rechace
 * (parts.length !== 3). El backend test_resolver decodifica el mismo
 * payload sin validar firma.
 */

import { Page } from '@playwright/test';
import { TestUserKey, TEST_USERS, TEST_USER_EMAILS, TEST_USER_NAMES } from '../fixtures/users';

function b64UrlEncode(obj: object): string {
  return Buffer.from(JSON.stringify(obj))
    .toString('base64')
    .replace(/=+$/, '')
    .replace(/\+/g, '-')
    .replace(/\//g, '_');
}

export interface FakeJwtClaims {
  sub: string;
  email?: string;
  name?: string;
  picture?: string;
  iss?: string;
  exp?: number;
}

export function makeFakeJwt(claims: FakeJwtClaims): string {
  const header = b64UrlEncode({ alg: 'none', typ: 'JWT' });
  const payload = b64UrlEncode({
    iss: 'miluca-test',
    exp: Math.floor(Date.now() / 1000) + 3600,
    ...claims,
  });
  return `${header}.${payload}.test-signature`;
}

export function makeUserJwt(userKey: TestUserKey): string {
  return makeFakeJwt({
    sub: TEST_USERS[userKey],
    email: TEST_USER_EMAILS[userKey],
    name: TEST_USER_NAMES[userKey],
  });
}

export async function loginAs(
  page: Page,
  userKey: TestUserKey,
  options?: {
    email?: string;
    name?: string;
    picture?: string;
    provider?: 'google' | 'microsoft' | 'test';
  },
): Promise<void> {
  const token = makeFakeJwt({
    sub: TEST_USERS[userKey],
    email: options?.email ?? TEST_USER_EMAILS[userKey],
    name: options?.name ?? TEST_USER_NAMES[userKey],
    picture: options?.picture ?? '',
  });
  const provider = options?.provider ?? 'google';

  await page.addInitScript(
    ({ token, provider }) => {
      localStorage.setItem('miluca.auth.token', token);
      localStorage.setItem('miluca.auth.provider', provider);
    },
    { token, provider },
  );

  await page.goto('/app');
  await page.locator('app-app-shell').waitFor({ state: 'visible' });
}
