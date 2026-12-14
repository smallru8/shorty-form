import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createAppI18n } from './i18n/index.js'
import { ADMIN_DEFAULT_TITLE, adminSiteTitle, loadSiteConfig, site } from './site.js'
import HomePage from './views/public/HomePage.vue'

afterEach(() => {
  site.title = ''
  vi.restoreAllMocks()
})

function mockFetch(impl) {
  globalThis.fetch = vi.fn(impl)
}

describe('loadSiteConfig', () => {
  it('讀取 SITE_TITLE', async () => {
    mockFetch(async () => new Response(JSON.stringify({ title: ' Discord調查 ' }), { status: 200 }))
    await loadSiteConfig()
    expect(fetch).toHaveBeenCalledWith('/api/public/site', expect.anything())
    expect(site.title).toBe('Discord調查')
    expect(adminSiteTitle()).toBe('Discord調查')
  })

  it('未設定或連線失敗時使用預設', async () => {
    mockFetch(async () => new Response(JSON.stringify({ title: '' }), { status: 200 }))
    await loadSiteConfig()
    expect(adminSiteTitle()).toBe(ADMIN_DEFAULT_TITLE)
    mockFetch(async () => {
      throw new TypeError('network')
    })
    await expect(loadSiteConfig()).resolves.toBeDefined()
    expect(site.title).toBe('')
  })
})

describe('HomePage', () => {
  async function mountHome(locale) {
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: HomePage }] })
    router.push('/')
    await router.isReady()
    return mount(HomePage, { global: { plugins: [router, createAppI18n(locale)] } })
  }

  it('不顯示問卷連結提示與前往後台按鈕', async () => {
    const w = await mountHome('zh-TW')
    expect(w.find('a').exists()).toBe(false)
    expect(w.text()).not.toContain('/survey/')
    expect(w.text()).not.toContain('後台')
  })

  it.each([
    ['zh-CN', '问卷系统'],
    ['zh-TW', '問卷系統'],
    ['en', 'Survey'],
  ])('未設定 SITE_TITLE 時依語言顯示預設標題（%s）', async (locale, expected) => {
    const w = await mountHome(locale)
    expect(w.get('[data-testid="site-title"]').text()).toBe(expected)
    expect(document.title).toBe(expected)
  })

  it('設定 SITE_TITLE 後各語言都顯示同一標題', async () => {
    site.title = 'Discord滿意度調查'
    const w = await mountHome('en')
    expect(w.get('[data-testid="site-title"]').text()).toBe('Discord滿意度調查')
    await nextTick()
    expect(document.title).toBe('Discord滿意度調查')
  })
})
