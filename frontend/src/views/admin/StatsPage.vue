<script setup>
import { onMounted, ref } from 'vue'
import { adminApi } from '../../api.js'
import { QUESTION_TYPES } from '../../logic/conditions.js'

const props = defineProps({ id: { type: String, required: true } })
const survey = ref(null)
const stats = ref(null)
const account = ref('')
const error = ref('')
const loading = ref(true)
const appliedAccount = ref('') // 目前統計所用的篩選條件，匯出時沿用，讓匯出內容與畫面一致
const exporting = ref('')

const typeLabel = (t) => QUESTION_TYPES.find((x) => x.value === t)?.label || t
const pct = (n, total) => (total ? Math.round((n / total) * 1000) / 10 : 0)
const maxOf = (rows) => Math.max(1, ...rows.map((r) => r.count))

async function load() {
  loading.value = true
  error.value = ''
  try {
    const acc = account.value.trim()
    stats.value = await adminApi.stats(props.id, { account: acc })
    appliedAccount.value = acc
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function exportAs(format) {
  exporting.value = format
  error.value = ''
  try {
    await adminApi.download(props.id, format, { account: appliedAccount.value })
  } catch (e) {
    error.value = e.message
  } finally {
    exporting.value = ''
  }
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
  <div class="stack stats">
    <div class="row">
      <RouterLink :to="`/admin/surveys/${id}`" class="btn btn-sm btn-ghost">← 回編輯</RouterLink>
      <h1 class="page-title">統計 <small v-if="survey" class="muted">— {{ survey.title }}</small></h1>
      <span class="spacer"></span>
      <RouterLink :to="`/admin/surveys/${id}/responses`" class="btn btn-sm">回覆列表</RouterLink>
    </div>

    <form class="row" @submit.prevent="load">
      <input v-model="account" type="search" class="acc-input" placeholder="依帳號篩選（部分符合）" aria-label="依帳號篩選" />
      <button class="btn">篩選</button>
      <span class="spacer"></span>
      <button type="button" class="btn" :disabled="!!exporting" data-testid="export-csv" @click="exportAs('csv')">
        {{ exporting === 'csv' ? '匯出中…' : '匯出 CSV' }}
      </button>
      <button type="button" class="btn" :disabled="!!exporting" data-testid="export-xlsx" @click="exportAs('xlsx')">
        {{ exporting === 'xlsx' ? '匯出中…' : '匯出 Excel' }}
      </button>
    </form>
    <p v-if="appliedAccount" class="muted small filter-note">
      目前依帳號「{{ appliedAccount }}」篩選，匯出內容同此條件。
    </p>

    <p v-if="error" class="alert alert-error">{{ error }}</p>
    <div v-if="loading" class="loading">載入中…</div>

    <template v-else-if="stats">
      <div class="card total">
        <div class="total-num" data-testid="total">{{ stats.total }}</div>
        <div class="muted">份回覆</div>
      </div>

      <article v-for="(q, i) in stats.questions" :key="q.key" class="card q" :data-stat="q.key">
        <header>
          <h2>{{ i + 1 }}. {{ q.title }}</h2>
          <p class="muted small">
            {{ typeLabel(q.type) }} · {{ q.answered }} 則回答
            <template v-if="q.average !== undefined && q.average !== null"> · 平均 {{ q.average }}</template>
          </p>
        </header>

        <div v-if="q.options" class="bars">
          <div v-for="o in q.options" :key="o.label" class="bar-row">
            <div class="bar-label" :title="o.label">{{ o.label }}</div>
            <div class="bar-track">
              <div class="bar-fill" :style="{ width: `${(o.count / maxOf(q.options)) * 100}%` }"></div>
            </div>
            <div class="bar-value">{{ o.count }}<span class="muted small">（{{ pct(o.count, q.answered) }}%）</span></div>
          </div>
          <details v-if="q.other_texts?.length" class="others">
            <summary class="small">「其他」的內容（{{ q.other_texts.length }}）</summary>
            <ul><li v-for="(t, k) in q.other_texts" :key="k">{{ t }}</li></ul>
          </details>
        </div>

        <div v-else-if="q.matrix" class="table-wrap">
          <table class="table matrix">
            <thead>
              <tr>
                <th></th>
                <th v-for="c in q.columns" :key="c">{{ c }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, ri) in q.rows" :key="row">
                <th>{{ row }}</th>
                <td v-for="(n, ci) in q.matrix[ri]" :key="ci">
                  <span
                    class="heat"
                    :class="{ strong: n / Math.max(1, ...q.matrix.flat()) > 0.5 }"
                    :style="{ '--a': n / Math.max(1, ...q.matrix.flat()) }"
                  >{{ n }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-else>
          <p v-if="!q.samples?.length" class="muted small">尚無回答</p>
          <ul v-else class="samples">
            <li v-for="(s, k) in q.samples" :key="k">{{ s }}</li>
          </ul>
          <p v-if="q.answered > (q.samples?.length || 0)" class="muted small">僅顯示最新 {{ q.samples.length }} 則，完整內容請匯出。</p>
        </div>
      </article>
    </template>
  </div>
</template>

<style scoped>
.stats {
  max-width: 900px;
  margin: 0 auto;
}
.page-title {
  font-size: 20px;
  margin: 0;
}
.page-title small {
  font-size: 15px;
  font-weight: 400;
}
.acc-input {
  flex: 1;
  max-width: 320px;
}
.total {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.total-num {
  font-size: 36px;
  font-weight: 700;
  color: var(--primary);
  font-variant-numeric: tabular-nums;
}
.q h2 {
  font-size: 17px;
  margin: 0;
}
.q header {
  margin-bottom: 14px;
}
.q header p {
  margin: 2px 0 0;
}
.bars {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.bar-row {
  display: grid;
  grid-template-columns: minmax(80px, 180px) 1fr auto;
  gap: 12px;
  align-items: center;
}
.bar-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 14px;
}
.bar-track {
  height: 22px;
  background: var(--surface-2);
  border-radius: 4px;
  overflow: hidden;
}
.bar-fill {
  height: 100%;
  background: var(--primary);
  border-radius: 4px;
  min-width: 2px;
  transition: width 0.3s;
}
.bar-value {
  font-variant-numeric: tabular-nums;
  min-width: 80px;
  text-align: right;
  font-size: 14px;
}
.others ul,
.samples {
  margin: 8px 0 0;
  padding-left: 20px;
  max-height: 280px;
  overflow-y: auto;
}
.samples li {
  padding: 4px 0;
  border-bottom: 1px solid var(--border);
  white-space: pre-wrap;
  word-break: break-word;
}
.matrix td {
  text-align: center;
}
.heat {
  display: inline-block;
  min-width: 36px;
  padding: 4px 8px;
  border-radius: 6px;
  background: rgba(var(--primary-rgb), calc(var(--a) * 0.85 + 0.05));
  color: var(--text);
  font-variant-numeric: tabular-nums;
}
/* 深色主色下，高數值格子改用白字確保對比 */
.heat.strong {
  color: #fff;
}
@media (max-width: 640px) {
  .bar-row {
    grid-template-columns: 1fr auto;
  }
  .bar-label {
    grid-column: 1 / -1;
    white-space: normal;
  }
  .acc-input {
    max-width: none;
  }
}
</style>
