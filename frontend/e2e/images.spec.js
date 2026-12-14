// 選項圖片：後台上傳、前台顯示與作答、上傳權限
import { expect, test } from '@playwright/test'
import {
  apiLogin,
  createSurvey,
  createUser,
  deleteSurvey,
  deleteUserByName,
  expectNoHorizontalScroll,
  question,
  uiLogin,
  xuanwuSurvey,
} from './helpers.js'

// 120x90 PNG（藍底黃圓）
const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAHgAAABaCAIAAAD8YgW4AAABcElEQVR42u3cwU0DQQwF0I1FF5TAlRtNRaIOOuNKP3RAJJQZe+znc5T58+R4V5tkbq8f90utr0AAGrQCDRq0Ag1agQYNWoEGrUAXrZcjUv58ff/9grfP9+JbuJV9Hv0Q9yz0itD/Jq7MXQj6Kb5lxaO38tJ3Pqyjt0HktnYMUU5v7RiinG4dc5Rz141Ru01cPaYpZ2WIgcopSWKm8v48MVZ5cyqPSXt1dM123pkthitvS2h0+CoLdLO5sSenjm7R0ae084a0OtrFELSqBX3WgF6dWUcbHaAVaNCgEYAGrUCDBn31/Jlstcw62ugArcpBnzWml6bV0V1GxylNvTqnjnYxBN1vemxIGBP+TFkhm9HRbkbXbOptqaLlrgrmicZ7K5Uk2u+wSIYYss/01WPUbhPXjVGdlfhJijmzMndeVTm8aulvfCtcfqP9zVaRG0rn3jnJ0UmOziZtC315eqdAgwatQINWoEGDVqBBK9CgB9Yvz8R3abyr8NEAAAAASUVORK5CYII=',
  'base64',
)

let headers
const surveys = []
const users = []

test.beforeAll(async ({ request }) => {
  headers = await apiLogin(request)
})
test.afterAll(async ({ request }) => {
  for (const id of surveys) await deleteSurvey(request, headers, id)
  for (const name of users) await deleteUserByName(request, headers, name)
})

async function apiUpload(request, h, buffer = PNG, name = 'pic.png', mimeType = 'image/png') {
  return request.post('/api/admin/uploads/images', { headers: h, multipart: { file: { name, mimeType, buffer } } })
}

async function imageLoaded(locator) {
  await expect(locator).toBeVisible()
  await expect.poll(() => locator.evaluate((img) => img.complete && img.naturalWidth)).toBeGreaterThan(0)
}

test('後台為選項加圖片，前台顯示並可點圖片作答', async ({ page, request }, info) => {
  test.skip(info.project.name === 'mobile', '問卷編輯以桌機操作為主')
  const s = await createSurvey(request, headers, xuanwuSurvey({ title: `[E2E] 選項圖片 ${Date.now()}` }))
  surveys.push(s.id)

  await uiLogin(page, process.env.E2E_ADMIN_USER || 'admin', process.env.E2E_ADMIN_PASSWORD || '')
  await expect(page.getByRole('heading', { name: '問卷管理' })).toBeVisible()
  await page.goto(`/admin/surveys/${s.id}`)
  await page.locator('.qe', { hasText: '你用過Discord嗎？' }).click()
  const q1 = page.locator('.qe.expanded')

  // 非圖片檔被拒絕
  let chooser = page.waitForEvent('filechooser')
  await q1.getByRole('button', { name: '為第 2 個選項加入圖片' }).click()
  await (await chooser).setFiles({ name: 'evil.png', mimeType: 'image/png', buffer: Buffer.from('<svg onload=alert(1)>') })
  await expect(q1.getByRole('alert')).toContainText('上傳失敗')

  // 上傳圖片
  chooser = page.waitForEvent('filechooser')
  await q1.getByRole('button', { name: '為第 1 個選項加入圖片' }).click()
  await (await chooser).setFiles({ name: 'yes.png', mimeType: 'image/png', buffer: PNG })
  await imageLoaded(q1.getByTestId('option-image'))

  // 改選項文字，圖片跟著選項
  await q1.getByLabel('選項 1').fill('有')
  await q1.getByLabel('選項 1').blur()
  await page.getByRole('button', { name: '儲存' }).click()
  await expect(page.getByText('✓ 已儲存')).toBeVisible()

  const saved = await (await request.get(`/api/admin/surveys/${s.id}`, { headers })).json()
  const images = saved.sections[0].questions[0].settings.option_images
  expect(Object.keys(images)).toEqual(['有'])
  expect(images['有']).toMatch(/^[0-9a-f]{32}\.png$/)

  // 前台：卡片排列、圖片載入、點圖片即選取
  const front = await page.context().newPage()
  await front.goto(`/survey/${s.id}`)
  const choices = question(front, 'q1').locator('.choices')
  await expect(choices).toHaveClass(/has-images/)
  const img = choices.locator('img.choice-img')
  await expect(img).toHaveCount(1)
  await imageLoaded(img)
  await img.click()
  await expect(question(front, 'q1').getByLabel('有', { exact: true })).toBeChecked()
  await expect(question(front, 'q2')).toBeVisible() // 條件「是→有」已隨改名更新，仍顯示後續題目
})

