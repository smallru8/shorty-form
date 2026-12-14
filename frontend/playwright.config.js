import { defineConfig, devices } from '@playwright/test'

// E2E 對實際部署的環境執行：
//   E2E_BASE_URL=http://<伺服器> E2E_ADMIN_USER=admin E2E_ADMIN_PASSWORD=xxx npx playwright test
export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://localhost:5173',
    ignoreHTTPSErrors: true,
    // 既有測試以繁體中文文字斷言；語言偵測另由 e2e/i18n.spec.js 以不同 locale 測試
    locale: 'zh-TW',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
  ],
})
