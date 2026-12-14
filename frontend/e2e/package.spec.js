// 問卷匯出／匯入（.zip）：列表匯出下載、再匯入成新草稿（含圖片）、錯誤顯示、檢視者權限
import { expect, test } from '@playwright/test'
import {
  ADMIN_PASSWORD,
  ADMIN_USER,
  apiLogin,
  createSurvey,
  createUser,
  deleteSurvey,
  deleteUserByName,
  uiLogin,
  xuanwuSurvey,
} from './helpers.js'

// 120x90 PNG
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

async function surveyWithImage(request) {
  const up = await request.post('/api/admin/uploads/images', {
    headers,
    multipart: { file: { name: 'pic.png', mimeType: 'image/png', buffer: PNG } },
  })
  expect(up.ok(), await up.text()).toBeTruthy()
  const { id: imageId } = await up.json()
  const data = xuanwuSurvey({ title: `[E2E] 匯出匯入 ${Date.now()}`, status: 'published' })
  data.sections[0].questions[0].settings = { images: [imageId], option_images: { 是: imageId } }
  const s = await createSurvey(request, headers, data)
  surveys.push(s.id)
  return s
}

async function adminLogin(page) {
  await uiLogin(page, ADMIN_USER, ADMIN_PASSWORD)
  await expect(page.getByRole('heading', { name: '問卷管理' })).toBeVisible()
}

test('從列表匯出 .zip，再匯入成新的草稿問卷（含圖片）', async ({ page, request }) => {
  const s = await surveyWithImage(request)
  await adminLogin(page)
  await page.getByLabel('搜尋問卷').fill(s.title)
  await page.getByLabel('搜尋問卷').press('Enter')
  const item = page.getByTestId('survey-item').filter({ hasText: s.title })
  await expect(item).toHaveCount(1)

  const downloadPromise = page.waitForEvent('download')
  await item.getByRole('button', { name: '匯出 .zip' }).click()
  const download = await downloadPromise
  expect(download.suggestedFilename()).toMatch(/\.zip$/)
  const path = await download.path()

  await page.getByTestId('import-input').setInputFiles(path)
  await expect(page).toHaveURL(/\/admin\/surveys\/[\w-]+\?imported=1/)
  const newId = page.url().match(/surveys\/([\w-]+)\?/)[1]
  surveys.push(newId)
  expect(newId).not.toBe(s.id)
  await expect(page.getByTestId('imported-notice')).toContainText('含 1 張圖片')

  const r = await request.get(`/api/admin/surveys/${newId}`, { headers })
  const copy = await r.json()
  expect(copy.title).toBe(s.title)
  expect(copy.status).toBe('draft')
  const q1 = copy.sections[0].questions[0]
  expect(q1.settings.images).toHaveLength(1)
  expect(q1.settings.option_images['是']).toBe(q1.settings.images[0])
  expect(q1.settings.images[0]).not.toBe(s.sections[0].questions[0].settings.images[0])
  const img = await request.get(`/api/uploads/${q1.settings.images[0]}`)
  expect(img.ok()).toBeTruthy()
  expect(copy.sections[0].questions[1].visible_if.conditions[0].value).toBe('是')
})

test('編輯頁也能匯出 .zip', async ({ page, request }, info) => {
  test.skip(info.project.name === 'mobile', '桌機驗證即可')
  const s = await surveyWithImage(request)
  await adminLogin(page)
  await page.goto(`/admin/surveys/${s.id}`)
  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: '匯出 .zip' }).click()
  expect((await downloadPromise).suggestedFilename()).toMatch(/\.zip$/)
})

test('匯入錯誤的檔案時列出問題，不建立問卷', async ({ page, request }) => {
  await adminLogin(page)
  const before = (await (await request.get('/api/admin/surveys', { headers })).json()).length
  await page.getByTestId('import-input').setInputFiles({
    name: 'bad.zip',
    mimeType: 'application/zip',
    buffer: Buffer.from('this is not a zip'),
  })
  await expect(page.getByTestId('import-error')).toBeVisible()
  await expect(page).not.toHaveURL(/imported=/)
  const after = (await (await request.get('/api/admin/surveys', { headers })).json()).length
  expect(after).toBe(before)
})

test('檢視者可以匯出，但看不到匯入按鈕', async ({ page, request }) => {
  const s = await surveyWithImage(request)
  const name = `e2e_pkg_${Date.now()}_${Math.floor(Math.random() * 1000)}`
  await createUser(request, headers, { username: name, password: 'e2e-pass-12345', role: 'viewer' })
  users.push(name)
  await uiLogin(page, name, 'e2e-pass-12345')
  await expect(page.getByRole('heading', { name: '問卷管理' })).toBeVisible()
  await expect(page.getByRole('button', { name: /匯入問卷/ })).toHaveCount(0)
  await page.getByLabel('搜尋問卷').fill(s.title)
  await page.getByLabel('搜尋問卷').press('Enter')
  const item = page.getByTestId('survey-item').filter({ hasText: s.title })
  const downloadPromise = page.waitForEvent('download')
  await item.getByRole('button', { name: '匯出 .zip' }).click()
  expect((await downloadPromise).suggestedFilename()).toMatch(/\.zip$/)
})
