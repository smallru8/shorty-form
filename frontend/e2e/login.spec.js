// 問卷設定「僅接受登入帳號填寫」：只接受 header 帶入的帳號
import { expect, test } from '@playwright/test'
import {
  ACCOUNT_HEADER,
  ADMIN_PASSWORD,
  ADMIN_USER,
  apiLogin,
  createSurvey,
  deleteSurvey,
  question,
  xuanwuSurvey,
} from './helpers.js'

let headers
let survey

test.beforeAll(async ({ request }) => {
  headers = await apiLogin(request)
  survey = await createSurvey(request, headers, xuanwuSurvey({ title: `[E2E] 僅限登入 ${Date.now()}`, require_login: true }))
})
test.afterAll(async ({ request }) => {
  if (survey) await deleteSurvey(request, headers, survey.id)
})

test('只帶 ?account= 無法開啟', async ({ page }) => {
  await page.goto(`/survey/${survey.id}?account=forged-user`)
  await expect(page.getByTestId('load-error')).toContainText('僅接受登入帳號')
  await expect(page.locator('form')).toHaveCount(0)
})

test('帶 header 可填寫，且忽略 ?account=', async ({ page, request }, info) => {
  const acc = `e2e-login-${info.project.name}`
  await page.setExtraHTTPHeaders({ [ACCOUNT_HEADER]: acc })
  await page.goto(`/survey/${survey.id}?account=forged-user`)
  await expect(page.getByTestId('account')).toContainText(acc)

  await question(page, 'q1').getByLabel('否').check()
  await page.getByRole('button', { name: '下一頁' }).click()
  await question(page, 'q5').locator('select').selectOption('研發')
  const grid = question(page, 'q6')
  for (const [row, col] of [['速度', '好'], ['穩定', '普通']]) {
    const table = grid.locator('.grid-table')
    if (await table.isVisible()) await table.getByLabel(`${row} - ${col}`).check()
    else await grid.locator('.grid-row', { hasText: row }).getByLabel(col).check()
  }
  await page.getByRole('button', { name: '送出' }).click()
  await expect(page.getByTestId('done')).toBeVisible()

  const list = await (await request.get(`/api/admin/surveys/${survey.id}/responses?account=${acc}`, { headers })).json()
  expect(list.total).toBe(1)
  expect(list.items[0].account).toBe(acc)
})

test('後台可勾選並儲存此設定', async ({ page, request }, info) => {
  test.skip(info.project.name === 'mobile', '問卷編輯以桌機操作為主')
  const plain = await createSurvey(request, headers, xuanwuSurvey({ title: `[E2E] 設定登入 ${Date.now()}` }))
  try {
    await page.goto('/admin/login')
    await page.getByLabel('帳號').fill(ADMIN_USER)
    await page.getByLabel('密碼').fill(ADMIN_PASSWORD)
    await page.getByRole('button', { name: '登入' }).click()
    await expect(page.getByRole('heading', { name: '問卷管理' })).toBeVisible()

    await page.goto(`/admin/surveys/${plain.id}`)
    const box = page.getByTestId('require-login')
    await expect(box).not.toBeChecked()
    await box.check()
    await expect(page.getByText('必須帶入帳號才能填寫').locator('input')).toBeDisabled()
    await page.getByRole('button', { name: '儲存' }).click()
    await expect(page.getByText('✓ 已儲存')).toBeVisible()

    await page.reload()
    await expect(page.getByTestId('require-login')).toBeChecked()
    const saved = await (await request.get(`/api/admin/surveys/${plain.id}`, { headers })).json()
    expect(saved.require_login).toBe(true)
    expect(saved.require_account).toBe(true)

    await page.goto('/admin')
    await expect(page.getByTestId('survey-item').filter({ hasText: plain.title })).toContainText('僅限登入帳號')
  } finally {
    await deleteSurvey(request, headers, plain.id)
  }
})
