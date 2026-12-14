// 後台：登入、在 UI 建立含條件的問卷、發布、填寫、查回覆、統計、匯出
import { expect, test } from '@playwright/test'
import { ADMIN_PASSWORD, ADMIN_USER, apiLogin, deleteSurvey, expectNoHorizontalScroll, question } from './helpers.js'

const created = []
test.afterAll(async ({ request }) => {
  const headers = await apiLogin(request)
  for (const id of created) await deleteSurvey(request, headers, id)
})

async function login(page) {
  await page.goto('/admin')
  await expect(page).toHaveURL(/\/admin\/login/)
  await page.getByLabel('帳號').fill(ADMIN_USER)
  await page.getByLabel('密碼').fill(ADMIN_PASSWORD)
  await page.getByRole('button', { name: '登入' }).click()
  await expect(page.getByRole('heading', { name: '問卷管理' })).toBeVisible()
}

test('未登入無法進入後台、密碼錯誤顯示訊息', async ({ page }) => {
  await page.goto('/admin/surveys/new')
  await expect(page).toHaveURL(/\/admin\/login/)
  await page.getByLabel('帳號').fill(ADMIN_USER)
  await page.getByLabel('密碼').fill('wrong-password')
  await page.getByRole('button', { name: '登入' }).click()
  await expect(page.getByRole('alert')).toContainText('帳號或密碼錯誤')
})

test('在後台建立「依答案顯示」問卷並完成整個流程', async ({ page }, info) => {
  test.skip(info.project.name === 'mobile', '問卷編輯以桌機操作為主，手機版只驗證後台檢視頁')
  const title = `[E2E] 後台建立 ${Date.now()}`
  await login(page)

  // ---- 建立問卷
  await page.getByRole('link', { name: '＋ 新增問卷' }).click()
  await page.getByLabel('問卷標題').fill(title)
  await page.getByLabel('問卷說明').fill('由 Playwright 建立')
  await page.getByRole('combobox').filter({ hasText: '草稿' }).selectOption('published')

  // 第 1 題：單選 是/否
  const q1 = page.locator('.qe.expanded')
  await q1.getByLabel('問題標題').fill('你用過Discord嗎？')
  await q1.getByLabel('選項 1').fill('是')
  await q1.getByLabel('選項 1').press('Enter')
  await q1.getByLabel('選項 2').fill('否')
  await q1.getByLabel('選項 2').blur()
  await q1.getByText('必填').click()

  // 第 2 題：簡答
  await page.getByRole('button', { name: '＋ 新增題目' }).click()
  const q2 = page.locator('.qe.expanded')
  await q2.getByLabel('問題標題').fill('Discord哪裡最好用？')
  await q2.getByLabel('題型').selectOption('short_text')
  await q2.getByText('必填').click()

  // 回第 1 題用「依答案顯示後續題目」設定：選「是」才顯示第 2 題
  await page.locator('.qe', { hasText: '你用過Discord嗎？' }).click()
  await page.getByRole('button', { name: '依答案顯示後續題目' }).click()
  await page.getByLabel('是 時顯示 Discord哪裡最好用？').check()

  await page.getByRole('button', { name: '儲存' }).click()
  await expect(page.getByText('✓ 已儲存')).toBeVisible()
  // 問卷識別碼為 UUIDv7，不是可猜測的連號
  await expect(page).toHaveURL(/\/admin\/surveys\/[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
  const id = page.url().split('/').pop()
  created.push(id)

  // 重新整理後設定仍在
  await page.reload()
  await page.locator('.qe', { hasText: 'Discord哪裡最好用？' }).click()
  await expect(page.locator('.qe.expanded').getByText('依條件顯示此題')).toBeVisible()
  await expect(page.locator('.qe.expanded .cond select.src')).toHaveValue(/^q_/)

  // ---- 前台填寫
  const front = await page.context().newPage()
  await front.goto(`/survey/${id}?account=e2e-admin-flow`)
  await expect(front.getByTestId('account')).toContainText('e2e-admin-flow')
  await expect(front.locator('[data-question]')).toHaveCount(1)
  await front.getByLabel('否').check()
  await expect(front.locator('[data-question]')).toHaveCount(1)
  await front.getByLabel('是').check()
  await expect(front.locator('[data-question]')).toHaveCount(2)
  await front.locator('[data-question] input[type=text]').fill('報表很方便')
  await front.getByRole('button', { name: '送出' }).click()
  await expect(front.getByTestId('done')).toBeVisible()
  await front.close()

  // ---- 回覆列表 + 帳號篩選
  await page.getByRole('link', { name: /回覆/ }).click()
  await page.getByTestId('account-filter').fill('e2e-admin')
  await page.getByRole('button', { name: '查詢' }).click()
  await expect(page.getByTestId('response-item')).toHaveCount(1)
  await page.getByTestId('response-item').getByRole('button').first().click()
  await expect(page.getByTestId('response-item')).toContainText('報表很方便')

  // ---- 匯出
  const [csv] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: '匯出 CSV' }).click()])
  expect(csv.suggestedFilename()).toMatch(/\.csv$/)
  const [xlsx] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: '匯出 Excel' }).click()])
  expect(xlsx.suggestedFilename()).toMatch(/\.xlsx$/)

  // ---- 統計
  await page.getByRole('link', { name: '統計' }).click()
  await expect(page.getByTestId('total')).toHaveText('1')
  await expect(page.locator('.bar-row', { hasText: '是' })).toContainText('1')
})

