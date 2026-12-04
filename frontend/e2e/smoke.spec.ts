import { expect, test } from '@playwright/test';

test('frontend reaches the backend health endpoint through the dev proxy', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByTestId('health-status')).toHaveText('Backend OK');
});
