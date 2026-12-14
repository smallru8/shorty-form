import { reactive } from 'vue'

const TOKEN_KEY = 'survey_admin_token'
const USER_KEY = 'survey_admin_user'
const ROLE_KEY = 'survey_admin_role'

const ROLE_RANK = { viewer: 0, editor: 1, admin: 2 }
export const ROLE_LABELS = { viewer: '只可讀問卷', editor: '可建立問卷', admin: '管理員' }

function readStorage(key) {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}
function writeStorage(key, value) {
  try {
    if (value === null) localStorage.removeItem(key)
    else localStorage.setItem(key, value)
  } catch {
    /* 私密模式等情況忽略 */
  }
}

// role 只用來決定畫面上顯示哪些按鈕；實際權限一律由後端檢查
export const auth = reactive({
  token: readStorage(TOKEN_KEY),
  username: readStorage(USER_KEY),
  role: readStorage(ROLE_KEY) || 'viewer',
  set(token, username, role) {
    this.token = token
    this.username = username
    this.role = role || 'viewer'
    writeStorage(TOKEN_KEY, token)
    writeStorage(USER_KEY, username)
    writeStorage(ROLE_KEY, role || null)
  },
  /** 後端回傳新權杖時（改密碼、綁定/解除 TOTP）更新，避免目前裝置被登出 */
  applyTokenResponse(data) {
    if (data?.access_token) this.set(data.access_token, data.username, data.role)
  },
  clear() {
    this.set(null, null, null)
  },
  hasRole(minimum) {
    return (ROLE_RANK[this.role] ?? -1) >= ROLE_RANK[minimum]
  },
  get canEdit() {
    return this.hasRole('editor')
  },
  get isAdmin() {
    return this.hasRole('admin')
  },
})

export class ApiError extends Error {
  constructor(status, detail) {
    const message =
      typeof detail === 'string' ? detail : detail?.message || (Array.isArray(detail) ? '資料格式錯誤' : '發生錯誤')
    super(message)
    this.status = status
    this.detail = detail
    this.code = typeof detail === 'object' && detail ? detail.code : undefined
  }
}

function qs(params) {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params || {})) {
    if (v !== undefined && v !== null && v !== '') p.set(k, v)
  }
  const s = p.toString()
  return s ? `?${s}` : ''
}

async function request(method, path, { body, form, params, admin = false, raw = false } = {}) {
  const headers = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (admin && auth.token) headers.Authorization = `Bearer ${auth.token}`
  let res
  try {
    res = await fetch(`/api${path}${qs(params)}`, {
      method,
      headers,
      body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
    })
  } catch {
    throw new ApiError(0, { code: 'network', message: '無法連線到伺服器，請稍後再試' })
  }
  if (admin && res.status === 401) {
    auth.clear()
    const redirect = encodeURIComponent(location.pathname + location.search)
    if (!location.pathname.startsWith('/admin/login')) location.assign(`/admin/login?redirect=${redirect}`)
    throw new ApiError(401, '請重新登入')
  }
  if (!res.ok) {
    let detail = res.statusText
    try {
      detail = (await res.json()).detail ?? detail
    } catch {
      /* 非 JSON */
    }
    throw new ApiError(res.status, detail)
  }
  if (raw) return res
  if (res.status === 204) return null
  return res.json()
}

// ---------------------------------------------------------------- 前台

export const publicApi = {
  getSurvey: (id, account) => request('GET', `/public/surveys/${id}`, { params: { account } }),
  submit: (id, account, payload) =>
    request('POST', `/public/surveys/${id}/responses`, { params: { account }, body: payload }),
}

// ---------------------------------------------------------------- 後台

