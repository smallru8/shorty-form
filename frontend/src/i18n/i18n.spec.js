import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import cases from '@shared/logic-cases.json'
import { createAppI18n, DEFAULT_LOCALE, detectLocale, initialLocale, LOCALES, normalizeLocale, setLocale } from './index.js'
import zhCN from './locales/zh-CN.js'
import zhTW from './locales/zh-TW.js'
import en from './locales/en.js'
import SurveyForm from '../components/SurveyForm.vue'
import LanguageSwitcher from '../components/LanguageSwitcher.vue'
import { validateSubmission } from '../logic/validation.js'

beforeAll(() => {
  window.scrollTo = () => {}
  Element.prototype.scrollIntoView = () => {}
})
afterEach(() => {
  localStorage.clear()
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

describe('依 navigator.language 決定預設語言', () => {
  it.each([
    ['zh-CN', 'zh-CN'],
    ['zh-SG', 'zh-CN'],
    ['zh-Hans-CN', 'zh-CN'],
    ['zh', 'zh-CN'],
    ['zh-TW', 'zh-TW'],
    ['zh-HK', 'zh-TW'],
    ['zh-MO', 'zh-TW'],
    ['zh-Hant', 'zh-TW'],
    ['zh-Hant-HK', 'zh-TW'],
    ['zh_TW', 'zh-TW'],
    ['en', 'en'],
    ['en-US', 'en'],
    ['en-GB', 'en'],
    ['EN-us', 'en'],
  ])('%s → %s', (lang, expected) => {
    expect(detectLocale(lang)).toBe(expected)
  })

  it.each(['ja-JP', 'ko', 'fr-FR', 'english', '', null])('無法判斷（%s）時使用简体中文', (lang) => {
    expect(detectLocale(lang)).toBe('zh-CN')
  })

  it('預設語言為简体中文', () => {
    expect(DEFAULT_LOCALE).toBe('zh-CN')
    expect(normalizeLocale('de')).toBeNull()
  })

  it('實際讀取 navigator.language', () => {
    vi.stubGlobal('navigator', { language: 'zh-TW' })
    expect(detectLocale()).toBe('zh-TW')
    vi.stubGlobal('navigator', { language: 'ja' })
    expect(detectLocale()).toBe('zh-CN')
  })

  it('優先順序：?lang= > 使用者選擇 > navigator.language', () => {
    vi.stubGlobal('navigator', { language: 'en-US' })
    expect(initialLocale()).toBe('en')
    localStorage.setItem('survey_locale', 'zh-TW')
    expect(initialLocale()).toBe('zh-TW')
    window.history.replaceState(null, '', '/survey/1?lang=zh-CN')
    expect(initialLocale()).toBe('zh-CN')
    window.history.replaceState(null, '', '/survey/1?lang=xx')
    expect(initialLocale()).toBe('zh-TW')
  })
})

describe('語系檔', () => {
  const flatten = (obj, prefix = '') =>
    Object.entries(obj).flatMap(([k, v]) => (typeof v === 'object' ? flatten(v, `${prefix}${k}.`) : [`${prefix}${k}`]))

  it('三種語言的 key 完全一致', () => {
    const base = flatten(zhCN).sort()
    expect(flatten(zhTW).sort()).toEqual(base)
    expect(flatten(en).sort()).toEqual(base)
  })

  it('沒有空白翻譯', () => {
    for (const msgs of [zhCN, zhTW, en]) {
      for (const key of flatten(msgs)) {
        const value = key.split('.').reduce((o, k) => o[k], msgs)
        expect(value.trim(), key).not.toBe('')
      }
    }
  })

  it('驗證邏輯產生的每個錯誤代碼都有翻譯', () => {
    const keys = new Set()
    for (const c of cases.validation) {
      const r = validateSubmission(cases.definitions[c.definition], c.answers, c.others || {})
      for (const e of Object.values(r.errors)) if (e.key) keys.add(e.key)
    }
    expect(keys.size).toBeGreaterThan(5)
    for (const key of keys) for (const msgs of [zhCN, zhTW, en]) expect(msgs.validation[key], key).toBeTruthy()
  })

  it('切換器列出三種語言', () => {
    expect(LOCALES.map((l) => l.code)).toEqual(['zh-CN', 'zh-TW', 'en'])
  })
})

describe('畫面翻譯', () => {
  const xuanwu = cases.definitions.xuanwu

  it.each([
    ['zh-CN', '此题为必填', '提交'],
    ['zh-TW', '此題為必填', '送出'],
    ['en', 'This question is required', 'Submit'],
  ])('%s：按鈕與驗證訊息', async (locale, required, submit) => {
    const w = mount(SurveyForm, { props: { survey: xuanwu }, global: { plugins: [createAppI18n(locale)] } })
    expect(w.find('button[type=submit]').text()).toBe(submit)
    await w.find('form').trigger('submit')
    await nextTick()
    expect(w.find('.q-error').text()).toContain(required)
  })

  it('後台自訂的錯誤訊息不翻譯', async () => {
    const survey = {
      sections: [
        {
          key: 's',
          questions: [
            { key: 'id', type: 'short_text', title: 'ID', settings: { validation: { type: 'regex', pattern: '\\d+', message: '請輸入員工編號' } } },
          ],
        },
      ],
    }
    const w = mount(SurveyForm, { props: { survey }, global: { plugins: [createAppI18n('en')] } })
    await w.find('input').setValue('abc')
    await w.find('form').trigger('submit')
    await nextTick()
    expect(w.find('.q-error').text()).toContain('請輸入員工編號')
  })

  it('切換語言即時更新畫面並記住選擇', async () => {
    const i18n = createAppI18n('zh-CN')
    const w = mount(
      { components: { SurveyForm, LanguageSwitcher }, template: '<LanguageSwitcher /><SurveyForm :survey="s" />', data: () => ({ s: xuanwu }) },
      { global: { plugins: [i18n] } },
    )
    expect(w.find('button[type=submit]').text()).toBe('提交')
    setLocale(i18n, 'en')
    await nextTick()
    expect(w.find('button[type=submit]').text()).toBe('Submit')
    expect(w.find('[data-testid=language-switcher]').element.value).toBe('en')
    expect(localStorage.getItem('survey_locale')).toBe('en')
    expect(document.documentElement.lang).toBe('en')
  })
})
