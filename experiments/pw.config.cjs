// Mirrors arc-bench-lite/playwright.config.cjs (commit 0413e34) exactly in all
// timing/worker/retry settings; only the reporters and output directory differ so
// that several evaluations can run concurrently and produce machine-readable JSON.
const fs = require('node:fs');
const path = require('node:path');
const { defineConfig, devices } = require('@playwright/test');

const testDirectory = process.env.ARC_BENCH_TEST_DIR;
const baseURL = process.env.ARC_BENCH_BASE_URL;
const outDir = process.env.ARC_EVAL_OUT;
if (!testDirectory || !baseURL || !outDir) {
  throw new Error('ARC_BENCH_TEST_DIR, ARC_BENCH_BASE_URL and ARC_EVAL_OUT are required');
}

const fixturePath = path.join(testDirectory, 'fixtures', 'data.ts');
let timezoneId = 'UTC';
if (fs.existsSync(fixturePath) && fs.readFileSync(fixturePath, 'utf8').includes('+08:00')) {
  timezoneId = 'Asia/Shanghai';
}

module.exports = defineConfig({
  testDir: testDirectory,
  testMatch: '**/*.spec.ts',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: true,
  timeout: 10_000,
  expect: { timeout: 10_000 },
  outputDir: path.join(outDir, 'test-results'),
  reporter: [
    ['list'],
    ['json', { outputFile: path.join(outDir, 'results.json') }],
  ],
  use: {
    baseURL,
    timezoneId,
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
});
