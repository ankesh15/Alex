import { readFile } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { expect, test } from '@playwright/test';

async function signUp(page, email) {
  const password = 'Local browser fixture 123!';
  const navigation = await page.goto('/login', { waitUntil: 'domcontentloaded' });
  expect(navigation?.status()).toBe(200);
  await expect(page.getByRole('heading', { name: 'Sign in to ALEX' })).toBeVisible();
  await page.getByRole('link', { name: 'Create an account' }).click();
  await page.getByLabel('Email', { exact: true }).fill(email);
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByLabel('Confirm password', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('button', { name: 'Toggle sidebar' })).toBeVisible();
}

test('streaming, document previews, research reports, history search and owner isolation', async ({ page, browser }, testInfo) => {
  const account = randomUUID();
  await signUp(page, `alice-${account}@example.test`);
  await expect(page.getByRole('heading', { name: 'What are you exploring?' })).toBeVisible();
  if (process.env.ALEX_CAPTURE_UI) await page.screenshot({ path: testInfo.outputPath('workspace.png') });
  await page.getByRole('button', { name: 'Workspaces', exact: true }).click();
  await page.getByLabel('New workspace name').fill('Rail research');
  const workspaceResponse = page.waitForResponse(response =>
    response.url().endsWith('/api/v1/workspaces') && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Create workspace' }).click();
  const workspace = await (await workspaceResponse).json();
  await expect(page.getByLabel('Research workspace')).toHaveValue(workspace.id);
  const cleanupRoute = '**/api/v1/workspaces/cleanup';
  await page.route(cleanupRoute, route => route.fulfill({ status: 503, json: { detail: 'Cleanup temporarily unavailable.' } }));
  await page.reload();
  await expect(page.getByLabel('Research workspace')).toHaveValue(workspace.id);
  await expect(page.getByRole('alert')).toContainText('Could not check workspace file cleanup');
  await page.unroute(cleanupRoute);
  await page.getByRole('button', { name: 'Retry', exact: true }).click();
  await expect(page.getByText('Could not check workspace file cleanup', { exact: false })).toHaveCount(0);

  const chatResponse = page.waitForResponse(response =>
    response.url().endsWith('/api/v1/conversations') && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Start a new conversation' }).click();
  const chat = await (await chatResponse).json();
  const composer = page.getByRole('textbox', { name: 'Message Alex' });
  await composer.fill('This answer will be cancelled.');
  await page.getByRole('button', { name: 'Send message' }).click();
  await expect(page.getByText('First streamed text.')).toBeVisible();
  await page.getByRole('button', { name: /stop generation/i }).click();
  const historyPath = `/api/v1/conversations/${chat.id}/messages`;
  const messages = async () => (await (await page.request.get(historyPath)).json()).messages;
  expect(await messages()).toEqual([]);

  await page.getByRole('button', { name: 'Documents', exact: true }).click();
  const uploadResponse = page.waitForResponse(response => response.url().endsWith('/api/v1/documents/upload'));
  await page.locator('input[type=file]').setInputFiles({
    name: 'rail-notes.txt', mimeType: 'text/plain',
    buffer: Buffer.from('An amber fuse protects the research rail. The maintenance notes identify an amber fuse.'),
  });
  const document = await (await uploadResponse).json();
  const documentPath = `/api/v1/documents/${document.id}`;
  await expect.poll(async () => (await (await page.request.get(documentPath)).json()).status, { timeout: 60_000 }).toBe('READY');
  await page.getByLabel('Search files').fill('nothing matches');
  await expect(page.getByRole('heading', { name: 'No matching documents' })).toBeVisible();
  await page.getByLabel('Search files').fill('rail-notes');
  await page.getByLabel('Filter by status').selectOption('READY');
  await page.getByRole('button', { name: 'Preview rail-notes.txt' }).click();
  const preview = page.getByRole('dialog', { name: 'rail-notes.txt' });
  await expect(preview.getByText(/An amber fuse protects/)).toBeVisible();
  await preview.getByRole('button', { name: 'Close document preview' }).click();
  await page.getByRole('button', { name: 'Research rail-notes.txt', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Answer scope: rail-notes.txt' })).toBeVisible();

  await page.getByRole('button', { name: /answer scope:/i }).click();
  await page.getByRole('group', { name: 'Answer scope' }).getByRole('button', { name: /deep research/i }).click();
  await expect(page).toHaveURL(/\/app\/research$/);
  const publicWeb = page.getByRole('checkbox', { name: /Include public web sources/ });
  await publicWeb.check();
  await page.getByRole('button', { name: 'Research rail-notes.txt', exact: true }).click();
  await expect(page).toHaveURL(/\/app$/);
  await page.getByRole('button', { name: /Answer scope:/ }).click();
  await page.getByRole('group', { name: 'Answer scope' }).getByRole('button', { name: /deep research/i }).click();
  await expect(publicWeb).not.toBeChecked();
  await page.goBack();
  await expect(page.getByRole('button', { name: 'Answer scope: General Chat' })).toBeVisible();
  await page.goForward();
  await expect(publicWeb).not.toBeChecked();

  await composer.fill('What protects the research rail?');
  await page.getByRole('button', { name: 'Retrieval filters' }).click();
  const sectionFilter = page.getByRole('textbox', { name: 'Section', exact: true });
  await sectionFilter.fill('Working notes');
  await sectionFilter.press('Enter');
  await expect(composer).toHaveValue('What protects the research rail?');
  await sectionFilter.clear();
  await page.getByRole('button', { name: 'Send message' }).click();
  await expect(page.getByRole('heading', { name: 'Executive summary' })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole('region', { name: 'Research timeline' }).getByText('Evidence and gaps reviewed')).toBeVisible();
  const stored = await messages();
  expect(stored).toHaveLength(2);
  expect(stored[1].citations[0].document_id).toBe(document.id);
  await page.getByRole('button', { name: 'Open source S1' }).first().click();
  await expect(page.getByRole('dialog', { name: /rail-notes.txt/ })).toBeVisible();
  await page.getByRole('button', { name: 'Close source viewer' }).click();
  await page.getByRole('button', { name: 'Helpful', exact: true }).click();
  await expect(page.getByText('Saved on this device', { exact: true })).toBeVisible();
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.getByRole('button', { name: 'Copy response' }).click();
  await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toContain('An amber fuse');
  expect(stored[1].answer_version).toBeTruthy();
  await page.getByRole('button', { name: 'Regenerate answer' }).click();
  await expect.poll(async () => (await messages())[1].answer_version).not.toBe(stored[1].answer_version);
  await expect(page.getByRole('button', { name: 'Helpful', exact: true })).toHaveAttribute('aria-pressed', 'false');
  const regenerated = await messages();
  expect(regenerated).toHaveLength(2);
  expect(regenerated[1].turn_id).toBe(stored[1].turn_id);

  await page.getByRole('button', { name: 'Workspace reports' }).click();
  await page.getByRole('button', { name: 'Preview What protects the research rail?' }).click();
  const report = page.getByRole('dialog', { name: 'What protects the research rail?' });
  await expect(report.getByRole('heading', { name: 'Executive summary' })).toBeVisible();
  const download = page.waitForEvent('download');
  await report.getByRole('button', { name: 'Markdown', exact: true }).click();
  expect(await readFile(await (await download).path(), 'utf8')).toContain('rail-notes.txt');
  const pdfDownload = page.waitForEvent('download');
  await report.getByRole('button', { name: 'PDF', exact: true }).click();
  const pdf = await readFile(await (await pdfDownload).path());
  expect(pdf.subarray(0, 4).toString()).toBe('%PDF');
  await report.getByRole('button', { name: 'Close report preview' }).click();
  await page.getByLabel('Search conversations').fill('protects');
  await expect(page.getByRole('button', { name: /Actions for What protects the research rail/ })).toBeVisible();
  await page.getByRole('button', { name: /Actions for What protects the research rail/ }).click();
  await page.getByRole('button', { name: /Rename What protects the research rail/ }).click();
  await page.getByRole('dialog', { name: 'Rename conversation' }).getByLabel('Title').fill('Rail protection');
  await page.getByRole('button', { name: 'Save title' }).click();
  await page.getByLabel('Clear search').click();
  await expect(page.getByRole('button', { name: /Actions for Rail protection/ })).toBeVisible();

  await page.getByRole('button', { name: 'Documents', exact: true }).click();
  const pdfUpload = page.waitForResponse(response => response.url().endsWith('/api/v1/documents/upload'));
  const transfer = await page.evaluateHandle(bytes => {
    const data = new DataTransfer();
    data.items.add(new File([new Uint8Array(bytes)], 'rail-report.pdf', { type: 'application/pdf' }));
    return data;
  }, Array.from(pdf));
  await page.locator('.drop-zone').dispatchEvent('drop', { dataTransfer: transfer });
  await transfer.dispose();
  const pdfDocument = await (await pdfUpload).json();
  await expect.poll(async () => (await (await page.request.get(`/api/v1/documents/${pdfDocument.id}`)).json()).status,
    { timeout: 60_000 }).toBe('READY');
  await page.getByRole('button', { name: 'Preview rail-report.pdf' }).click();
  const pdfViewer = page.getByRole('dialog', { name: 'rail-report.pdf' });
  await expect(pdfViewer.getByRole('img', { name: 'PDF page 1' })).toBeVisible();
  await pdfViewer.getByRole('button', { name: 'Close source viewer' }).click();

  await page.getByRole('button', { name: 'Start a new conversation' }).click();
  await expect(page.getByText('Conversation created.', { exact: true })).toBeVisible();
  await composer.fill('Draft for this conversation only.');
  await page.getByRole('button', { name: 'Documents', exact: true }).click();
  await page.getByLabel('Library range').selectOption('workspace');
  await page.getByRole('button', { name: 'Research rail-notes.txt', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Answer scope: rail-notes.txt' })).toBeVisible();
  await expect(composer).toHaveValue('');

  const isolated = await browser.newContext();
  try {
    const bob = await isolated.newPage();
    await signUp(bob, `bob-${account}@example.test`);
    for (const path of [historyPath, `${documentPath}?preview=true`, `/api/v1/workspaces/${workspace.id}/reports`]) {
      expect((await bob.request.get(path)).status()).toBe(404);
    }
  } finally { await isolated.close(); }
});

test('editing the next draft while the first conversation is created preserves it', async ({ page }) => {
  await signUp(page, `draft-${randomUUID()}@example.test`);
  let allowCreate;
  const createGate = new Promise(resolve => { allowCreate = resolve; });
  await page.route('**/api/v1/conversations', async route => {
    if (route.request().method() === 'POST') await createGate;
    await route.continue();
  });
  const composer = page.getByRole('textbox', { name: 'Message Alex' });
  const creating = page.waitForRequest(request => request.url().endsWith('/api/v1/conversations') && request.method() === 'POST');
  await composer.fill('Start the conversation.');
  await page.getByRole('button', { name: 'Send message' }).click();
  await creating;
  try { await composer.fill('A separate follow-up.'); }
  finally { allowCreate(); }
  await expect(page.getByText('First streamed text.')).toBeVisible();
  await expect(composer).toHaveValue('A separate follow-up.');
  await page.getByRole('button', { name: 'Stop generation' }).click();
});

test('public routes and mobile drawers, keyboard navigation, and theme persistence', async ({ page }, testInfo) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Research you can trace.', exact: true })).toBeVisible();
  for (const [name, width, height] of [['desktop', 1440, 1000], ['tablet', 834, 1194], ['mobile', 390, 844]]) {
    await page.setViewportSize({ width, height });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    if (process.env.ALEX_CAPTURE_UI) {
      await page.evaluate(() => document.fonts.ready);
      await page.screenshot({ path: testInfo.outputPath(`landing-${name}.png`), fullPage: true });
    }
  }
  await page.setViewportSize({ width: 320, height: 720 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  await page.setViewportSize({ width: 390, height: 844 });

  await page.getByRole('link', { name: 'See how it works' }).press('Enter');
  await expect(page).toHaveURL(/#how-it-works$/);
  await expect(page.getByRole('heading', { name: 'How it works' })).toBeInViewport();
  await page.getByRole('link', { name: 'Read sample source 1' }).click();
  await expect(page).toHaveURL(/#sample-source$/);
  await expect(page.getByRole('complementary', { name: 'Sample source 1' })).toBeInViewport();

  await page.getByRole('link', { name: 'Sign in', exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole('heading', { name: 'Sign in to ALEX' })).toBeVisible();
  await page.goto('/');
  await page.getByRole('navigation', { name: 'Account' }).getByRole('link', { name: 'Create an account' }).click();
  await expect(page).toHaveURL(/\/register$/);
  await expect(page.getByRole('heading', { name: 'Create your account' })).toBeVisible();

  await page.goto('/missing');
  await expect(page.getByRole('heading', { name: 'Page not found' })).toBeVisible();
  await page.getByRole('link', { name: 'Back to home' }).click();
  await expect(page).toHaveURL(/\/$/);
  await signUp(page, `mobile-${randomUUID()}@example.test`);
  await page.goto('/');
  await expect(page.getByRole('link', { name: 'Open workspace', exact: true })).toHaveCount(3);
  await expect(page.getByRole('link', { name: 'Sign in', exact: true })).toHaveCount(0);
  await page.getByRole('navigation', { name: 'Account' }).getByRole('link', { name: 'Open workspace' }).click();
  await expect(page).toHaveURL(/\/app$/);

  await page.getByRole('button', { name: 'Toggle sidebar' }).click();
  await expect(page.getByRole('dialog', { name: 'Workspace sidebar' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('button', { name: 'Toggle sidebar' })).toBeFocused();
  await page.keyboard.press('Control+k');
  await expect(page.getByRole('searchbox', { name: 'Search conversations' })).toBeFocused();
  await page.getByLabel('Account menu').click();
  await page.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.getByRole('button', { name: 'Dark' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.reload();
  await expect(page.getByRole('button', { name: 'Dark' })).toHaveAttribute('aria-pressed', 'true');
  if (process.env.ALEX_CAPTURE_UI) await page.screenshot({ path: testInfo.outputPath('settings-dark.png') });
  await page.getByRole('button', { name: 'Light' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');

  await page.setViewportSize({ width: 834, height: 1194 });
  await page.getByRole('button', { name: 'Start a new conversation' }).click();
  await page.getByRole('button', { name: 'Toggle sources' }).click();
  await expect(page.getByRole('dialog', { name: 'Sources' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('button', { name: 'Toggle sources' })).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(834);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  if (process.env.ALEX_CAPTURE_UI) {
    await page.getByRole('heading', { name: 'What are you exploring?' }).waitFor();
    await page.screenshot({ path: testInfo.outputPath('workspace-mobile.png') });
  }
});