test('已儲存的問卷再新增題目並儲存，重新整理後題目仍在', async ({ page }, info) => {
  test.skip(info.project.name === 'mobile', '問卷編輯以桌機操作為主')
  await login(page)
  await page.getByRole('link', { name: '＋ 新增問卷' }).click()
  await page.getByLabel('問卷標題').fill(`[E2E] 追加題目 ${Date.now()}`)
  await page.locator('.qe.expanded').getByLabel('問題標題').fill('第一題')
  await page.getByRole('button', { name: '儲存' }).click()
  await expect(page.getByText('✓ 已儲存')).toBeVisible()
  await expect(page).toHaveURL(/\/admin\/surveys\/[0-9a-f-]{36}$/)
  created.push(page.url().split('/').pop())

  // 在既有區段追加題目後再儲存
  await page.getByRole('button', { name: '＋ 新增題目' }).click()
  await page.locator('.qe.expanded').getByLabel('問題標題').fill('追加的第二題')
  await page.getByRole('button', { name: '儲存' }).click()
  await expect(page.getByText('✓ 已儲存')).toBeVisible()
  // 儲存後題目仍在編輯畫面（展開中的題目標題在輸入框內）
  await expect(page.locator('.qe')).toHaveCount(2)
  await expect(page.locator('.qe.expanded').getByLabel('問題標題')).toHaveValue('追加的第二題')

  await page.reload()
  await expect(page.locator('.qe')).toHaveCount(2)
  await expect(page.locator('.qe', { hasText: '第一題' })).toHaveCount(1)
  await expect(page.locator('.qe', { hasText: '追加的第二題' })).toHaveCount(1)
})