export const adminApi = {
  /** 回傳 { totp_required: true, ticket } 時需再呼叫 loginTotp */
  async login(username, password) {
    const data = await request('POST', '/admin/login', { body: { username, password } })
    if (!data.totp_required) auth.applyTokenResponse(data)
    return data
  },
  async loginTotp(ticket, code) {
    const data = await request('POST', '/admin/login/totp', { body: { ticket, code } })
    auth.applyTokenResponse(data)
    return data
  },
  logout: () => auth.clear(),
  async me() {
    const data = await request('GET', '/admin/me', { admin: true })
    auth.set(auth.token, data.username, data.role)
    return data
  },
  async changePassword(old_password, new_password) {
    const data = await request('POST', '/admin/me/password', { admin: true, body: { old_password, new_password } })
    auth.applyTokenResponse(data)
    return data
  },
  totpSetup: () => request('POST', '/admin/me/totp/setup', { admin: true }),
  async totpEnable(code) {
    const data = await request('POST', '/admin/me/totp/enable', { admin: true, body: { code } })
    auth.applyTokenResponse(data)
    return data
  },
  async totpDisable(password, code) {
    const data = await request('POST', '/admin/me/totp/disable', { admin: true, body: { password, code } })
    auth.applyTokenResponse(data)
    return data
  },
  /** 上傳選項圖片，回傳 { id, url, width, height } */
  uploadImage(file) {
    const form = new FormData()
    form.append('file', file)
    return request('POST', '/admin/uploads/images', { admin: true, form })
  },
  listUsers: () => request('GET', '/admin/users', { admin: true }),
  createUser: (data) => request('POST', '/admin/users', { admin: true, body: data }),
  updateUser: (id, data) => request('PATCH', `/admin/users/${id}`, { admin: true, body: data }),
  resetUserPassword: (id, password) =>
    request('POST', `/admin/users/${id}/password`, { admin: true, body: { password } }),
  resetUserTotp: (id) => request('DELETE', `/admin/users/${id}/totp`, { admin: true }),
  deleteUser: (id) => request('DELETE', `/admin/users/${id}`, { admin: true }),
  listSurveys: (q) => request('GET', '/admin/surveys', { admin: true, params: { q } }),
  getSurvey: (id) => request('GET', `/admin/surveys/${id}`, { admin: true }),
  createSurvey: (data) => request('POST', '/admin/surveys', { admin: true, body: data }),
  updateSurvey: (id, data) => request('PUT', `/admin/surveys/${id}`, { admin: true, body: data }),
  setStatus: (id, status) => request('PATCH', `/admin/surveys/${id}/status`, { admin: true, body: { status } }),
  duplicate: (id) => request('POST', `/admin/surveys/${id}/duplicate`, { admin: true }),
  deleteSurvey: (id) => request('DELETE', `/admin/surveys/${id}`, { admin: true }),
  listResponses: (id, params) => request('GET', `/admin/surveys/${id}/responses`, { admin: true, params }),
  deleteResponse: (id, rid) => request('DELETE', `/admin/surveys/${id}/responses/${rid}`, { admin: true }),
  stats: (id, params) => request('GET', `/admin/surveys/${id}/stats`, { admin: true, params }),
  async download(id, format, params) {
    const res = await request('GET', `/admin/surveys/${id}/export`, {
      admin: true,
      raw: true,
      params: { ...params, format },
    })
    await saveDownload(res, `survey-${id}.${format}`)
  },
  /** 匯出問卷（題目設定 + 被引用的圖片）為 .zip */
  async downloadPackage(id) {
    const res = await request('GET', `/admin/surveys/${id}/package`, { admin: true, raw: true })
    await saveDownload(res, `survey-${id}.zip`)
  },
  /** 上傳 .zip 匯入為新的草稿問卷，回傳新問卷 */
  importPackage(file) {
    const form = new FormData()
    form.append('file', file)
    return request('POST', '/admin/surveys/import', { admin: true, form })
  },
}

/** 以伺服器提供的檔名（Content-Disposition）儲存下載內容 */
async function saveDownload(res, fallbackName) {
  const blob = await res.blob()
  const disposition = res.headers.get('Content-Disposition') || ''
  const match = /filename\*=UTF-8''([^;]+)/.exec(disposition)
  const name = match ? decodeURIComponent(match[1]) : fallbackName
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

/** 選項圖片識別碼 → 網址（識別碼由伺服器產生，格式固定） */
export function imageUrl(id) {
  return /^[0-9a-f]{32}.(png|jpg|gif|webp)$/.test(id || '') ? `/api/uploads/${id}` : ''
}

export function formatDateTime(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
