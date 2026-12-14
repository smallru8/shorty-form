import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import LoginPage from './LoginPage.vue'
import { auth } from '../../api.js'

function respond(status, json) {
  return new Response(JSON.stringify(json), { status, headers: { 'Content-Type': 'application/json' } })
}

async function setup(fetchImpl) {
  globalThis.fetch = vi.fn(fetchImpl)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/login', component: LoginPage },
      { path: '/admin', component: { template: '<div>home</div>' } },
    ],
  })
  router.push('/admin/login')
  await router.isReady()
  const wrapper = mount(LoginPage, { global: { plugins: [router] } })
  return { wrapper, router }
}

async function enterPassword(wrapper) {
  await wrapper.find('input[autocomplete="username"]').setValue('amy')
  await wrapper.find('input[type="password"]').setValue('secret-pw')
  await wrapper.find('form').trigger('submit')
  await flushPromises()
}

beforeEach(() => auth.clear())
afterEach(() => vi.restoreAllMocks())

describe('LoginPage', () => {
  it('沒有綁 TOTP：密碼正確直接進後台', async () => {
    const { wrapper, router } = await setup(async () => respond(200, { access_token: 't', username: 'amy', role: 'admin' }))
    await enterPassword(wrapper)
    expect(wrapper.find('[data-testid="totp-form"]').exists()).toBe(false)
    expect(router.currentRoute.value.path).toBe('/admin')
  })

  it('有綁 TOTP：顯示驗證碼步驟，驗證成功才進後台', async () => {
    const { wrapper, router } = await setup(async (url, init) => {
      if (url.endsWith('/login')) return respond(200, { totp_required: true, ticket: 'tkt' })
      const body = JSON.parse(init.body)
      return body.code === '123456'
        ? respond(200, { access_token: 't2', username: 'amy', role: 'viewer' })
        : respond(401, { detail: '驗證碼錯誤' })
    })
    await enterPassword(wrapper)
    const form = wrapper.find('[data-testid="totp-form"]')
    expect(form.exists()).toBe(true)
    expect(auth.token).toBeNull()

    const button = form.find('button.btn-primary')
    await wrapper.find('[data-testid="totp-code"]').setValue('12345')
    expect(button.attributes('disabled')).toBeDefined()

    await wrapper.find('[data-testid="totp-code"]').setValue('000000')
    await wrapper.find('[data-testid="totp-form"]').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain('驗證碼錯誤')
    expect(wrapper.find('[data-testid="totp-form"]').exists()).toBe(true) // 仍可重試

    await wrapper.find('[data-testid="totp-code"]').setValue('123 456')
    await wrapper.find('[data-testid="totp-form"]').trigger('submit')
    await flushPromises()
    expect(auth.token).toBe('t2')
    expect(router.currentRoute.value.path).toBe('/admin')
  })

  it('票券逾時：回到輸入密碼', async () => {
    const { wrapper } = await setup(async (url) =>
      url.endsWith('/login')
        ? respond(200, { totp_required: true, ticket: 'tkt' })
        : respond(401, { detail: '登入驗證已逾時，請重新輸入帳號密碼' }),
    )
    await enterPassword(wrapper)
    await wrapper.find('[data-testid="totp-code"]').setValue('123456')
    await wrapper.find('[data-testid="totp-form"]').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-testid="totp-form"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('已逾時')
  })
})
