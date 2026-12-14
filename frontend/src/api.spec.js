import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { adminApi, auth } from './api.js'

function mockFetch(handler) {
  const calls = []
  globalThis.fetch = vi.fn(async (url, init) => {
    calls.push({ url, init, body: init?.body ? JSON.parse(init.body) : undefined })
    const { status = 200, json } = handler(url, init)
    return new Response(JSON.stringify(json), { status, headers: { 'Content-Type': 'application/json' } })
  })
  return calls
}

beforeEach(() => auth.clear())
afterEach(() => vi.restoreAllMocks())

describe('auth 角色', () => {
  it.each([
    ['viewer', { viewer: true, editor: false, admin: false }],
    ['editor', { viewer: true, editor: true, admin: false }],
    ['admin', { viewer: true, editor: true, admin: true }],
  ])('%s', (role, expected) => {
    auth.set('t', 'u', role)
    for (const [min, ok] of Object.entries(expected)) expect(auth.hasRole(min)).toBe(ok)
    expect(auth.canEdit).toBe(expected.editor)
    expect(auth.isAdmin).toBe(expected.admin)
  })

  it('未知角色沒有任何權限', () => {
    auth.set('t', 'u', 'root')
    expect(auth.hasRole('viewer')).toBe(false)
  })

  it('角色存入 localStorage，登出後清除', () => {
    auth.set('t', 'u', 'editor')
    expect(localStorage.getItem('survey_admin_role')).toBe('editor')
    auth.clear()
    expect(localStorage.getItem('survey_admin_role')).toBeNull()
    expect(auth.token).toBeNull()
  })
})

describe('登入', () => {
  it('不需要 TOTP 時直接登入並記錄角色', async () => {
    mockFetch(() => ({ json: { access_token: 'tok', username: 'amy', role: 'editor' } }))
    const data = await adminApi.login('amy', 'pw')
    expect(data.totp_required).toBeUndefined()
    expect(auth.token).toBe('tok')
    expect(auth.role).toBe('editor')
  })

  it('需要 TOTP 時不保存票券，第二步驟才取得權杖', async () => {
    const calls = mockFetch((url) =>
      url.endsWith('/login')
        ? { json: { totp_required: true, ticket: 'tkt' } }
        : { json: { access_token: 'tok2', username: 'amy', role: 'viewer' } },
    )
    const step = await adminApi.login('amy', 'pw')
    expect(step).toEqual({ totp_required: true, ticket: 'tkt' })
    expect(auth.token).toBeNull()

    await adminApi.loginTotp('tkt', '123456')
    expect(calls[1].url).toBe('/api/admin/login/totp')
    expect(calls[1].body).toEqual({ ticket: 'tkt', code: '123456' })
    expect(auth.token).toBe('tok2')
    expect(auth.role).toBe('viewer')
  })

  it('改密碼後換成新權杖，不會被登出', async () => {
    auth.set('old', 'amy', 'admin')
    const calls = mockFetch(() => ({ json: { ok: true, access_token: 'new', username: 'amy', role: 'admin' } }))
    await adminApi.changePassword('a', 'bbbbbbbb')
    expect(calls[0].init.headers.Authorization).toBe('Bearer old')
    expect(auth.token).toBe('new')
  })

  it('me() 以伺服器回傳的角色為準', async () => {
    auth.set('t', 'amy', 'admin')
    mockFetch(() => ({ json: { username: 'amy', role: 'viewer', totp_enabled: false } }))
    await adminApi.me()
    expect(auth.role).toBe('viewer')
    expect(auth.token).toBe('t')
  })
})
