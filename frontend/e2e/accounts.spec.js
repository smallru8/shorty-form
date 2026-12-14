// 後台帳號角色、帳號管理、TOTP 兩步驟驗證
import { expect, test } from '@playwright/test'
import {
  apiLogin,
  createSurvey,
  createUser,
  deleteSurvey,
  deleteUserByName,
  expectNoHorizontalScroll,
  totpCode,
  uiLogin,
  xuanwuSurvey,
} from './helpers.js'

const PASSWORD = 'e2e-pass-12345'
let headers
let survey
const created = []

test.beforeAll(async ({ request }) => {
  headers = await apiLogin(request)
  survey = await createSurvey(request, headers, xuanwuSurvey({ title: `[E2E] 帳號權限 ${Date.now()}` }))
})
test.afterAll(async ({ request }) => {
  for (const name of created) await deleteUserByName(request, headers, name)
  if (survey) await deleteSurvey(request, headers, survey.id)
})

function uname(prefix, info) {
  const name = `e2e-${prefix}-${info.project.name}-${Date.now()}`
  created.push(name)
  return name
}

test('只可讀帳號：看得到問卷與回覆，但無法修改', async ({ page, request }, info) => {
  const name = uname('viewer', info)
  await createUser(request, headers, { username: name, password: PASSWORD, role: 'viewer' })
  await uiLogin(page, name, PASSWORD)
  await expect(page.getByRole('heading', { name: '問卷管理' })).toBeVisible()
  await expect(page.getByTestId('nav-account')).toContainText('只可讀問卷')
  await expect(page.getByTestId('nav-users')).toHaveCount(0)
  await expect(page.getByRole('link', { name: '＋ 新增問卷' })).toHaveCount(0)

  const item = page.getByTestId('survey-item').filter({ hasText: survey.title })
  await expect(item.getByRole('link', { name: '檢視' })).toBeVisible()
  await expect(item.getByRole('button', { name: '刪除' })).toHaveCount(0)
  await expect(item.getByRole('button', { name: '關閉' })).toHaveCount(0)
  await expectNoHorizontalScroll(page)

  await item.getByRole('link', { name: '檢視' }).click()
  await expect(page.getByTestId('readonly-notice')).toBeVisible()
  await expect(page.getByRole('heading', { name: '檢視問卷' })).toBeVisible()
  await expect(page.getByLabel('問卷標題')).toBeDisabled()
  await expect(page.getByRole('button', { name: '儲存' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '＋ 新增題目' })).toHaveCount(0)

  // 直接打開管理頁面會被導回
  await page.goto('/admin/users')
  await expect(page).toHaveURL(/\/admin$/)
  await page.goto('/admin/surveys/new')
  await expect(page).toHaveURL(/\/admin$/)

  // 後端也拒絕寫入
  const token = await page.evaluate(() => localStorage.getItem('survey_admin_token'))
  const r = await request.post('/api/admin/surveys', {
    headers: { Authorization: `Bearer ${token}` },
    data: xuanwuSurvey(),
  })
  expect(r.status()).toBe(403)
})

test('管理員在後台建立帳號並調整權限', async ({ page, request }, info) => {
  test.skip(info.project.name === 'mobile', '帳號管理以桌機操作為主')
  const name = uname('ui', info)
  await uiLogin(page, process.env.E2E_ADMIN_USER || 'admin', process.env.E2E_ADMIN_PASSWORD || '')
  await page.getByTestId('nav-users').click()
  await expect(page.getByRole('heading', { name: '帳號管理' })).toBeVisible()

  await page.getByTestId('new-username').fill(name)
  await page.getByTestId('new-password').fill(PASSWORD)
  await page.getByTestId('new-role').selectOption('editor')
  await page.getByTestId('create-user').click()
  await expect(page.getByTestId('users-msg')).toContainText(`已建立帳號 ${name}`)

  const row = page.locator(`[data-testid="user-item"][data-username="${name}"]`)
  await expect(row.getByTestId('user-role')).toHaveValue('editor')
  await row.getByTestId('user-role').selectOption('viewer')
  await expect(page.getByTestId('users-msg')).toContainText('只可讀問卷')

  page.once('dialog', (d) => d.accept())
  await row.getByTestId('toggle-active').click()
  await expect(row).toContainText('已停用')

  const login = await request.post('/api/admin/login', { data: { username: name, password: PASSWORD } })
  expect(login.status()).toBe(403)
})