test('前台圖片選項在手機上為兩欄、不出現水平捲軸', async ({ page, request }) => {
  const up = await apiUpload(request, headers)
  expect(up.status()).toBe(201)
  const { id } = await up.json()
  const data = xuanwuSurvey({ title: `[E2E] 圖片版面 ${Date.now()}` })
  const q3 = data.sections[0].questions[2] // 多選：報表 / 排程 / 通知 + 其他
  q3.settings.option_images = { 報表: id, 排程: id, 通知: id }
  const s = await createSurvey(request, headers, data)
  surveys.push(s.id)

  await page.goto(`/survey/${s.id}`)
  await question(page, 'q1').getByLabel('是').check()
  const cards = question(page, 'q3').locator('.choices.has-images img.choice-img')
  await expect(cards).toHaveCount(3)
  await imageLoaded(cards.first())
  await cards.nth(1).click()
  await expect(question(page, 'q3').getByLabel('排程', { exact: true })).toBeChecked()
  await expectNoHorizontalScroll(page)

  const boxes = await Promise.all([0, 1].map((i) => cards.nth(i).boundingBox()))
  const viewport = page.viewportSize()
  if (viewport.width < 500) {
    expect(Math.abs(boxes[0].y - boxes[1].y)).toBeLessThan(2) // 同一列兩張
    expect(boxes[0].width).toBeLessThan(viewport.width / 2)
  }
})

test('只可讀帳號不能上傳；圖片以安全標頭提供', async ({ request }, info) => {
  const name = `e2e-img-viewer-${info.project.name}-${Date.now()}`
  users.push(name)
  await createUser(request, headers, { username: name, password: 'e2e-pass-12345', role: 'viewer' })
  const login = await request.post('/api/admin/login', { data: { username: name, password: 'e2e-pass-12345' } })
  const viewer = { Authorization: `Bearer ${(await login.json()).access_token}` }
  expect((await apiUpload(request, viewer)).status()).toBe(403)
  expect((await apiUpload(request, {})).status()).toBe(401)

  const up = await (await apiUpload(request, headers)).json()
  const r = await request.get(up.url)
  expect(r.status()).toBe(200)
  expect(r.headers()['content-type']).toBe('image/png')
  expect(r.headers()['x-content-type-options']).toContain('nosniff')
  // 不合法的識別碼一律 404（後端），路徑穿越會被 Nginx 正規化成其他頁面，不會讀到系統檔案
  expect((await request.get(`/api/uploads/${'0'.repeat(32)}.svg`)).status()).toBe(404)
  const traversal = await request.get('/api/uploads/..%2F..%2Fetc%2Fpasswd')
  expect(traversal.headers()['content-type']).not.toContain('image')
  expect(await traversal.text()).not.toContain('root:')
})

