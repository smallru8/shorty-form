import { reactive } from 'vue'

/**
 * 網站設定（由後端 env 決定，例如 SITE_TITLE）。
 * title 為空字串時，前台依語言顯示預設名稱、後台顯示「問卷系統」。
 */
export const site = reactive({ title: '' })

export const ADMIN_DEFAULT_TITLE = '問卷系統'

/** 啟動時讀取網站設定；失敗或逾時就用預設值，不影響頁面顯示 */
export async function loadSiteConfig(timeoutMs = 3000) {
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null
  const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null
  try {
    const res = await fetch('/api/public/site', { signal: ctrl?.signal })
    if (res.ok) {
      const data = await res.json()
      site.title = typeof data?.title === 'string' ? data.title.trim() : ''
    }
  } catch {
    /* 使用預設標題 */
  } finally {
    if (timer) clearTimeout(timer)
  }
  return site
}

export function adminSiteTitle() {
  return site.title || ADMIN_DEFAULT_TITLE
}