test('ADMIN_USERNAME 帳號的密碼由環境變數管理，後台無法修改', async ({ page, request }) => {
  await uiLogin(page, process.env.E2E_ADMIN_USER || 'admin', process.env.E2E_ADMIN_PASSWORD || '')
  await page.getByTestId('nav-account').click()
  await expect(page.getByTestId('password-managed')).toContainText('ADMIN_PASSWORD')
  await expect(page.getByRole('button', { name: '更新密碼' })).toHaveCount(0)
  const r = await request.post('/api/admin/me/password', {
    headers,
    data: { old_password: process.env.E2E_ADMIN_PASSWORD || '', new_password: 'should-not-change-1' },
  })
  expect(r.status()).toBe(400)
})

test('綁定 TOTP 後登入需輸入驗證碼；遺失時管理員解除，擁有者重新綁定', async ({ page, browser, request }, info) => {
  const name = uname('totp', info)
  await createUser(request, headers, { username: name, password: PASSWORD, role: 'editor' })
  await uiLogin(page, name, PASSWORD)
  await expect(page.getByRole('heading', { name: '問卷管理' })).toBeVisible()

  // 綁定
  await page.getByTestId('nav-account').click()
  await expect(page.getByTestId('totp-status')).toHaveText('未啟用')
  await page.getByTestId('totp-start').click()
  await expect(page.getByTestId('totp-qr')).toBeVisible()
  const secret = await page.getByTestId('totp-secret').inputValue()
  expect(secret).toMatch(/^[A-Z2-7]{32}$/)
  await page.getByTestId('totp-enable-code').fill(await totpCode(secret))
  await page.getByTestId('totp-enable').click()
  await expect(page.getByTestId('totp-status')).toHaveText('已啟用')
  await expectNoHorizontalScroll(page)

  // 重新登入：密碼後需驗證碼
  await page.getByRole('button', { name: '登出' }).click()
  await uiLogin(page, name, PASSWORD)
  await expect(page.getByTestId('totp-form')).toBeVisible()
  await page.getByTestId('totp-code').fill('000000')
  await page.getByRole('button', { name: '驗證' }).click()
  await expect(page.getByRole('alert')).toContainText('驗證碼錯誤')
  await page.getByTestId('totp-code').fill(await totpCode(secret, 1)) // 目前時間窗的驗證碼已用於綁定
  await page.getByRole('button', { name: '驗證' }).click()
  await expect(page.getByRole('heading', { name: '問卷管理' })).toBeVisible()

  // 遺失驗證器：管理員在「帳號管理」解除該帳號的 TOTP
  const adminPage = await browser.newPage({ baseURL: info.project.use.baseURL })
  try {
    await uiLogin(adminPage, process.env.E2E_ADMIN_USER || 'admin', process.env.E2E_ADMIN_PASSWORD || '')
    await expect(adminPage.getByRole('heading', { name: '問卷管理' })).toBeVisible()
    await adminPage.goto('/admin/users')
    const row = adminPage.locator(`[data-testid="user-item"][data-username="${name}"]`)
    await expect(row.getByTestId('user-totp')).toBeVisible()
    adminPage.once('dialog', (d) => d.accept())
    await row.getByTestId('reset-totp').click()
    await expect(adminPage.getByTestId('users-msg')).toContainText(`已解除 ${name} 的兩步驟驗證`)
    await expect(row.getByTestId('user-totp')).toHaveCount(0)
    await expect(row.getByTestId('reset-totp')).toHaveCount(0)
  } finally {
    await adminPage.close()
  }

  // 擁有者原本的登入已失效；重新登入只需密碼，再自行重新綁定
  await page.reload()
  await expect(page).toHaveURL(/\/admin\/login/)
  await uiLogin(page, name, PASSWORD)
  await expect(page.getByRole('heading', { name: '問卷管理' })).toBeVisible()
  await page.getByTestId('nav-account').click()
  await expect(page.getByTestId('totp-status')).toHaveText('未啟用')
  await page.getByTestId('totp-start').click()
  const secret2 = await page.getByTestId('totp-secret').inputValue()
  expect(secret2).not.toBe(secret)
  await page.getByTestId('totp-enable-code').fill(await totpCode(secret2))
  await page.getByTestId('totp-enable').click()
  await expect(page.getByTestId('totp-status')).toHaveText('已啟用')

  // 新驗證器生效、舊驗證器失效
  await page.getByRole('button', { name: '登出' }).click()
  await uiLogin(page, name, PASSWORD)
  await expect(page.getByTestId('totp-form')).toBeVisible()
  const oldCode = await totpCode(secret, 1)
  const newCode = await totpCode(secret2, 1)
  if (oldCode !== newCode) {
    await page.getByTestId('totp-code').fill(oldCode)
    await page.getByRole('button', { name: '驗證' }).click()
    await expect(page.getByRole('alert')).toContainText('驗證碼錯誤')
  }
  await page.getByTestId('totp-code').fill(newCode)
  await page.getByRole('button', { name: '驗證' }).click()
  await expect(page.getByRole('heading', { name: '問卷管理' })).toBeVisible()
})