test('題目說明與區段說明可輸入多行，前台保留換行', async ({ page, request }, info) => {
  test.skip(info.project.name === 'mobile', '問卷編輯以桌機操作為主')
  await login(page)
  await page.getByRole('link', { name: '＋ 新增問卷' }).click()
  await page.getByLabel('問卷標題').fill(`[E2E] 多行說明 ${Date.now()}`)
  await page.getByRole('combobox').filter({ hasText: '草稿' }).selectOption('published')
  const q1 = page.locator('.qe.expanded')
  await q1.getByLabel('問題標題').fill('第一題')
  const desc = q1.getByLabel('題目說明')
  await desc.click()
  await desc.pressSequentially('第一行')
  await desc.press('Enter')
  await desc.pressSequentially('第二行')
  await expect(desc).toHaveValue('第一行\n第二行')
  await expect(desc).toHaveAttribute('rows', '2')

  await page.getByRole('button', { name: '＋ 新增區段（分頁）' }).click()
  const secDesc = page.getByLabel('區段說明').last()
  await secDesc.fill('區段第一行\n區段第二行')
  await expect(secDesc).toHaveAttribute('rows', '2')

  const saved = page.waitForResponse((r) => r.url().includes('/api/admin/surveys') && r.request().method() === 'POST')
  await page.getByRole('button', { name: '儲存' }).click()
  const body = await (await saved).json()
  created.push(body.id)
  expect(body.sections[0].questions[0].description).toBe('第一行\n第二行')
  expect(body.sections[1].description).toBe('區段第一行\n區段第二行')

  // 重新整理後仍是多行
  await expect(page).toHaveURL(/\/admin\/surveys\/[0-9a-f-]{36}$/)
  await page.reload()
  await page.locator('.qe', { hasText: '第一題' }).click()
  await expect(page.locator('.qe.expanded').getByLabel('題目說明')).toHaveValue('第一行\n第二行')

  // 前台顯示保留換行（兩行文字高度大於一行）
  await page.goto(`/survey/${body.id}`)
  const shown = page.locator('.q-desc', { hasText: '第一行' })
  await expect(shown).toBeVisible()
  expect(await shown.evaluate((el) => el.innerText)).toBe('第一行\n第二行')
  const box = await shown.boundingBox()
  expect(box.height).toBeGreaterThan(30)
})

