// 前台填寫：條件顯示、分頁、帳號帶入（query / header）、RWD
import { expect, test } from '@playwright/test'
import {
  ACCOUNT_HEADER,
  apiLogin,
  createSurvey,
  deleteSurvey,
  expectNoHorizontalScroll,
  question,
  xuanwuSurvey,
} from './helpers.js'

let headers
let survey

test.beforeAll(async ({ request }) => {
  headers = await apiLogin(request)
  survey = await createSurvey(request, headers, xuanwuSurvey())
})
test.afterAll(async ({ request }) => {
  if (survey) await deleteSurvey(request, headers, survey.id)
})

async function latestResponse(request) {
  const r = await request.get(`/api/admin/surveys/${survey.id}/responses?page_size=1`, { headers })
  return (await r.json()).items[0]
}

async function fillSecondPage(page) {
  await question(page, 'q5').locator('select').selectOption('研發')
  const grid = question(page, 'q6')
  // 桌機為表格、手機為堆疊清單，兩者擇一可見
  for (const [row, col] of [['速度', '好'], ['穩定', '普通']]) {
    const table = grid.locator('.grid-table')
    if (await table.isVisible()) {
      await table.locator('tr', { hasText: row }).getByLabel(`${row} - ${col}`).check()
    } else {
      await grid.locator('.grid-row', { hasText: row }).getByLabel(col).check()
    }
  }
}

test('選「是」顯示問題二~四，選「否」隱藏', async ({ page }) => {
  await page.goto(`/survey/${survey.id}`)
  await expect(page.getByRole('heading', { name: survey.title })).toBeVisible()
  await expect(question(page, 'q2')).toHaveCount(0)

  await question(page, 'q1').getByLabel('是').check()
  await expect(question(page, 'q2')).toBeVisible()
  await expect(question(page, 'q3')).toBeVisible()
  await expect(question(page, 'q4')).toBeVisible()

  await question(page, 'q1').getByLabel('否').check()
  await expect(question(page, 'q2')).toHaveCount(0)
  await expect(question(page, 'q3')).toHaveCount(0)
  await expect(question(page, 'q4')).toHaveCount(0)
  await expectNoHorizontalScroll(page)
})

test('必填驗證、分頁、帶 ?account= 送出', async ({ page, request }) => {
  await page.goto(`/survey/${survey.id}?account=e2e-query-user`)
  await expect(page.getByTestId('account')).toContainText('e2e-query-user')

  // 未選就下一頁 → 顯示必填錯誤
  await page.getByRole('button', { name: '下一頁' }).click()
  await expect(question(page, 'q1').locator('.q-error')).toContainText('必填')

  await question(page, 'q1').getByLabel('是').check()
  await page.getByRole('button', { name: '下一頁' }).click()
  await expect(question(page, 'q2').locator('.q-error')).toBeVisible()
  await expect(question(page, 'q3').locator('.q-error')).toBeVisible()

  await question(page, 'q2').getByText('4', { exact: true }).click()
  await question(page, 'q3').getByLabel('報表').check()
  await question(page, 'q3').locator('.other-input').fill('自訂儀表板')
  await question(page, 'q4').locator('textarea').fill('希望更快')
  await expectNoHorizontalScroll(page)
  await page.getByRole('button', { name: '下一頁' }).click()

  await expect(page.getByRole('heading', { name: '基本資料' })).toBeVisible()
  await fillSecondPage(page)
  await expectNoHorizontalScroll(page)
  await page.getByRole('button', { name: '送出' }).click()

  await expect(page.getByTestId('done')).toContainText('感謝填寫（E2E）')
  // 可重複填寫的問卷，完成頁也不顯示「再填一份」
  await expect(page.getByTestId('done').getByRole('button')).toHaveCount(0)
  await expect(page.getByText('再填一份')).toHaveCount(0)
  const r = await latestResponse(request)
  expect(r.account).toBe('e2e-query-user')
  expect(r.answers).toMatchObject({
    q1: '是',
    q2: 4,
    q3: ['報表', '__other__'],
    q4: '希望更快',
    q5: '研發',
    q6: { 速度: '好', 穩定: '普通' },
  })
  expect(r.others).toEqual({ q3: '自訂儀表板' })
})

test('選「否」送出時不保存隱藏題答案', async ({ page, request }) => {
  await page.goto(`/survey/${survey.id}`)
  await question(page, 'q1').getByLabel('是').check()
  await question(page, 'q2').getByText('5', { exact: true }).click()
  await question(page, 'q1').getByLabel('否').check()
  await page.getByRole('button', { name: '下一頁' }).click()
  await fillSecondPage(page)
  await page.getByRole('button', { name: '送出' }).click()
  await expect(page.getByTestId('done')).toBeVisible()
  const r = await latestResponse(request)
  expect(r.answers.q2).toBeUndefined()
  expect(r.answers.q1).toBe('否')
  expect(r.account).toBeNull()
})

