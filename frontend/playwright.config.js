import { defineConfig } from '@playwright/test';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const python = process.env.ALEX_E2E_PYTHON || 'python';
const databaseUrl = process.env.ALEX_E2E_DATABASE_URL || 'postgresql://postgres:postgrespassword@127.0.0.1:5432/alex_memory_test_ci';
if (!/^alex_memory_test/.test(new URL(databaseUrl).pathname.slice(1))) {
  throw new Error('Use a disposable PostgreSQL database named alex_memory_test* for browser tests.');
}

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  timeout: 90_000,
  use: {
    baseURL: 'http://127.0.0.1:15173',
    viewport: { width: 1366, height: 900 },
    actionTimeout: 10_000,
    trace: 'retain-on-failure',
    launchOptions: { executablePath: process.env.ALEX_E2E_CHROMIUM },
  },
  webServer: [
    {
      cwd: '..',
      command: `"${python}" -m uvicorn e2e_model:app --app-dir tests --host 127.0.0.1 --port 18001 --no-access-log`,
      url: 'http://127.0.0.1:18001/health',
    },
    {
      cwd: '..',
      command: `"${python}" -m app.core.migrate && "${python}" -m uvicorn app.api.main:app --host 127.0.0.1 --port 18000 --no-access-log`,
      url: 'http://127.0.0.1:18000/health',
      timeout: 120_000,
      env: {
        APP_ENV: 'test',
        DATABASE_URL: databaseUrl,
        MIGRATION_DATABASE_URL: '',
        ALLOWED_ORIGINS: 'http://127.0.0.1:15173',
        SESSION_COOKIE_SECURE: 'false',
        SESSION_COOKIE_SAMESITE: 'lax',
        STORAGE_DIR: mkdtempSync(join(tmpdir(), 'alex-browser-files-')),
        LLM_PROVIDER: 'compatible',
        COMPATIBLE_LLM_URL: 'http://127.0.0.1:18001/v1',
        COMPATIBLE_LLM_MODEL: 'browser-test',
        COMPATIBLE_LLM_KEY: '',
        WEB_SEARCH_PROVIDER: 'disabled',
        DOCUMENT_WORKER_ENABLED: 'true',
        RAG_SIMILARITY_THRESHOLD: '0.8',
      },
    },
    {
      command: 'npm run build -- --outDir node_modules/.alex-e2e-dist && '
        + 'npm run preview -- --outDir node_modules/.alex-e2e-dist --host 127.0.0.1 --port 15173 --strictPort',
      url: 'http://127.0.0.1:15173',
      env: { VITE_API_URL: '', ALEX_VITE_PROXY_TARGET: 'http://127.0.0.1:18000' },
    },
  ],
});