test('選項可用「快速新增」一次貼上多行', async ({ page }, info) => {
  test.skip(info.project.name === 'mobile', '問卷編輯以桌機操作為主')
  await login(page)
  await page.getByRole('link', { name: '＋ 新增問卷' }).click()
  await page.getByLabel('問卷標題').fill(`[E2E] 快速新增選項 ${Date.now()}`)
  const q1 = page.locator('.qe.expanded')
  await q1.getByLabel('問題標題').fill('你最常用的功能')

  // 新題目只有預設的「選項 1」：預設勾選取代
  await q1.getByRole('button', { name: '☰ 快速新增' }).click()
  const dialog = page.getByRole('dialog', { name: '快速新增選項' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByLabel(/取代目前的選項/)).toBeChecked()
  await dialog.getByTestId('bulk-text').fill('1. 報表\n2. 排程\n\n  通知  \n2. 排程\n')
  await expect(dialog.getByTestId('bulk-summary')).toHaveText('將以 3 個選項取代目前的清單')
  await dialog.getByRole('button', { name: '取代' }).click()
  await expect(dialog).toBeHidden()
  await expect(q1.getByLabel('選項 1', { exact: true })).toHaveValue('報表')
  await expect(q1.getByLabel('選項 2', { exact: true })).toHaveValue('排程')
  await expect(q1.getByLabel('選項 3', { exact: true })).toHaveValue('通知')

  // 再次快速新增：接在後面，略過已存在的
  await q1.getByRole('button', { name: '☰ 快速新增' }).click()
  await expect(dialog.getByLabel(/取代目前的選項/)).not.toBeChecked()
  await dialog.getByTestId('bulk-text').fill('- 通知\n- 匯出')
  await expect(dialog.getByTestId('bulk-summary')).toHaveText('將新增 1 個選項，略過 1 個已存在的')
  await dialog.getByRole('button', { name: '新增', exact: true }).click()
  await expect(q1.getByLabel('選項 4', { exact: true })).toHaveValue('匯出')
  await expect(q1.getByLabel('選項 5', { exact: true })).toHaveCount(0)

  // 取消不會改變選項
  await q1.getByRole('button', { name: '☰ 快速新增' }).click()
  await dialog.getByTestId('bulk-text').fill('不該出現')
  await dialog.getByRole('button', { name: '取消' }).click()
  await expect(dialog).toBeHidden()
  await expect(q1.getByLabel('選項 5', { exact: true })).toHaveCount(0)

  const saved = page.waitForResponse((r) => r.url().includes('/api/admin/surveys') && r.request().method() === 'POST')
  await page.getByRole('button', { name: '儲存' }).click()
  const body = await (await saved).json()
  created.push(body.id)
  expect(body.sections[0].questions[0].options).toEqual(['報表', '排程', '通知', '匯出'])
})

test('後台列表與統計頁在手機寬度不出現水平捲軸', async ({ page }) => {
  await login(page)
  await expectNoHorizontalScroll(page)
})

test('預覽模式不會儲存回覆', async ({ page, request }) => {
  const headers = await apiLogin(request)
  const r = await request.post('/api/admin/surveys', {
    headers,
    data: {
      title: '[E2E] 預覽',
      status: 'draft',
      sections: [{ key: 's1', questions: [{ key: 'a', type: 'radio', title: 'A', required: true, options: ['x', 'y'] }] }],
    },
  })
  const s = await r.json()
  created.push(s.id)
  await login(page)
  await page.goto(`/admin/surveys/${s.id}/preview`)
  await question(page, 'a').getByLabel('x').check()
  await page.getByRole('button', { name: '送出（預覽）' }).click()
  await expect(page.getByText('驗證通過')).toBeVisible()
  const list = await request.get(`/api/admin/surveys/${s.id}/responses`, { headers })
  expect((await list.json()).total).toBe(0)
})

test('統計頁可匯出 CSV / Excel，並沿用帳號篩選', async ({ page, request }) => {
  const headers = await apiLogin(request)
  const s = await (
    await request.post('/api/admin/surveys', {
      headers,
      data: {
        title: `[E2E] 統計匯出 ${Date.now()}`,
        status: 'published',
        sections: [{ key: 's1', questions: [{ key: 'a', type: 'radio', title: '顏色', required: true, options: ['紅', '藍'] }] }],
      },
    })
  ).json()
  created.push(s.id)
  for (const [account, color] of [['alice', '紅'], ['bob', '藍'], ['alice2', '藍']]) {
    const r = await request.post(`/api/public/surveys/${s.id}/responses?account=${account}`, { data: { answers: { a: color } } })
    expect(r.status()).toBe(201)
  }

  await login(page)
  await page.goto(`/admin/surveys/${s.id}/stats`)
  await expect(page.getByTestId('total')).toHaveText('3')
  await expectNoHorizontalScroll(page)

  // CSV：全部回覆
  let dl = page.waitForEvent('download')
  await page.getByTestId('export-csv').click()
  let file = await dl
  expect(file.suggestedFilename()).toMatch(/\.csv$/)
  const csv = (await (await import('node:fs/promises')).readFile(await file.path(), 'utf8')).replace(/^﻿/, '')
  const lines = csv.trim().split(/\r?\n/)
  expect(lines[0]).toContain('顏色')
  expect(lines).toHaveLength(4)

  // 篩選後匯出 Excel：只含符合的回覆
  await page.getByLabel('依帳號篩選').fill('alice')
  await page.getByRole('button', { name: '篩選' }).click()
  await expect(page.getByTestId('total')).toHaveText('2')
  await expect(page.getByText('目前依帳號「alice」篩選')).toBeVisible()
  dl = page.waitForEvent('download')
  await page.getByTestId('export-xlsx').click()
  file = await dl
  expect(file.suggestedFilename()).toMatch(/\.xlsx$/)
  const bytes = await (await import('node:fs/promises')).readFile(await file.path())
  expect(bytes.subarray(0, 2).toString()).toBe('PK') // xlsx 為 zip 格式

  // 同一篩選的 CSV 也只有 2 筆
  dl = page.waitForEvent('download')
  await page.getByTestId('export-csv').click()
  file = await dl
  const filtered = (await (await import('node:fs/promises')).readFile(await file.path(), 'utf8')).trim().split(/\r?\n/)
  expect(filtered).toHaveLength(3)
  expect(filtered.slice(1).every((l) => l.includes('alice'))).toBe(true)
})

test('方格題：某一列選了特定欄才顯示後續題目', async ({ page, request }, info) => {
  test.skip(info.project.name === 'mobile', '問卷編輯以桌機操作為主')
  const headers = await apiLogin(request)
  const r = await request.post('/api/admin/surveys', {
    headers,
    data: {
      title: `[E2E] 方格條件 ${Date.now()}`,
      status: 'published',
      sections: [
        {
          key: 's1',
          title: '',
          questions: [
            { key: 'g', type: 'grid_radio', title: '滿意度', settings: { rows: ['服務', '價格'], columns: ['滿意', '不滿意'] } },
            { key: 'why', type: 'short_text', title: '服務哪裡不滿意？' },
          ],
        },
      ],
    },
  })
  expect(r.status()).toBe(201)
  const id = (await r.json()).id
  created.push(id)

  // 後台以「依答案顯示後續題目」設定：服務 選 不滿意 → 顯示第 2 題
  await login(page)
  await page.goto(`/admin/surveys/${id}`)
  await page.locator('.qe', { hasText: '滿意度' }).click()
  const q1 = page.locator('.qe.expanded')
  await q1.getByRole('button', { name: '依答案顯示後續題目' }).click()
  await expect(q1.getByLabel('依哪一列的答案')).toHaveValue('服務')
  await q1.getByLabel('服務 選 不滿意 時顯示 服務哪裡不滿意？').check()
  await page.getByRole('button', { name: '儲存' }).click()
  await expect(page.getByText('✓ 已儲存')).toBeVisible()

  const saved = await (await request.get(`/api/admin/surveys/${id}`, { headers })).json()
  expect(saved.sections[0].questions[1].visible_if.conditions).toEqual([
    { question: 'g', row: '服務', operator: 'eq', value: '不滿意' },
  ])

  // 「依條件顯示此題」也看得到列的設定
  await page.locator('.qe[data-question-key="why"]').click()
  const q2 = page.locator('.qe.expanded')
  await expect(q2.getByLabel('列', { exact: true })).toHaveValue('服務')
  await expect(q2.getByLabel('值', { exact: true })).toHaveValue('不滿意')

  // 前台：價格選不滿意不觸發，服務選不滿意才顯示
  const front = await page.context().newPage()
  await front.goto(`/survey/${id}`)
  await expect(front.locator('[data-question]')).toHaveCount(1)
  await question(front, 'g').getByLabel('價格 - 不滿意').check()
  await expect(front.locator('[data-question]')).toHaveCount(1)
  await question(front, 'g').getByLabel('服務 - 滿意').check()
  await expect(front.locator('[data-question]')).toHaveCount(1)
  await question(front, 'g').getByLabel('服務 - 不滿意').check()
  await expect(front.locator('[data-question]')).toHaveCount(2)
  await front.close()
})

test('儲存失敗時錯誤標示在對應題目旁，點清單可跳到該題，修正後消失', async ({ page, request }, info) => {
  test.skip(info.project.name === 'mobile', '問卷編輯以桌機操作為主')
  const headers = await apiLogin(request)
  const r = await request.post('/api/admin/surveys', {
    headers,
    data: {
      title: `[E2E] 錯誤定位 ${Date.now()}`,
      sections: [
        {
          key: 's1',
          title: '',
          questions: [
            { key: 'a', type: 'short_text', title: '第一題' },
            { key: 'b', type: 'radio', title: '第二題', options: ['甲', '乙'] },
            { key: 'c', type: 'short_text', title: '第三題' },
          ],
        },
      ],
    },
  })
  expect(r.status()).toBe(201)
  const id = (await r.json()).id
  created.push(id)

  await login(page)
  await page.goto(`/admin/surveys/${id}`)
  // 第三題清空標題、第二題兩個選項改成相同
  await page.locator('.qe[data-question-key="c"]').click()
  await page.locator('.qe.expanded').getByLabel('問題標題').fill('')
  await page.locator('.qe[data-question-key="b"]').click()
  const qb = page.locator('.qe.expanded')
  await qb.getByLabel('選項 2').fill('甲')
  await qb.getByLabel('選項 2').blur()
  // 展開第一題，讓第二、三題都收合
  await page.locator('.qe[data-question-key="a"]').click()

  await page.getByRole('button', { name: '儲存' }).click()
  const banner = page.getByTestId('save-error')
  await expect(banner).toContainText('問卷設定有誤')
  await expect(banner).toContainText('已在對應的區段／題目旁標示')

  // 收合的題目也直接看得到自己的錯誤
  const cardB = page.locator('.qe[data-question-key="b"]')
  const cardC = page.locator('.qe[data-question-key="c"]')
  await expect(cardB).toHaveClass(/problem/)
  await expect(cardB.getByTestId('question-problems')).toContainText('選項不可重複')
  await expect(cardC.getByTestId('question-problems')).toContainText('標題不可空白')
  await expect(page.locator('.qe[data-question-key="a"]')).not.toHaveClass(/problem/)
  await expect(page.getByTestId('problem-count')).toHaveText('有 2 個問題需要修正，請查看標紅處')

  // 點頂端清單項目 → 展開該題並捲到畫面中
  await banner.getByRole('button', { name: '第 1 區段第 3 題：標題不可空白' }).click()
  await expect(cardC).toHaveClass(/expanded/)
  await expect(cardC).toBeInViewport()
  await expect(cardC.getByTestId('question-problems')).toContainText('標題不可空白')

  // 修正後該題錯誤立即消失，另一題仍在
  await cardC.getByLabel('問題標題').fill('第三題（已修正）')
  await expect(cardC).not.toHaveClass(/problem/)
  await expect(cardB).toHaveClass(/problem/)
  await expect(page.getByTestId('problem-count')).toHaveText('有 1 個問題需要修正，請查看標紅處')

  await cardB.click()
  await cardB.getByLabel('選項 2').fill('乙')
  await cardB.getByLabel('選項 2').blur()
  await expect(page.getByTestId('problem-count')).toHaveCount(0)
  await page.getByRole('button', { name: '儲存' }).click()
  await expect(page.getByText('✓ 已儲存')).toBeVisible()
  await expect(banner).toHaveCount(0)
})

test('後台設定互斥選項，選項改名時跟著改', async ({ page }, info) => {
  test.skip(info.project.name === 'mobile', '問卷編輯以桌機操作為主')
  await login(page)
  await page.getByRole('link', { name: '＋ 新增問卷' }).click()
  await page.getByLabel('問卷標題').fill(`[E2E] 互斥選項設定 ${Date.now()}`)
  const q1 = page.locator('.qe.expanded')
  await q1.getByLabel('問題標題').fill('你用過哪些功能？')
  await q1.getByLabel('題型').selectOption('checkbox')
  await q1.getByRole('button', { name: '☰ 快速新增' }).click()
  const dialog = page.getByRole('dialog', { name: '快速新增選項' })
  await dialog.getByTestId('bulk-text').fill('報表\n排程\n都沒有')
  await dialog.getByRole('button', { name: '取代' }).click()

  await expect(q1.getByTestId('exclusive-options')).toHaveCount(0)
  await q1.getByTestId('exclusive-toggle').check()
  await q1.getByLabel('互斥選項：都沒有').check()
  // 改名後設定跟著改
  await q1.getByLabel('選項 3', { exact: true }).fill('以上皆無')
  await q1.getByLabel('選項 3', { exact: true }).blur()
  await expect(q1.getByLabel('互斥選項：以上皆無')).toBeChecked()

  const saved = page.waitForResponse((r) => r.url().includes('/api/admin/surveys') && r.request().method() === 'POST')
  await page.getByRole('button', { name: '儲存' }).click()
  const body = await (await saved).json()
  created.push(body.id)
  expect(body.sections[0].questions[0].settings.exclusive_options).toEqual(['以上皆無'])

  // 關閉設定後儲存會清除
  await q1.getByTestId('exclusive-toggle').uncheck()
  await expect(q1.getByTestId('exclusive-options')).toHaveCount(0)
  const put = page.waitForResponse((r) => r.url().includes(`/api/admin/surveys/${body.id}`) && r.request().method() === 'PUT')
  await page.getByRole('button', { name: '儲存' }).click()
  expect((await (await put).json()).sections[0].questions[0].settings.exclusive_options).toBeUndefined()
})

test('帶入選項：後面的方格題只調查第一題選了的功能', async ({ page, request }, info) => {
  test.skip(info.project.name === 'mobile', '問卷編輯以桌機操作為主')
  await login(page)
  await page.getByRole('link', { name: '＋ 新增問卷' }).click()
  await page.getByLabel('問卷標題').fill(`[E2E] 帶入選項 ${Date.now()}`)
  await page.getByRole('combobox').filter({ hasText: '草稿' }).selectOption('published')

  // 第 1 題：多選
  const q1 = page.locator('.qe.expanded')
  await q1.getByLabel('問題標題').fill('請問您使用過以下哪些功能')
  await q1.getByLabel('題型').selectOption('checkbox')
  await q1.getByRole('button', { name: '☰ 快速新增' }).click()
  await page.getByRole('dialog', { name: '快速新增選項' }).getByTestId('bulk-text').fill('匯入\n匯出\n存檔\n刪除')
  await page.getByRole('dialog', { name: '快速新增選項' }).getByRole('button', { name: '取代' }).click()
  await q1.getByText('必填').click()

  // 第 2、3 題：單選方格，帶入第 1 題的選項
  const addGrid = async (title, columns) => {
    await page.getByRole('button', { name: '＋ 新增題目' }).click()
    const q = page.locator('.qe.expanded')
    await q.getByLabel('問題標題').fill(title)
    await q.getByLabel('題型').selectOption('grid_radio')
    await q.getByTestId('carry-toggle').check()
    await expect(q.getByLabel('帶入選項的來源題目')).toHaveValue(/.+/)
    await expect(q.getByLabel('列 1', { exact: true })).toHaveValue('匯入')
    await expect(q.getByLabel('列 4', { exact: true })).toHaveValue('刪除')
    await q.getByRole('button', { name: '☰ 快速新增' }).nth(1).click()
    const dialog = page.getByRole('dialog', { name: '快速新增欄' })
    await dialog.getByTestId('bulk-text').fill(columns.join('\n'))
    await dialog.getByRole('button', { name: '取代' }).click()
    await q.getByText('必填').click()
  }
  await addGrid('對這些功能的滿意度', ['1', '2', '3', '4', '5'])
  await addGrid('是否需要保留這些功能', ['是', '否'])

  const saved = page.waitForResponse((r) => r.url().includes('/api/admin/surveys') && r.request().method() === 'POST')
  await page.getByRole('button', { name: '儲存' }).click()
  const res = await saved
  expect(res.status(), await res.text()).toBe(201)
  const body = await res.json()
  created.push(body.id)
  const [used, rating, keep] = body.sections[0].questions
  expect(rating.settings).toMatchObject({ carry_from: used.key, rows: ['匯入', '匯出', '存檔', '刪除'], columns: ['1', '2', '3', '4', '5'] })
  expect(keep.settings).toMatchObject({ carry_from: used.key, columns: ['是', '否'] })

  // 前台：選「匯入」、「刪除」後，兩題都只出現這兩列
  await page.goto(`/survey/${body.id}`)
  const ratingQ = page.locator(`[data-question="${rating.key}"]`)
  const keepQ = page.locator(`[data-question="${keep.key}"]`)
  await expect(ratingQ).toHaveCount(0)
  const usedQ = page.locator(`[data-question="${used.key}"]`)
  await usedQ.getByLabel('匯入').check()
  await usedQ.getByLabel('刪除').check()
  await expect(ratingQ.locator('.grid-table tbody th')).toHaveText(['匯入', '刪除'])
  await expect(keepQ.locator('.grid-table tbody th')).toHaveText(['匯入', '刪除'])

  await ratingQ.getByRole('radio', { name: '匯入 - 5' }).check()
  await ratingQ.getByRole('radio', { name: '刪除 - 3' }).check()
  await keepQ.getByRole('radio', { name: '匯入 - 是' }).check()
  await keepQ.getByRole('radio', { name: '刪除 - 否' }).check()
  await page.getByRole('button', { name: '送出' }).click()
  await expect(page.getByTestId('done')).toBeVisible()
  const list = await request.get(`/api/admin/surveys/${body.id}/responses?page_size=1`, { headers: await apiLogin(request) })
  expect((await list.json()).items[0].answers).toEqual({
    [used.key]: ['匯入', '刪除'],
    [rating.key]: { 匯入: '5', 刪除: '3' },
    [keep.key]: { 匯入: '是', 刪除: '否' },
  })
})
