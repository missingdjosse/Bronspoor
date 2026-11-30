import { test, expect } from '@playwright/test';
import path from 'node:path';

// Opt-in live test: requires the two running servers and the generated WAV fixture.
test('real audio → Whisper → selected claim → live sources → edits → persistence', async ({
  page,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /Elk verhaal begint/ })).toBeVisible();
  const uploaded = page.waitForResponse(
    (response) => response.url().endsWith('/api/recordings') && response.status() === 202,
  );
  await page
    .getByLabel('Audiobestand kiezen')
    .setInputFiles(path.resolve('../artifacts/synthetisch-interview-nl.wav'));
  const { id } = await (await uploaded).json();
  await expect(page.getByLabel('Kies opname')).toHaveValue(id);
  await expect(page.getByText(/Transcript gereed/)).toBeVisible({ timeout: 180_000 });
  await expect(page.getByText(/Taal: Nederlands/)).toBeVisible();
  const segment = page.locator('.segment-text').filter({ hasText: /water/i }).first();
  await expect(segment).toBeVisible();
  const passageId = await segment.evaluate((element) => element.closest('article')!.id);
  const passage = page.locator(`#${passageId}`);
  const corrected = 'Bij standaardluchtdruk kookt water bij 100 graden Celsius.';
  await passage.getByRole('button', { name: 'Bewerken', exact: true }).click();
  await passage.getByLabel('Passage bewerken').fill(corrected);
  await passage.getByRole('button', { name: 'Opslaan', exact: true }).click();
  await expect(segment).toHaveText(corrected);
  // Use real mouse input across the substring, as a journalist would.
  await segment.scrollIntoViewIfNeeded();
  const points = await segment.evaluate((element) => {
    const text = element.firstChild!;
    const start = text.textContent!.toLowerCase().indexOf('water');
    const range = document.createRange();
    range.setStart(text, start);
    range.setEnd(text, text.textContent!.length);
    const rects = range.getClientRects();
    const first = rects[0];
    const last = rects[rects.length - 1];
    return {
      start: { x: first.left, y: first.top + first.height / 2 },
      end: { x: last.right, y: last.top + last.height / 2 },
    };
  });
  await page.mouse.move(points.start.x, points.start.y);
  await page.mouse.down();
  await page.mouse.move(points.end.x, points.end.y, { steps: 12 });
  await page.mouse.up();
  await page.getByRole('button', { name: 'Markeer claim' }).click();
  await expect(page.getByText('Eigen selectie')).toBeVisible();
  const suggestions = page.getByRole('button', { name: /AI-suggesties|Suggesties via regels/ });
  const usesAI = (await suggestions.innerText()).includes('AI-suggesties');
  await suggestions.click();
  await expect(suggestions).toBeEnabled({
    timeout: 130_000,
  });
  if (usesAI) {
    const aiClaim = page
      .locator('.claim-card')
      .filter({ hasText: 'AI-suggestie' })
      .filter({
        has: page.locator('.claim-text', { hasText: /water/i }),
      })
      .first();
    await expect(
      aiClaim.getByText(/^Type: (Statistisch|Historisch|Wetenschappelijk|Overig feitelijk)$/),
    ).toBeVisible();
    await aiClaim.getByText('Oorspronkelijke passage').click();
    await expect(aiClaim.locator('blockquote')).toHaveText(corrected);
  }
  const card = page.locator('.claim-card').filter({ hasText: 'Eigen selectie' }).first();
  await card
    .getByRole('textbox', { name: /Zoekterm voor claim/ })
    .fill('water boiling temperature atmospheric pressure');
  await card.getByRole('button', { name: /Zoek bronnen voor claim/ }).click();
  await expect(card.locator('.source-card').first()).toBeVisible({ timeout: 50_000 });
  await expect(card.locator('.source-title').first()).toHaveAttribute('href', /^https:\/\//);
  const source = card.locator('.source-card').first();
  await source.getByText('Waarom gevonden?').click();
  await expect(source.getByText(/Titel:|Abstract:|Wikipedia vond/)).toBeVisible();
  await source.getByRole('button', { name: 'Bewerken', exact: true }).click();
  await source.getByLabel('Notities').fill('Gecontroleerde bronbewerking.');
  await source.getByRole('button', { name: 'Opslaan' }).click();
  await expect(source.getByText(/Gecontroleerde bronbewerking/)).toBeVisible();
  await card.getByRole('button', { name: 'Bewerken & beoordelen' }).click();
  await card
    .getByLabel('Jouw notities')
    .fill('Live browsertest: bronrelevantie blijft een journalistieke beoordeling.');
  await card.getByLabel('Status', { exact: true }).selectOption('investigating');
  await card.getByRole('button', { name: 'Opslaan', exact: true }).click();
  await expect(card.getByText('In onderzoek', { exact: true })).toBeVisible();
  await page.screenshot({ path: '../artifacts/desktop-research.png', fullPage: true });
  const originalName = await page.locator('.audio-label strong').innerText();
  await page.reload();
  await expect(page.getByLabel('Kies opname')).toHaveValue(id);
  await expect(page.locator('.audio-label strong')).toHaveText(originalName);
  await expect(
    page.getByText('Live browsertest: bronrelevantie blijft een journalistieke beoordeling.'),
  ).toBeVisible();
  await expect(page.getByText(/Gecontroleerde bronbewerking/)).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: '../artifacts/mobile-research.png', fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
  expect(errors).toEqual([]);
});
