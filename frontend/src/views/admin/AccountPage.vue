<script setup>
import { onMounted, ref } from 'vue'
import { ROLE_LABELS, adminApi } from '../../api.js'

const me = ref(null)
const loadError = ref('')

// 變更密碼
const oldPw = ref('')
const newPw = ref('')
const confirmPw = ref('')
const pwMsg = ref('')
const pwErr = ref('')

// TOTP
const setup = ref(null) // { secret, otpauth_uri, qr_svg }
const code = ref('')
const disablePw = ref('')
const totpMsg = ref('')
const totpErr = ref('')
const busy = ref(false)

async function load() {
  try {
    me.value = await adminApi.me()
  } catch (e) {
    loadError.value = e.message
  }
}
onMounted(load)

async function changePassword() {
  pwMsg.value = ''
  pwErr.value = ''
  if (newPw.value.length < 8) return (pwErr.value = '新密碼至少 8 個字元')
  if (newPw.value !== confirmPw.value) return (pwErr.value = '兩次輸入的新密碼不一致')
  try {
    await adminApi.changePassword(oldPw.value, newPw.value)
    pwMsg.value = '密碼已更新，其他裝置的登入已失效'
    oldPw.value = newPw.value = confirmPw.value = ''
  } catch (e) {
    pwErr.value = e.message
  }
}

function resetTotpForm() {
  code.value = ''
  disablePw.value = ''
  totpErr.value = ''
}

async function startSetup() {
  resetTotpForm()
  totpMsg.value = ''
  busy.value = true
  try {
    setup.value = await adminApi.totpSetup()
  } catch (e) {
    totpErr.value = e.message
  } finally {
    busy.value = false
  }
}

async function enable() {
  totpErr.value = ''
  busy.value = true
  try {
    await adminApi.totpEnable(code.value.replace(/\s/g, ''))
    setup.value = null
    resetTotpForm()
    totpMsg.value = '已啟用兩步驟驗證，下次登入需輸入驗證碼'
    await load()
  } catch (e) {
    totpErr.value = e.message
  } finally {
    busy.value = false
  }
}

async function disable() {
  totpErr.value = ''
  busy.value = true
  try {
    await adminApi.totpDisable(disablePw.value, code.value.replace(/\s/g, ''))
    resetTotpForm()
    totpMsg.value = '已停用兩步驟驗證'
    await load()
  } catch (e) {
    totpErr.value = e.message
  } finally {
    busy.value = false
  }
}

function cancelSetup() {
  setup.value = null
  resetTotpForm()
}
</script>

<template>
  <div class="account stack">
    <h1>我的帳號</h1>
    <p v-if="loadError" class="alert alert-error">{{ loadError }}</p>

    <section v-if="me" class="card info">
      <div><span class="muted small">帳號</span><strong>{{ me.username }}</strong></div>
      <div><span class="muted small">權限</span><strong data-testid="my-role">{{ ROLE_LABELS[me.role] || me.role }}</strong></div>
    </section>

    <!-- 兩步驟驗證 -->
    <section v-if="me" class="card stack" data-testid="totp-section">
      <div class="row-between">
        <h2>兩步驟驗證（TOTP）</h2>
        <span class="badge" :class="me.totp_enabled ? 'badge-published' : ''" data-testid="totp-status">
          {{ me.totp_enabled ? '已啟用' : '未啟用' }}
        </span>
      </div>
      <p class="muted small">
        啟用後登入時除了密碼，還需輸入驗證器 App（Google Authenticator、Microsoft Authenticator 等）顯示的 6 位數驗證碼。
      </p>

      <template v-if="!me.totp_enabled && !setup">
        <div><button class="btn btn-primary" :disabled="busy" data-testid="totp-start" @click="startSetup">設定兩步驟驗證</button></div>
      </template>

      <form v-else-if="!me.totp_enabled && setup" class="stack" @submit.prevent="enable">
        <ol class="steps small">
          <li>用驗證器 App 掃描 QR code（或手動輸入金鑰）</li>
          <li>輸入 App 顯示的 6 位數驗證碼完成綁定</li>
        </ol>
        <img :src="setup.qr_svg" alt="TOTP QR code" class="qr" data-testid="totp-qr" />
        <label class="field">
          <span>金鑰（無法掃描時手動輸入）</span>
          <input :value="setup.secret" readonly class="mono" data-testid="totp-secret" @focus="$event.target.select()" />
        </label>
        <label class="field">
          <span>驗證碼</span>
          <input v-model="code" inputmode="numeric" autocomplete="one-time-code" maxlength="7" placeholder="000000" class="mono" data-testid="totp-enable-code" required />
        </label>
        <p v-if="totpErr" class="alert alert-error">{{ totpErr }}</p>
        <div class="actions">
          <button class="btn btn-primary" :disabled="busy || code.replace(/\s/g, '').length !== 6" data-testid="totp-enable">啟用</button>
          <button type="button" class="btn btn-ghost" @click="cancelSetup">取消</button>
        </div>
      </form>

      <form v-else class="stack" @submit.prevent="disable">
        <p class="small">停用需輸入目前密碼與驗證碼。遺失驗證器時請聯絡管理員重置。</p>
        <label class="field"><span>目前密碼</span><input v-model="disablePw" type="password" autocomplete="current-password" required /></label>
        <label class="field">
          <span>驗證碼</span>
          <input v-model="code" inputmode="numeric" autocomplete="one-time-code" maxlength="7" placeholder="000000" class="mono" data-testid="totp-disable-code" required />
        </label>
        <p v-if="totpErr" class="alert alert-error">{{ totpErr }}</p>
        <div><button class="btn btn-danger" :disabled="busy || !disablePw || code.replace(/\s/g, '').length !== 6" data-testid="totp-disable">停用兩步驟驗證</button></div>
      </form>

      <p v-if="totpMsg" class="alert alert-success" data-testid="totp-msg">{{ totpMsg }}</p>
    </section>

    <!-- 變更密碼：ADMIN_USERNAME 的密碼由環境變數管理 -->
    <section v-if="me?.managed_by_env" class="card stack" data-testid="password-managed">
      <h2>密碼</h2>
      <p class="muted small">此帳號的密碼由伺服器環境變數 <code>ADMIN_PASSWORD</code> 設定，每次部署都會同步，無法在後台修改。</p>
    </section>
    <form v-else-if="me" class="card stack" @submit.prevent="changePassword">
      <h2>變更密碼</h2>
      <label class="field"><span>目前密碼</span><input v-model="oldPw" type="password" autocomplete="current-password" required /></label>
      <label class="field"><span>新密碼</span><input v-model="newPw" type="password" autocomplete="new-password" required /></label>
      <label class="field"><span>確認新密碼</span><input v-model="confirmPw" type="password" autocomplete="new-password" required /></label>
      <p v-if="pwErr" class="alert alert-error">{{ pwErr }}</p>
      <p v-if="pwMsg" class="alert alert-success">{{ pwMsg }}</p>
      <div><button class="btn btn-primary">更新密碼</button></div>
    </form>
  </div>
</template>

<style scoped>
.account {
  max-width: 560px;
  margin: 0 auto;
}
h1 {
  font-size: 20px;
  margin: 0;
}
h2 {
  font-size: 17px;
  margin: 0;
}
.info {
  display: flex;
  gap: 32px;
  flex-wrap: wrap;
}
.info div {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.row-between {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.steps {
  margin: 0;
  padding-left: 20px;
}
.qr {
  width: 200px;
  height: 200px;
  align-self: center;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fff;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  letter-spacing: 0.08em;
}
.actions {
  display: flex;
  gap: 8px;
}
</style>