test('後台為題目加多張圖片並調整順序，前台顯示並可放大切換', async ({ page, request }, info) => {
  test.skip(info.project.name === 'mobile', '問卷編輯以桌機操作為主')
  const s = await createSurvey(request, headers, xuanwuSurvey({ title: `[E2E] 題目圖片 ${Date.now()}` }))
  surveys.push(s.id)

  await uiLogin(page, process.env.E2E_ADMIN_USER || 'admin', process.env.E2E_ADMIN_PASSWORD || '')
  await expect(page.getByRole('heading', { name: '問卷管理' })).toBeVisible()
  await page.goto(`/admin/surveys/${s.id}`)
  await page.locator('.qe', { hasText: '你用過Discord嗎？' }).click()
  const q1 = page.locator('.qe.expanded')

  // 一次選兩張
  const chooser = page.waitForEvent('filechooser')
  await q1.getByRole('button', { name: '加入題目圖片' }).click()
  const fc = await chooser
  expect(fc.isMultiple()).toBe(true)
  await fc.setFiles([
    { name: 'first.png', mimeType: 'image/png', buffer: PNG },
    { name: 'second.png', mimeType: 'image/png', buffer: PNG },
  ])
  await expect(q1.getByTestId('question-image-item')).toHaveCount(2)
  await imageLoaded(q1.getByAltText('題目圖片 2'))
  const before = await (await request.get(`/api/admin/surveys/${s.id}`, { headers })).json()
  expect(before.sections[0].questions[0].settings.images).toBeUndefined() // 尚未儲存

  // 讀出目前順序，再把第 2 張往前移
  const srcs = async () => q1.getByTestId('question-image-item').locator('img').evaluateAll((els) => els.map((e) => e.getAttribute('src')))
  const [a, b] = await srcs()
  await q1.getByRole('button', { name: '第 2 張題目圖片往前移' }).click()
  expect(await srcs()).toEqual([b, a])

  // 切換題型後題目圖片仍在
  await q1.getByLabel('題型').selectOption('checkbox')
  await expect(q1.getByTestId('question-image-item')).toHaveCount(2)
  await q1.getByLabel('題型').selectOption('radio')
  await page.getByRole('button', { name: '儲存' }).click()
  await expect(page.getByText('✓ 已儲存')).toBeVisible()

  const saved = await (await request.get(`/api/admin/surveys/${s.id}`, { headers })).json()
  const ids = saved.sections[0].questions[0].settings.images
  expect(ids.map((id) => `/api/uploads/${id}`)).toEqual([b, a])

  // 前台：兩張縮圖、點第一張放大、可切到第二張
  const front = await page.context().newPage()
  await front.goto(`/survey/${s.id}`)
  const imgs = question(front, 'q1').getByTestId('question-image')
  await expect(imgs).toHaveCount(2)
  await imageLoaded(imgs.first())
  await imgs.first().click()
  const box = front.getByTestId('lightbox')
  await expect(box).toBeVisible()
  await expect(box.getByTestId('lightbox-counter')).toHaveText('1 / 2')
  await expect(box.locator('img')).toHaveAttribute('src', b)
  await box.getByRole('button', { name: '下一張' }).click()
  await expect(box.getByTestId('lightbox-counter')).toHaveText('2 / 2')
  await expect(box.locator('img')).toHaveAttribute('src', a)
  await front.keyboard.press('ArrowRight')
  await expect(box.getByTestId('lightbox-counter')).toHaveText('1 / 2')
  await front.keyboard.press('Escape')
  await expect(box).toBeHidden()

  // 後台移除一張後儲存
  await q1.getByRole('button', { name: '移除第 1 張題目圖片' }).click()
  await expect(q1.getByTestId('question-image-item')).toHaveCount(1)
  // 前一次儲存的「已儲存」提示可能還在，改等這次的 PUT 完成
  const put = page.waitForResponse((r) => r.request().method() === 'PUT' && r.url().includes(`/api/admin/surveys/${s.id}`))
  await page.getByRole('button', { name: '儲存' }).click()
  expect((await put).status()).toBe(200)
  const after = await (await request.get(`/api/admin/surveys/${s.id}`, { headers })).json()
  expect(after.sections[0].questions[0].settings.images).toEqual([ids[1]])
})

test('選項圖片可放大檢視，放大不會選到選項；桌機卡片加大', async ({ page, request }) => {
  const up = await apiUpload(request, headers)
  const { id } = await up.json()
  const data = xuanwuSurvey({ title: `[E2E] 圖片放大 ${Date.now()}` })
  data.sections[0].questions[0].settings = { option_images: { 是: id, 否: id } }
  const s = await createSurvey(request, headers, data)
  surveys.push(s.id)

  await page.goto(`/survey/${s.id}`)
  const q1 = question(page, 'q1')
  const card = q1.locator('img.choice-img').first()
  await imageLoaded(card)
  if (page.viewportSize().width >= 900) expect((await card.boundingBox()).width).toBeGreaterThanOrEqual(200)

  await q1.getByRole('button', { name: '放大圖片：否' }).click()
  const box = page.getByTestId('lightbox')
  await expect(box).toBeVisible()
  await expect(q1.getByLabel('否', { exact: true })).not.toBeChecked()
  const big = box.locator('img')
  expect((await big.boundingBox()).width).toBeGreaterThan((await card.boundingBox()).width)
  await box.getByRole('button', { name: '關閉' }).click()
  await expect(box).toBeHidden()
  await expectNoHorizontalScroll(page)
})

