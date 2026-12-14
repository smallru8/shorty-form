import { expect } from '@playwright/test'

export const ADMIN_USER = process.env.E2E_ADMIN_USER || 'admin'
export const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD || ''
// 需與受測環境的 ACCOUNT_HEADER 一致
export const ACCOUNT_HEADER = process.env.E2E_ACCOUNT_HEADER || process.env.ACCOUNT_HEADER || 'X-Account'

export async function apiLogin(request) {
  const r = await request.post('/api/admin/login', { data: { username: ADMIN_USER, password: ADMIN_PASSWORD } })
  expect(r.ok(), 'admin login (請設定 E2E_ADMIN_PASSWORD)').toBeTruthy()
  return { Authorization: `Bearer ${(await r.json()).access_token}` }
}

export function xuanwuSurvey(overrides = {}) {
  const yes = { logic: 'and', conditions: [{ question: 'q1', operator: 'eq', value: '是' }] }
  return {
    title: `[E2E] Discord使用調查 ${Date.now()}`,
    description: '自動化測試建立，測試結束後會刪除',
    status: 'published',
    require_account: false,
    response_policy: 'multiple',
    submit_message: '感謝填寫（E2E）',
    sections: [
      {
        key: 's1',
        title: '',
        questions: [
          { key: 'q1', type: 'radio', title: '你用過Discord嗎？', required: true, options: ['是', '否'] },
          { key: 'q2', type: 'linear_scale', title: '整體滿意度', required: true,
            settings: { min: 1, max: 5, min_label: '很差', max_label: '很好' }, visible_if: yes },
          { key: 'q3', type: 'checkbox', title: '用過哪些功能', required: true,
            options: ['報表', '排程', '通知'], settings: { has_other: true }, visible_if: yes },
          { key: 'q4', type: 'paragraph', title: '其他建議', visible_if: yes },
        ],
      },
      {
        key: 's2',
        title: '基本資料',
        questions: [
          { key: 'q5', type: 'dropdown', title: '部門', required: true, options: ['研發', '業務', '行政'] },
          { key: 'q6', type: 'grid_radio', title: '各項評分', required: true,
            settings: { rows: ['速度', '穩定'], columns: ['差', '普通', '好'] } },
          { key: 'q7', type: 'date', title: '開始使用日期' },
        ],
      },
    ],
    ...overrides,
  }
}

export async function createSurvey(request, headers, data) {
  const r = await request.post('/api/admin/surveys', { headers, data })
  expect(r.status(), await r.text()).toBe(201)
  return r.json()
}

export async function deleteSurvey(request, headers, id) {
  await request.delete(`/api/admin/surveys/${id}`, { headers })
}

export async function expectNoHorizontalScroll(page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow, '頁面不應出現水平捲軸').toBeLessThanOrEqual(1)
}

export const question = (page, key) => page.locator(`[data-question="${key}"]`)

// ---------------------------------------------------------------- 後台帳號 / TOTP

/** RFC 6238 TOTP（SHA1、30 秒、6 位數），offset 以時間窗為單位 */
export async function totpCode(secret, offset = 0) {
  const { createHmac } = await import('node:crypto')
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
  let bits = ''
  for (const c of secret.replace(/=+$/, '').toUpperCase()) bits += alphabet.indexOf(c).toString(2).padStart(5, '0')
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)))
  const counter = Math.floor(Date.now() / 1000 / 30) + offset
  const msg = Buffer.alloc(8)
  msg.writeBigUInt64BE(BigInt(counter))
  const h = createHmac('sha1', key).update(msg).digest()
  const o = h[h.length - 1] & 0xf
  const n = ((h[o] & 0x7f) << 24) | (h[o + 1] << 16) | (h[o + 2] << 8) | h[o + 3]
  return String(n % 1_000_000).padStart(6, '0')
}

export async function createUser(request, headers, data) {
  const r = await request.post('/api/admin/users', { headers, data })
  expect(r.status(), await r.text()).toBe(201)
  return r.json()
}

export async function deleteUserByName(request, headers, username) {
  const users = await (await request.get('/api/admin/users', { headers })).json()
  const u = users.find((x) => x.username === username)
  if (u) await request.delete(`/api/admin/users/${u.id}`, { headers })
}

export async function uiLogin(page, username, password) {
  await page.goto('/admin/login')
  await page.getByLabel('帳號').fill(username)
  await page.getByLabel('密碼').fill(password)
  await page.getByRole('button', { name: '登入' }).click()
}
