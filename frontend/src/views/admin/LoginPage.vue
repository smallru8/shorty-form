<script setup>
import { nextTick, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { adminApi } from '../../api.js'
import { adminSiteTitle } from '../../site.js'

const router = useRouter()
const route = useRoute()
const username = ref('')
const password = ref('')
const code = ref('')
const ticket = ref('')
const codeInput = ref(null)
const error = ref('')
const loading = ref(false)

function done() {
  const redirect =
    typeof route.query.redirect === 'string' && route.query.redirect.startsWith('/admin')
      ? route.query.redirect
      : '/admin'
  router.replace(redirect)
}

async function submitPassword() {
  error.value = ''
  loading.value = true
  try {
    const data = await adminApi.login(username.value.trim(), password.value)
    if (data.totp_required) {
      ticket.value = data.ticket
      password.value = ''
      await nextTick()
      codeInput.value?.focus()
    } else {
      done()
    }
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function submitCode() {
  error.value = ''
  loading.value = true
  try {
    await adminApi.loginTotp(ticket.value, code.value.replace(/\s/g, ''))
    done()
  } catch (e) {
    error.value = e.message
    code.value = ''
    // 票券逾時或錯誤次數過多 → 回到輸入密碼
    if (e.status === 401 && !/^驗證碼錯誤$/.test(e.message)) ticket.value = ''
  } finally {
    loading.value = false
  }
}

function backToPassword() {
  ticket.value = ''
  code.value = ''
  error.value = ''
}
</script>

<template>
  <main class="login">
    <form v-if="!ticket" class="card stack" @submit.prevent="submitPassword">
      <div>
        <h1 data-testid="site-title">{{ adminSiteTitle() }}</h1>
        <p class="muted small">後台登入：請輸入後台帳號</p>
      </div>
      <label class="field">
        <span>帳號</span>
        <input v-model="username" type="text" autocomplete="username" required autofocus />
      </label>
      <label class="field">
        <span>密碼</span>
        <input v-model="password" type="password" autocomplete="current-password" required />
      </label>
      <p v-if="error" class="alert alert-error" role="alert">{{ error }}</p>
      <button class="btn btn-primary full" :disabled="loading || !username || !password">
        {{ loading ? '登入中…' : '登入' }}
      </button>
    </form>

    <form v-else class="card stack" data-testid="totp-form" @submit.prevent="submitCode">
      <div>
        <h1>兩步驟驗證</h1>
        <p class="muted small">請輸入驗證器 App 顯示的 6 位數驗證碼</p>
      </div>
      <label class="field">
        <span>驗證碼</span>
        <input
          ref="codeInput"
          v-model="code"
          class="code"
          type="text"
          inputmode="numeric"
          autocomplete="one-time-code"
          maxlength="7"
          pattern="\s*\d{3}\s?\d{3}\s*"
          placeholder="000000"
          data-testid="totp-code"
          required
        />
      </label>
      <p v-if="error" class="alert alert-error" role="alert">{{ error }}</p>
      <button class="btn btn-primary full" :disabled="loading || code.replace(/\s/g, '').length !== 6">
        {{ loading ? '驗證中…' : '驗證' }}
      </button>
      <button type="button" class="btn btn-ghost full" @click="backToPassword">返回</button>
    </form>
  </main>
</template>

<style scoped>
.login {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}
form {
  width: 100%;
  max-width: 380px;
  border-top: 6px solid var(--primary);
}
h1 {
  font-size: 22px;
  margin: 0;
}
.full {
  width: 100%;
}
.code {
  font-size: 22px;
  letter-spacing: 0.3em;
  text-align: center;
  font-variant-numeric: tabular-nums;
}
</style>