test('題型「段落」：純顯示、標題可空白、可放多張圖片，不需作答', async ({ page, request }, info) => {
  test.skip(info.project.name === 'mobile', '問卷編輯以桌機操作為主')
  const s = await createSurvey(request, headers, {
    title: `[E2E] 段落 ${Date.now()}`,
    status: 'published',
    sections: [
      {
        key: 's1',
        title: '',
        questions: [
          { key: 'q1', type: 'radio', title: '第一題', required: true, options: ['甲', '乙'] },
          { key: 'q2', type: 'short_text', title: '第二題', required: true },
        ],
      },
    ],
  })
  surveys.push(s.id)

  await uiLogin(page, process.env.E2E_ADMIN_USER || 'admin', process.env.E2E_ADMIN_PASSWORD || '')
  await expect(page.getByRole('heading', { name: '問卷管理' })).toBeVisible()
  await page.goto(`/admin/surveys/${s.id}`)
  // 在第一題後面新增，改成段落
  await page.locator('.qe[data-question-key="q1"]').click()
  await page.getByRole('button', { name: '＋ 新增題目' }).click()
  const p = page.locator('.qe.expanded')
  await p.getByLabel('題型').selectOption({ label: '段落' })
  await expect(p.getByLabel('問題標題')).toHaveAttribute('placeholder', '標題（選填）')
  await expect(p.getByText('必填', { exact: true })).toHaveCount(0)
  await p.getByLabel('題目說明').fill('請先閱讀以下說明\n第二行')
  const chooser = page.waitForEvent('filechooser')
  await p.getByRole('button', { name: '加入題目圖片' }).click()
  await (await chooser).setFiles([
    { name: 'a.png', mimeType: 'image/png', buffer: PNG },
    { name: 'b.png', mimeType: 'image/png', buffer: PNG },
  ])
  await expect(p.getByTestId('question-image-item')).toHaveCount(2)
  // 新增題目會放在最後；拖拉不易測，改以 API 檢查順序前先確認編號：段落不編號
  await page.getByRole('button', { name: '儲存' }).click()
  await expect(page.getByText('✓ 已儲存')).toBeVisible()

  const saved = await (await request.get(`/api/admin/surveys/${s.id}`, { headers })).json()
  const qs = saved.sections[0].questions
  const para = qs.find((q) => q.type === 'statement')
  expect(para).toMatchObject({ title: '', description: '請先閱讀以下說明\n第二行', required: false, options: [] })
  expect(para.settings.images).toHaveLength(2)

  // 收合後：段落沒有題號，以說明開頭當標題；其他題目編號連續
  await page.locator('.qe[data-question-key="q1"]').click()
  const paraCard = page.locator(`.qe[data-question-key="${para.key}"]`)
  await expect(paraCard.locator('.num')).toHaveCount(0)
  await expect(paraCard.locator('.title')).toHaveText('請先閱讀以下說明')
  await expect(page.locator('.qe[data-question-key="q2"] .num')).toHaveText('2.')

  // 「依條件顯示此題」的來源選單不會出現段落
  const qb = page.locator('.qe[data-question-key="q2"]')
  await qb.click()
  await qb.getByText('依條件顯示此題').click()
  const srcOptions = await qb.locator('select.src option').allTextContents()
  expect(srcOptions.join('|')).not.toContain('請先閱讀')
  await qb.getByText('依條件顯示此題').click() // 取消，避免影響後續

  // 前台：段落為純顯示，不需作答即可送出
  const front = await page.context().newPage()
  await front.goto(`/survey/${s.id}`)
  const block = front.locator(`[data-question="${para.key}"]`)
  await expect(block).toBeVisible()
  await expect(block.locator('input, textarea, select')).toHaveCount(0)
  await expect(block.locator('h3')).toHaveCount(0)
  await expect(block).toContainText('請先閱讀以下說明')
  await expect(block.getByTestId('question-image')).toHaveCount(2)
  await question(front, 'q1').getByLabel('甲').check()
  await question(front, 'q2').locator('input').fill('ok')
  await front.getByRole('button', { name: '送出' }).click()
  await expect(front.getByTestId('done')).toBeVisible()

  const resp = await (await request.get(`/api/admin/surveys/${s.id}/responses`, { headers })).json()
  expect(Object.keys(resp.items[0].answers).sort()).toEqual(['q1', 'q2'])
})