test('HTTP header 帶入帳號，且優先於 ?account=', async ({ page, request }) => {
  await page.setExtraHTTPHeaders({ [ACCOUNT_HEADER]: 'e2e-header-user' })
  await page.goto(`/survey/${survey.id}?account=should-be-ignored`)
  await expect(page.getByTestId('account')).toContainText('e2e-header-user')
  await question(page, 'q1').getByLabel('否').check()
  await page.getByRole('button', { name: '下一頁' }).click()
  await fillSecondPage(page)
  await page.getByRole('button', { name: '送出' }).click()
  await expect(page.getByTestId('done')).toBeVisible()
  expect((await latestResponse(request)).account).toBe('e2e-header-user')
})

test.describe('填寫限制', () => {
  let once
  test.beforeAll(async ({ request }) => {
    once = await createSurvey(
      request,
      headers,
      xuanwuSurvey({ title: `[E2E] 限填一次 ${Date.now()}`, require_account: true, response_policy: 'once' }),
    )
  })
  test.afterAll(async ({ request }) => {
    if (once) await deleteSurvey(request, headers, once.id)
  })

  test('需要帳號：未帶帳號顯示提示', async ({ page }) => {
    await page.goto(`/survey/${once.id}`)
    await expect(page.getByTestId('load-error')).toContainText('需要帳號')
  })

  test('每帳號一次：填過後無法再填', async ({ page }, info) => {
    const acc = `e2e-once-${info.project.name}`
    await page.goto(`/survey/${once.id}?account=${acc}`)
    await question(page, 'q1').getByLabel('否').check()
    await page.getByRole('button', { name: '下一頁' }).click()
    await fillSecondPage(page)
    await page.getByRole('button', { name: '送出' }).click()
    await expect(page.getByTestId('done')).toBeVisible()
    await expect(page.getByRole('button', { name: '再填一份' })).toHaveCount(0)

    await page.goto(`/survey/${once.id}?account=${acc}`)
    await expect(page.getByTestId('blocked')).toBeVisible()
  })
})

test('重填覆蓋：不顯示先前答案，再次送出會覆蓋同一筆', async ({ page, request }, info) => {
  const s = await createSurvey(
    request,
    headers,
    xuanwuSurvey({ title: `[E2E] 重填覆蓋 ${Date.now()}`, response_policy: 'overwrite' }),
  )
  const acc = `e2e-overwrite-${info.project.name}`
  try {
    const fill = async (answer) => {
      await question(page, 'q1').getByLabel(answer).check()
      if (answer === '是') {
        await question(page, 'q2').getByText('3', { exact: true }).click()
        await question(page, 'q3').getByLabel('報表').check()
      }
      await page.getByRole('button', { name: '下一頁' }).click()
      await fillSecondPage(page)
      await page.getByRole('button', { name: '送出' }).click()
      await expect(page.getByTestId('done')).toBeVisible()
    }

    await page.goto(`/survey/${s.id}?account=${acc}`)
    await fill('是')

    // 再次開啟：提示已填過，但答案不可被帶出
    await page.goto(`/survey/${s.id}?account=${acc}`)
    await expect(page.getByTestId('overwrite-note')).toBeVisible()
    await expect(question(page, 'q1').getByLabel('是')).not.toBeChecked()
    await expect(question(page, 'q2')).toHaveCount(0)
    await fill('否')
    await expect(page.getByTestId('done')).toContainText('已更新您的回覆')
    // 重填覆蓋的問卷仍可「重新填寫」，但不會出現「再填一份」
    await expect(page.getByTestId('refill')).toHaveText('重新填寫')
    await expect(page.getByText('再填一份')).toHaveCount(0)

    const list = await (await request.get(`/api/admin/surveys/${s.id}/responses`, { headers })).json()
    expect(list.total).toBe(1)
    expect(list.items[0].answers.q1).toBe('否')
  } finally {
    await deleteSurvey(request, headers, s.id)
  }
})

test('草稿問卷前台不可見', async ({ page, request }) => {
  const draft = await createSurvey(request, headers, xuanwuSurvey({ title: '[E2E] 草稿', status: 'draft' }))
  try {
    await page.goto(`/survey/${draft.id}`)
    await expect(page.getByTestId('load-error')).toContainText('找不到')
  } finally {
    await deleteSurvey(request, headers, draft.id)
  }
})

