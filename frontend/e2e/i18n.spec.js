// 前台多語系：依瀏覽器語言決定預設、切換語言、記住選擇
import { expect, test } from '@playwright/test'
import { apiLogin, createSurvey, deleteSurvey, expectNoHorizontalScroll, question, xuanwuSurvey } from './helpers.js'

let headers
let survey

test.beforeAll(async ({ request }) => {
  headers = await apiLogin(request)
  // 不設定自訂感謝訊息，才能驗證預設訊息有翻譯
  survey = await createSurvey(request, headers, xuanwuSurvey({ submit_message: '' }))
})
test.afterAll(async ({ request }) => {
  if (survey) await deleteSurvey(request, headers, survey.id)
})

const nextButton = (page) => page.locator('form button[type=submit]')

for (const [browserLocale, expected, nextText, required] of [
  ['zh-CN', 'zh-CN', '下一页', '此题为必填'],
  ['zh-TW', 'zh-TW', '下一頁', '此題為必填'],
  ['zh-HK', 'zh-TW', '下一頁', '此題為必填'],
  ['en-US', 'en', 'Next', 'This question is required'],
  ['ja-JP', 'zh-CN', '下一页', '此题为必填'],
  ['fr-FR', 'zh-CN', '下一页', '此题为必填'],
]) {
  test.describe(`瀏覽器語言 ${browserLocale}`, () => {
    test.use({ locale: browserLocale })

    test(`預設顯示 ${expected}`, async ({ page }) => {
      await page.goto(`/survey/${survey.id}`)
      await expect(page.getByTestId('language-switcher')).toHaveValue(expected)
      await expect(nextButton(page)).toHaveText(nextText)
      await nextButton(page).click()
      await expect(question(page, 'q1').locator('.q-error')).toContainText(required)
      expect(await page.evaluate(() => document.documentElement.lang)).toMatch(expected === 'en' ? /^en/ : /^zh/)
    })
  })
}

test.describe('切換語言', () => {
  test.use({ locale: 'en-US' })

  test('切換後即時更新、重新整理後仍保留', async ({ page }) => {
    await page.goto(`/survey/${survey.id}?account=i18n-user`)
    await expect(page.getByTestId('account')).toContainText('Account:')

    // 已顯示的錯誤訊息也要跟著換語言
    await nextButton(page).click()
    await expect(question(page, 'q1').locator('.q-error')).toContainText('This question is required')

    await page.getByTestId('language-switcher').selectOption('zh-TW')
    await expect(nextButton(page)).toHaveText('下一頁')
    await expect(question(page, 'q1').locator('.q-error')).toContainText('此題為必填')
    await expect(page.getByTestId('account')).toContainText('填寫帳號')

    await page.getByTestId('language-switcher').selectOption('zh-CN')
    await expect(nextButton(page)).toHaveText('下一页')

    await page.reload()
    await expect(page.getByTestId('language-switcher')).toHaveValue('zh-CN')
    await expect(nextButton(page)).toHaveText('下一页')
    await expectNoHorizontalScroll(page)
  })

  test('填完送出後的預設感謝訊息依語言顯示', async ({ page }) => {
    await page.goto(`/survey/${survey.id}`)
    await question(page, 'q1').getByLabel('否').check()
    await nextButton(page).click()
    await question(page, 'q5').locator('select').selectOption('研發')
    const grid = question(page, 'q6')
    for (const [row, col] of [['速度', '好'], ['穩定', '普通']]) {
      const table = grid.locator('.grid-table')
      if (await table.isVisible()) await table.getByLabel(`${row} - ${col}`).check()
      else await grid.locator('.grid-row', { hasText: row }).getByLabel(col).check()
    }
    await nextButton(page).click()
    await expect(page.getByTestId('done')).toContainText('Thank you for your response!')
    await page.getByTestId('language-switcher').selectOption('zh-TW')
    await expect(page.getByTestId('done')).toContainText('感謝您的填寫！')
  })

  test('?lang= 指定語言', async ({ page }) => {
    await page.goto(`/survey/${survey.id}?lang=zh-TW`)
    await expect(page.getByTestId('language-switcher')).toHaveValue('zh-TW')
  })

  test('錯誤頁也會翻譯', async ({ page }) => {
    await page.goto('/survey/999999')
    await expect(page.getByTestId('load-error')).toContainText('could not be found')
  })
})
