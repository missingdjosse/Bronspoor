import { test as base } from '@playwright/test';

const backend = process.env.BRONSPOOR_E2E_BACKEND;

export function apiPath(path: string) {
  return backend ? new URL(path, backend).href : path;
}

export const test = base.extend({
  page: async ({ page }, use) => {
    if (backend) {
      await page.route('**/api/**', async (route) => {
        const { pathname, search } = new URL(route.request().url());
        const response = await route.fetch({ url: apiPath(pathname + search) });
        await route.fulfill({ response });
      });
    }
    await use(page);
  },
});

export { expect } from '@playwright/test';
