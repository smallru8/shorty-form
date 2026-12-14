<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ROLE_LABELS, adminApi, auth, formatDateTime } from '../../api.js'

const ROLE_HELP = {
  viewer: '檢視問卷、回覆、統計與匯出',
  editor: '另可新增、編輯、發布、刪除問卷與刪除回覆',
  admin: '另可管理後台帳號',
}

const users = ref([])
const loading = ref(true)
const error = ref('')
const msg = ref('')

const form = reactive({ username: '', password: '', role: 'viewer' })
const formErr = ref('')
const creating = ref(false)

async function load() {
  loading.value = true
  error.value = ''
  try {
    users.value = await adminApi.listUsers()
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
onMounted(load)

function replace(updated) {
  const i = users.value.findIndex((u) => u.id === updated.id)
  if (i >= 0) users.value[i] = updated
}

async function run(fn, success) {
  error.value = ''
  msg.value = ''
  try {
    const result = await fn()
    if (result && result.id) replace(result)
    if (success) msg.value = success
    return true
  } catch (e) {
    error.value = e.message
    return false
  }
}

async function create() {
  formErr.value = ''
  if (!/^[A-Za-z0-9_.@-]{3,64}$/.test(form.username)) {
    return (formErr.value = '帳號需 3–64 個字元，只能使用英數字與 _ . @ -')
  }
  if (form.password.length < 8) return (formErr.value = '密碼至少 8 個字元')
  creating.value = true
  try {
    const u = await adminApi.createUser({ ...form })
    users.value.push(u)
    msg.value = `已建立帳號 ${u.username}`
    Object.assign(form, { username: '', password: '', role: 'viewer' })
  } catch (e) {
    formErr.value = e.message
  } finally {
    creating.value = false
  }
}

function changeRole(u, role) {
  if (role === u.role) return
  run(() => adminApi.updateUser(u.id, { role }), `已將 ${u.username} 的權限改為「${ROLE_LABELS[role]}」`).then(
    (ok) => ok || load(),
  )
}

function toggleActive(u) {
  const action = u.is_active ? '停用' : '啟用'
  if (u.is_active && !confirm(`確定要停用 ${u.username}？該帳號將立即被登出且無法登入。`)) return
  run(() => adminApi.updateUser(u.id, { is_active: !u.is_active }), `已${action} ${u.username}`)
}

function resetPassword(u) {
  const pw = prompt(`為 ${u.username} 設定新密碼（至少 8 個字元）：`)
  if (pw === null) return
  if (pw.length < 8) return (error.value = '密碼至少 8 個字元')
  run(() => adminApi.resetUserPassword(u.id, pw), `已重設 ${u.username} 的密碼`)
}

function resetTotp(u) {
  if (!confirm(`確定要解除 ${u.username} 的兩步驟驗證？該帳號下次登入只需密碼，可再自行重新綁定。`)) return
  run(() => adminApi.resetUserTotp(u.id), `已解除 ${u.username} 的兩步驟驗證`)
}

async function remove(u) {
  if (!confirm(`確定要刪除帳號 ${u.username}？此動作無法復原。`)) return
  if (await run(() => adminApi.deleteUser(u.id), `已刪除 ${u.username}`)) {
    users.value = users.value.filter((x) => x.id !== u.id)
  }
}

const isSelf = (u) => u.username === auth.username
</script>

<template>
  <div class="stack">
    <h1 class="title">帳號管理</h1>

    <form class="card stack" data-testid="user-form" @submit.prevent="create">
      <h2>新增後台帳號</h2>
      <div class="grid-3">
        <label class="field">
          <span>帳號</span>
          <input v-model.trim="form.username" type="text" autocomplete="off" data-testid="new-username" required />
        </label>
        <label class="field">
          <span>初始密碼</span>
          <input v-model="form.password" type="password" autocomplete="new-password" data-testid="new-password" required />
        </label>
        <label class="field">
          <span>權限</span>
          <select v-model="form.role" data-testid="new-role">
            <option v-for="(label, r) in ROLE_LABELS" :key="r" :value="r">{{ label }}</option>
          </select>
        </label>
      </div>
      <p class="muted small">{{ ROLE_LABELS[form.role] }}：{{ ROLE_HELP[form.role] }}</p>
      <p v-if="formErr" class="alert alert-error">{{ formErr }}</p>
      <div><button class="btn btn-primary" :disabled="creating" data-testid="create-user">建立帳號</button></div>
    </form>

    <p v-if="error" class="alert alert-error" role="alert">{{ error }}</p>
    <p v-if="msg" class="alert alert-success" data-testid="users-msg">{{ msg }}</p>
    <div v-if="loading" class="loading">載入中…</div>

    <div v-else class="list">
      <article
        v-for="u in users"
        :key="u.id"
        class="card item"
        :class="{ inactive: !u.is_active }"
        data-testid="user-item"
        :data-username="u.username"
      >
        <div class="item-main">
          <div class="row">
            <strong class="name">{{ u.username }}</strong>
            <span v-if="isSelf(u)" class="badge">你</span>
            <span v-if="u.managed_by_env" class="badge" title="密碼由 ADMIN_PASSWORD 管理，無法在後台修改、停用或刪除">環境變數管理</span>
            <span v-if="!u.is_active" class="badge badge-closed">已停用</span>
            <span v-if="u.totp_enabled" class="badge badge-published" data-testid="user-totp">兩步驟驗證</span>
          </div>
          <div class="meta small muted">
            <span>最後登入：{{ u.last_login_at ? formatDateTime(u.last_login_at) : '尚未登入' }}</span>
            <span>建立：{{ formatDateTime(u.created_at) }}</span>
          </div>
        </div>
        <div class="actions row">
          <select
            :value="u.role"
            :disabled="isSelf(u) || u.managed_by_env"
            :title="isSelf(u) ? '不能變更自己的權限' : u.managed_by_env ? '此帳號固定為管理員' : '變更權限'"
            aria-label="權限"
            class="role-select"
            data-testid="user-role"
            @change="changeRole(u, $event.target.value)"
          >
            <option v-for="(label, r) in ROLE_LABELS" :key="r" :value="r">{{ label }}</option>
          </select>
          <template v-if="!isSelf(u)">
            <button v-if="u.totp_enabled" class="btn btn-sm" data-testid="reset-totp" @click="resetTotp(u)">解除兩步驟驗證</button>
            <template v-if="!u.managed_by_env">
              <button class="btn btn-sm" @click="resetPassword(u)">重設密碼</button>
              <button class="btn btn-sm" data-testid="toggle-active" @click="toggleActive(u)">{{ u.is_active ? '停用' : '啟用' }}</button>
              <button class="btn btn-sm btn-danger" @click="remove(u)">刪除</button>
            </template>
          </template>
          <RouterLink v-else to="/admin/account" class="btn btn-sm">我的帳號設定</RouterLink>
        </div>
      </article>
    </div>
  </div>
</template>

<style scoped>
.title {
  font-size: 24px;
  margin: 0;
}
h2 {
  font-size: 17px;
  margin: 0;
}
.grid-3 {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.item {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  padding: 14px 20px;
}
.item.inactive {
  opacity: 0.7;
}
.item-main {
  flex: 1;
  min-width: 220px;
}
.name {
  font-size: 16px;
}
.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  margin-top: 4px;
}
.actions {
  flex-wrap: wrap;
  gap: 6px;
}
.role-select {
  width: auto;
  padding: 4px 8px;
  font-size: 14px;
}
@media (max-width: 640px) {
  .grid-3 {
    grid-template-columns: 1fr;
  }
  .item {
    padding: 14px;
  }
}
</style>
