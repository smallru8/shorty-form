<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { adminApi, auth, formatDateTime } from '../../api.js'

const router = useRouter()
const surveys = ref([])
const loading = ref(true)
const error = ref('')
const q = ref('')
const copied = ref(null)

// ---- 匯入／匯出（.zip：問卷設定 + 被引用的圖片）
const importInput = ref(null)
const importing = ref(false)
const importError = ref(null) // { message, errors: [] }
const exporting = ref(null)

function pickImport() {
  importError.value = null
  importInput.value.value = ''
  importInput.value.click()
}

async function onImportFile(event) {
  const file = event.target.files?.[0]
  if (!file) return
  importing.value = true
  importError.value = null
  try {
    const created = await adminApi.importPackage(file)
    router.push({ path: `/admin/surveys/${created.id}`, query: { imported: String(created.imported_images ?? 0) } })
  } catch (e) {
    importError.value = { message: `「${file.name}」匯入失敗：${e.message}`, errors: e.detail?.errors || [] }
  } finally {
    importing.value = false
  }
}

async function exportPackage(s) {
  exporting.value = s.id
  try {
    await adminApi.downloadPackage(s.id)
  } catch (e) {
    alert(e.message)
  } finally {
    exporting.value = null
  }
}

const STATUS = { draft: '草稿', published: '已發布', closed: '已關閉' }

async function load() {
  loading.value = true
  error.value = ''
  try {
    surveys.value = await adminApi.listSurveys(q.value.trim())
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

function publicUrl(s) {
  return `${location.origin}/survey/${s.id}`
}

async function copyLink(s) {
  try {
    await navigator.clipboard.writeText(publicUrl(s))
    copied.value = s.id
    setTimeout(() => (copied.value = null), 1500)
  } catch {
    prompt('複製問卷連結', publicUrl(s))
  }
}

async function setStatus(s, status) {
  try {
    Object.assign(s, await adminApi.setStatus(s.id, status))
  } catch (e) {
    alert(e.message)
  }
}

async function duplicate(s) {
  try {
    const copy = await adminApi.duplicate(s.id)
    router.push(`/admin/surveys/${copy.id}`)
  } catch (e) {
    alert(e.message)
  }
}

async function remove(s) {
  if (!confirm(`確定要刪除「${s.title}」？所有回覆（${s.response_count} 筆）也會一併刪除，且無法復原。`)) return
  try {
    await adminApi.deleteSurvey(s.id)
    surveys.value = surveys.value.filter((x) => x.id !== s.id)
  } catch (e) {
    alert(e.message)
  }
}

function period(s) {
  if (!s.start_at && !s.end_at) return '不限時間'
  return `${s.start_at ? formatDateTime(s.start_at) : '—'} ~ ${s.end_at ? formatDateTime(s.end_at) : '—'}`
}

onMounted(load)
</script>

<template>
  <div class="stack">
    <div class="row">
      <h1 class="title">問卷管理</h1>
      <span class="spacer"></span>
      <form class="search" @submit.prevent="load">
        <input v-model="q" type="search" placeholder="搜尋問卷標題" aria-label="搜尋問卷" />
      </form>
      <template v-if="auth.canEdit">
        <button type="button" class="btn" :disabled="importing" @click="pickImport">
          {{ importing ? '匯入中…' : '⇪ 匯入問卷（.zip）' }}
        </button>
        <input
          ref="importInput"
          type="file"
          accept=".zip,application/zip"
          class="visually-hidden"
          data-testid="import-input"
          @change="onImportFile"
        />
        <RouterLink to="/admin/surveys/new" class="btn btn-primary">＋ 新增問卷</RouterLink>
      </template>
    </div>

    <div v-if="importError" class="alert alert-error" role="alert" data-testid="import-error">
      {{ importError.message }}
      <ul v-if="importError.errors.length" class="import-errors">
        <li v-for="(e, i) in importError.errors" :key="i">{{ e }}</li>
      </ul>
    </div>
    <p v-if="error" class="alert alert-error">{{ error }}</p>
    <div v-if="loading" class="loading">載入中…</div>
    <div v-else-if="!surveys.length" class="card empty">
      <p class="muted">{{ auth.canEdit ? '還沒有問卷，按「新增問卷」開始建立。' : '目前沒有問卷。' }}</p>
    </div>

    <div v-else class="list">
      <article v-for="s in surveys" :key="s.id" class="card item" data-testid="survey-item">
        <div class="item-main">
          <div class="row">
            <span class="badge" :class="`badge-${s.status}`">{{ STATUS[s.status] }}</span>
            <RouterLink :to="`/admin/surveys/${s.id}`" class="item-title">{{ s.title }}</RouterLink>
          </div>
          <div class="meta small muted">
            <span v-if="s.require_login" class="badge">僅限登入帳號</span>
            <span>回覆 <strong>{{ s.response_count }}</strong> 筆</span>
            <span>{{ period(s) }}</span>
            <span>更新於 {{ formatDateTime(s.updated_at) }}</span>
          </div>
        </div>
        <div class="actions row">
          <RouterLink :to="`/admin/surveys/${s.id}`" class="btn btn-sm">{{ auth.canEdit ? '編輯' : '檢視' }}</RouterLink>
          <RouterLink :to="`/admin/surveys/${s.id}/responses`" class="btn btn-sm">回覆</RouterLink>
          <RouterLink :to="`/admin/surveys/${s.id}/stats`" class="btn btn-sm">統計</RouterLink>
          <button class="btn btn-sm" @click="copyLink(s)">{{ copied === s.id ? '已複製！' : '複製連結' }}</button>
          <button
            class="btn btn-sm"
            :disabled="exporting === s.id"
            title="匯出題目設定與圖片，可在其他問卷伺服器匯入"
            @click="exportPackage(s)"
          >
            {{ exporting === s.id ? '匯出中…' : '匯出 .zip' }}
          </button>
          <template v-if="auth.canEdit">
            <button v-if="s.status !== 'published'" class="btn btn-sm" @click="setStatus(s, 'published')">發布</button>
            <button v-else class="btn btn-sm" @click="setStatus(s, 'closed')">關閉</button>
            <button class="btn btn-sm" @click="duplicate(s)">複製問卷</button>
            <button class="btn btn-sm btn-danger" @click="remove(s)">刪除</button>
          </template>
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
.search input {
  min-width: 220px;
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
  padding: 16px 20px;
}
.item-main {
  flex: 1;
  min-width: 240px;
}
.item-title {
  font-weight: 600;
  font-size: 17px;
  color: var(--text);
  text-decoration: none;
  word-break: break-word;
}
.item-title:hover {
  color: var(--primary);
}
.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  margin-top: 6px;
}
.import-errors {
  margin: 6px 0 0;
  padding-left: 20px;
  max-height: 320px;
  overflow: auto;
}
.empty {
  text-align: center;
  padding: 40px;
}
@media (max-width: 640px) {
  .search,
  .search input {
    width: 100%;
    min-width: 0;
  }
}
</style>