test('問卷網址使用 UUIDv7，無法以連號猜到其他問卷', async ({ page, request }) => {
  const h = await apiLogin(request)
  const s = await createSurvey(request, h, xuanwuSurvey({ title: `[E2E] UUID ${Date.now()}` }))
  try {
    expect(s.id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
    await page.goto(`/survey/${s.id}`)
    await expect(question(page, 'q1')).toBeVisible()
    for (const guess of ['1', '2', '3', '10', '100']) {
      expect((await request.get(`/api/public/surveys/${guess}`)).status()).toBe(404)
    }
  } finally {
    await deleteSurvey(request, h, s.id)
  }
})

test('線性刻度：兩端標籤同一行，手機上不會把右側標籤擠到選項下方另起一行', async ({ page, request }) => {
  const scale = (key, min, max) => ({
    key,
    type: 'linear_scale',
    title: `滿意度 ${min}-${max}`,
    settings: { min, max, min_label: '很不滿意', max_label: '非常滿意' },
  })
  const s = await createSurvey(request, headers, {
    title: `[E2E] 線性刻度版面 ${Date.now()}`,
    status: 'published',
    sections: [{ key: 's1', title: '', questions: [scale('a', 1, 5), scale('b', 1, 7), scale('c', 0, 10)] }],
  })
  try {
    await page.goto(`/survey/${s.id}`)
    const mobile = page.viewportSize().width < 640
    for (const [key, count] of [['a', 5], ['b', 7], ['c', 11]]) {
      const q = question(page, key)
      const opts = q.locator('.scale-option')
      await expect(opts).toHaveCount(count)
      const minBox = await q.locator('.scale-min').boundingBox()
      const maxBox = await q.locator('.scale-max').boundingBox()
      const first = await opts.first().boundingBox()
      const last = await opts.last().boundingBox()
      // 兩端標籤在同一行，最小值標籤在左、最大值標籤在右
      expect(Math.abs(minBox.y - maxBox.y)).toBeLessThan(2)
      expect(maxBox.x).toBeGreaterThan(minBox.x + minBox.width)
      if (mobile) {
        // 手機：標籤在所有選項下方；選項（含 0-10）排成一列不折行，點擊範圍至少 44px 高
        expect(minBox.y).toBeGreaterThan(last.y + last.height - 1)
        expect(Math.abs(first.y - last.y)).toBeLessThan(2)
        expect(first.height).toBeGreaterThanOrEqual(40)
        expect(first.width).toBeGreaterThanOrEqual(20)
        await expectNoHorizontalScroll(page)
      } else {
        // 桌機：標籤與選項同一列，分列兩側
        expect(maxBox.x).toBeGreaterThan(last.x + last.width)
        expect(minBox.x + minBox.width).toBeLessThan(first.x)
      }
    }
    await question(page, 'b').locator('.scale-option', { hasText: '7' }).click()
    await expect(question(page, 'b').locator('.scale-option.active')).toHaveText('7')
    await expectNoHorizontalScroll(page)
  } finally {
    await deleteSurvey(request, headers, s.id)
  }
})

test('互斥選項：選「以上皆無」時停用並取消其他選項，單選可再點一次取消', async ({ page, request }) => {
  const s = await createSurvey(request, headers, {
    title: `[E2E] 互斥選項 ${Date.now()}`,
    status: 'published',
    sections: [{ key: 's1', title: '', questions: [
      { key: 'f', type: 'checkbox', title: '你用過哪些功能？', required: true,
        options: ['報表', '排程', '以上功能我都沒有印象'],
        settings: { has_other: true, min_select: 2, exclusive_options: ['以上功能我都沒有印象'] } },
      { key: 'r', type: 'radio', title: '最常用哪一個？', required: true,
        options: ['報表', '都不常用'], settings: { exclusive_options: ['都不常用'] } },
    ] }],
  })
  try {
    await page.goto(`/survey/${s.id}`)
    const f = question(page, 'f')
    await f.getByLabel('報表').check()
    await f.locator('.choice-other input[type="checkbox"]').check()
    await f.locator('.other-input').fill('自訂')
    await f.getByLabel('以上功能我都沒有印象').check()
    await expect(f.getByLabel('報表')).not.toBeChecked()
    await expect(f.getByLabel('報表')).toBeDisabled()
    await expect(f.getByLabel('排程')).toBeDisabled()
    await expect(f.locator('.other-input')).toBeDisabled()
    await expect(f.locator('.other-input')).toHaveValue('')
    await expect(f.getByTestId('exclusive-hint')).toContainText('以上功能我都沒有印象')

    // 取消後恢復，可再複選
    await f.getByLabel('以上功能我都沒有印象').uncheck()
    await expect(f.getByLabel('報表')).toBeEnabled()
    await f.getByLabel('以上功能我都沒有印象').check()

    const r = question(page, 'r')
    await r.getByLabel('都不常用').check()
    await expect(r.getByLabel('報表')).toBeDisabled()
    // 再點一次取消，其他選項恢復
    await r.getByLabel('都不常用').click()
    await expect(r.getByLabel('都不常用')).not.toBeChecked()
    await expect(r.getByLabel('報表')).toBeEnabled()
    await r.getByLabel('都不常用').check()

    await page.getByRole('button', { name: '送出' }).click()
    await expect(page.getByTestId('done')).toBeVisible()
    const res = await request.get(`/api/admin/surveys/${s.id}/responses?page_size=1`, { headers })
    expect((await res.json()).items[0].answers).toEqual({ f: ['以上功能我都沒有印象'], r: '都不常用' })
  } finally {
    await deleteSurvey(request, headers, s.id)
  }
})
