/**
 * Test user UUIDs reservados — qa-e2e@v0.1.0 T2.3.
 */

export const TEST_USERS = {
  userA: '11111111-1111-1111-1111-111111111111',
  userB: '22222222-2222-2222-2222-222222222222',
} as const;

export type TestUserKey = keyof typeof TEST_USERS;

export const TEST_USER_EMAILS: Record<TestUserKey, string> = {
  userA: 'test-userA@miluca.local',
  userB: 'test-userB@miluca.local',
};

export const TEST_USER_NAMES: Record<TestUserKey, string> = {
  userA: 'User Alpha',
  userB: 'User Beta',
};
