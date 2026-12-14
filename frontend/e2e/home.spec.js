// 首頁：只顯示網站標題（SITE_TITLE），不顯示問卷連結提示與後台入口
import { expect, test } from '@playwright/test'
import { expectNoHorizontalScroll } from './helpers.js'

test('首頁不顯示問卷連結提示與前往後台按鈕', async ({ page, request }) => {
  const { title } = await (await request.get('/api/public/site')).json()
  await page.goto('/?lang=zh-TW')
  const expected = title || '問卷系統'
  await expect(page.getByTestId('site-title')).toHaveText(expected)
  await expect(page).toHaveTitle(expected)
  await expect(page.locator('a[href^="/admin"]')).toHaveCount(0)
  await expect(page.getByText('/survey/')).toHaveCount(0)
  await expectNoHorizontalScroll(page)
})

test('後台登入頁與分頁標題使用網站標題', async ({ page, request }) => {
  const { title } = await (await request.get('/api/public/site')).json()
  await page.goto('/admin/login')
  await expect(page.getByTestId('site-title')).toHaveText(title || '問卷系統')
  await expect(page).toHaveTitle(`後台登入｜${title || '問卷系統'}`)
})
