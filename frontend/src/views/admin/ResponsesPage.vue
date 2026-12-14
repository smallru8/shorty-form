<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { adminApi, auth, formatDateTime } from '../../api.js'
import { formatAnswer } from '../../logic/format.js'
import { DISPLAY_TYPES } from '../../logic/conditions.js'
import { localInputToIso } from '../../logic/editor.js'

const props = defineProps({ id: { type: String, required: true } })
const survey = ref(null)
const data = ref({ total: 0, items: [], page: 1, page_size: 20 })
const filters = reactive({ account: '', date_from: '', date_to: '' })
const page = ref(1)
const loading = ref(true)
const error = ref('')
const openId = ref(null)
const exporting = ref('')

// 段落（純顯示）沒有答案，不列入回覆檢視
const questions = computed(() =>
  (survey.value?.sections || []).flatMap((s) => s.questions).filter((q) => !DISPLAY_TYPES.includes(q.type)),
)
const pages = computed(() => Math.max(1, Math.ceil(data.value.total / data.value.page_size)))

function params() {
  return {
    account: filters.account.trim(),
    date_from: localInputToIso(filters.date_from),
    date_to: localInputToIso(filters.date_to),
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    data.value = await adminApi.listResponses(props.id, { ...params(), page: page.value, page_size: 20 })
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

function search() {
  page.value = 1
  load()
}
function go(p) {
  page.value = p
  load()
}

async function exportAs(format) {
  exporting.value = format
  try {
    await adminApi.download(props.id, format, params())
  } catch (e) {
    alert(e.message)
  } finally {
    exporting.value = ''
  }
}

async function remove(r) {
  if (!confirm(`刪除回覆 #${r.id}？此動作無法復原。`)) return
  try {
    await adminApi.deleteResponse(props.id, r.id)
    load()
  } catch (e) {
    alert(e.message)
  }
}

function summary(r) {
  const first = questions.value.find((q) => r.answers[q.key] !== undefined)
  return first ? formatAnswer(first, r.answers[first.key], r.others[first.key]) : ''
}

onMounted(async () => {
  try {
    survey.value = await adminApi.getSurvey(props.id)
  } catch (e) {
    error.value = e.message
  }
  load()
})
</script>

<template>
  <div class="stack">
    <div class="row">
      <RouterLink :to="`/admin/surveys/${id}`" class="btn btn-sm btn-ghost">← 回編輯</RouterLink>
      <h1 class="page-title">回覆 <small v-if="survey" class="muted">— {{ survey.title }}</small></h1>
      <span class="spacer"></span>
      <RouterLink :to="`/admin/surveys/${id}/stats`" class="btn btn-sm">統計</RouterLink>
    </div>

    <form class="card filters" @submit.prevent="search">
      <label class="field">
        <span>帳號</span>
        <input v-model="filters.account" type="search" placeholder="輸入帳號（部分符合）" data-testid="account-filter" />
      </label>
      <label class="field">
        <span>填寫時間起</span>
        <input v-model="filters.date_from" type="datetime-local" />
      </label>
      <label class="field">
        <span>填寫時間迄</span>
        <input v-model="filters.date_to" type="datetime-local" />
      </label>
      <div class="filter-actions">
        <button class="btn btn-primary">查詢</button>
        <button type="button" class="btn" :disabled="!!exporting" @click="exportAs('csv')">
          {{ exporting === 'csv' ? '匯出中…' : '匯出 CSV' }}
        </button>
        <button type="button" class="btn" :disabled="!!exporting" @click="exportAs('xlsx')">
          {{ exporting === 'xlsx' ? '匯出中…' : '匯出 Excel' }}
        </button>
      </div>
    </form>

    <p v-if="error" class="alert alert-error">{{ error }}</p>
    <p class="muted small">共 {{ data.total }} 筆</p>

    <div v-if="loading" class="loading">載入中…</div>
    <div v-else-if="!data.items.length" class="card muted center">沒有符合的回覆</div>
    <div v-else class="list">
      <article v-for="r in data.items" :key="r.id" class="card resp" data-testid="response-item">
        <button class="resp-head" :aria-expanded="openId === r.id" @click="openId = openId === r.id ? null : r.id">
          <span class="rid">#{{ r.id }}</span>
          <span class="acc">{{ r.account || '（未帶帳號）' }}</span>
          <span class="sum muted">{{ summary(r) }}</span>
          <span class="time small muted">{{ formatDateTime(r.created_at) }}</span>
          <span aria-hidden="true">{{ openId === r.id ? '▾' : '▸' }}</span>
        </button>
        <div v-if="openId === r.id" class="detail">
          <dl>
            <template v-for="q in questions" :key="q.key">
              <dt>{{ q.title }}</dt>
              <dd :class="{ muted: r.answers[q.key] === undefined }">
                {{ r.answers[q.key] === undefined ? '（未作答或未顯示）' : formatAnswer(q, r.answers[q.key], r.others[q.key]) }}
              </dd>
            </template>
          </dl>
          <div class="row small muted meta">
            <span>填寫：{{ formatDateTime(r.created_at) }}</span>
            <span v-if="r.updated_at !== r.created_at">更新：{{ formatDateTime(r.updated_at) }}</span>
            <span v-if="r.ip">IP：{{ r.ip }}</span>
            <span class="spacer"></span>
            <button v-if="auth.canEdit" class="btn btn-sm btn-danger" @click="remove(r)">刪除</button>
          </div>
        </div>
      </article>
    </div>

    <div v-if="pages > 1" class="row pager">
      <button class="btn btn-sm" :disabled="page <= 1" @click="go(page - 1)">上一頁</button>
      <span class="small">{{ page }} / {{ pages }}</span>
      <button class="btn btn-sm" :disabled="page >= pages" @click="go(page + 1)">下一頁</button>
    </div>
  </div>
</template>

<style scoped>
.page-title {
  font-size: 20px;
  margin: 0;
}
.page-title small {
  font-size: 15px;
  font-weight: 400;
}
.filters {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 12px;
  align-items: end;
}
.filter-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  grid-column: 1 / -1;
}
.list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.resp {
  padding: 0;
  overflow: hidden;
}
.resp-head {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 52px;
  padding: 10px 16px;
  font: inherit;
  text-align: left;
  background: none;
  border: none;
  cursor: pointer;
}
.resp-head:hover {
  background: var(--surface-2);
}
.rid {
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.acc {
  font-weight: 600;
}
.sum {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.detail {
  padding: 4px 16px 16px;
  border-top: 1px solid var(--border);
}
dl {
  margin: 12px 0;
}
dt {
  font-weight: 600;
  font-size: 14px;
  margin-top: 10px;
}
dd {
  margin: 2px 0 0;
  white-space: pre-wrap;
  word-break: break-word;
}
.meta {
  border-top: 1px solid var(--border);
  padding-top: 10px;
}
.center {
  text-align: center;
}
.pager {
  justify-content: center;
}
@media (max-width: 640px) {
  .resp-head {
    flex-wrap: wrap;
    gap: 4px 10px;
  }
  .sum {
    flex-basis: 100%;
    order: 5;
  }
}
</style>
