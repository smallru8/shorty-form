// 前台多語系：简体中文（zh-CN）、繁體中文（zh-TW）、English（en）
//
// 語言決定順序：
//   1. 網址 ?lang=zh-CN|zh-TW|en（方便發送指定語言的問卷連結）
//   2. 使用者先前手動切換的語言（localStorage）
//   3. navigator.language
//   4. 無法判斷時使用简体中文
import { createI18n } from 'vue-i18n'
import zhCN from './locales/zh-CN.js'
import zhTW from './locales/zh-TW.js'
import en from './locales/en.js'

export const DEFAULT_LOCALE = 'zh-CN'
export const LOCALES = [
  { code: 'zh-CN', label: '简体中文' },
  { code: 'zh-TW', label: '繁體中文' },
  { code: 'en', label: 'English' },
]
const SUPPORTED = LOCALES.map((l) => l.code)
const STORAGE_KEY = 'survey_locale'

/** 將任意語言標籤對應到支援的語系，無法判斷則回傳 null */
export function normalizeLocale(tag) {
  if (typeof tag !== 'string' || !tag.trim()) return null
  const lower = tag.trim().toLowerCase().replace('_', '-')
  if (lower === 'en' || lower.startsWith('en-')) return 'en'
  if (lower === 'zh' || lower.startsWith('zh-')) {
    // 繁體：zh-TW / zh-HK / zh-MO / zh-Hant(-*)；其餘 zh、zh-CN、zh-SG、zh-Hans 皆為简体
    if (/^zh-(hant|tw|hk|mo)\b/.test(lower)) return 'zh-TW'
    return 'zh-CN'
  }
  return null
}

/** 依 navigator.language 決定預設語言，不確定時使用简体中文 */
export function detectLocale(language = typeof navigator !== 'undefined' ? navigator.language : undefined) {
  return normalizeLocale(language) || DEFAULT_LOCALE
}

function readStored() {
  try {
    const v = localStorage.getItem(STORAGE_KEY)
    return SUPPORTED.includes(v) ? v : null
  } catch {
    return null
  }
}

function fromUrl() {
  try {
    const v = new URLSearchParams(window.location.search).get('lang')
    return SUPPORTED.includes(v) ? v : normalizeLocale(v)
  } catch {
    return null
  }
}

export function initialLocale() {
  return fromUrl() || readStored() || detectLocale()
}

export function createAppI18n(locale = initialLocale()) {
  return createI18n({
    legacy: false,
    locale,
    fallbackLocale: DEFAULT_LOCALE,
    messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en },
  })
}

function applyDocumentLang(locale) {
  if (typeof document !== 'undefined') document.documentElement.lang = locale === 'en' ? 'en' : locale === 'zh-TW' ? 'zh-Hant-TW' : 'zh-Hans-CN'
}

/** 切換語言並記住使用者的選擇 */
export function setLocale(i18n, locale) {
  if (!SUPPORTED.includes(locale)) return
  i18n.global.locale.value = locale
  applyDocumentLang(locale)
  try {
    localStorage.setItem(STORAGE_KEY, locale)
  } catch {
    /* 私密模式等情況忽略 */
  }
}

const i18n = createAppI18n()
applyDocumentLang(i18n.global.locale.value)
export default i18n
