import { test, expect } from '@playwright/test';
import path from 'node:path';

test.use({
  permissions: ['microphone'],
  launchOptions: {
    args: [
      '--use-fake-device-for-media-stream',
      `--use-file-for-fake-audio-capture=${path.resolve('../artifacts/synthetic-interview.wav')}`,
    ],
  },
});

test('native MediaRecorder → WAV-backed synthetic microphone → upload → real transcript', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByRole('button', { name: 'Audio opnemen', exact: true }).click();
  const stop = page.getByRole('button', { name: /Stop en transcribeer/ });
  await expect(stop).toBeVisible();
  // Record enough speech to exercise the native encoder, not only a mocked Blob.
  await expect(stop).toContainText('00:08', { timeout: 12_000 });
  await stop.click();
  await expect(page.locator('.audio-label strong')).toContainText('Opname');
  await expect(page.getByText(/Transcript gereed/)).toBeVisible({ timeout: 180_000 });
  await expect(page.locator('.segment-text').first()).toBeVisible();
  await expect(page.getByRole('button', { name: 'Audio opnemen', exact: true })).toBeVisible();
  // Remove just the recording created by this test, through the same UI.
  await page.locator('.audio-strip').getByRole('button', { name: 'Verwijderen' }).click();
  await page.locator('.notice.warning').getByRole('button', { name: 'Verwijderen' }).click();
  await expect(page.locator('.audio-strip')).toHaveCount(0);
});
