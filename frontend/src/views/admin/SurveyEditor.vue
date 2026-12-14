<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import draggable from 'vuedraggable'
import QuestionEditor from '../../components/admin/QuestionEditor.vue'
import ConditionEditor from '../../components/admin/ConditionEditor.vue'
import { adminApi, auth } from '../../api.js'
import { DISPLAY_TYPES } from '../../logic/conditions.js'
import {
  cleanSurveyForSave,
  conditionProblems,
  isoToLocalInput,
  localInputToIso,
  locateSaveErrors,
  newQuestion,
  newSection,
  newSurvey,
  randomKey,
  sourcesBefore,
  textRows,
} from '../../logic/editor.js'

const props = defineProps({ id: { type: String, default: null } })
const router = useRouter()
const route = useRoute()
// 從匯入檔建立：顯示提示（?imported=圖片數）
const importedNotice = computed(() => (route.query.imported !== undefined ? Number(route.query.imported) || 0 : null))
const exportingPackage = ref(false)

async function exportPackage() {
  exportingPackage.value = true
  try {
    await adminApi.downloadPackage(props.id)
  } catch (e) {
    alert(e.message)
  } finally {
    exportingPackage.value = false
  }
}

const survey = reactive(newSurvey())
const loading = ref(!!props.id)
const saving = ref(false)
const error = ref('')
const errors = ref([])
const saved = ref(false)
const activeKey = ref(null)
const responseCount = ref(0)
const snapshot = ref('')

const isNew = computed(() => !props.id)
const readOnly = computed(() => !auth.canEdit)
// ---- 錯誤：前端即時檢查的條件問題 + 後端儲存時回報的錯誤（依區段／題目顯示）
// 後端錯誤記下當時的內容，該題／區段改過之後就不再顯示（修正後不用等下次儲存才消失）
const serverErrors = ref({}) // key → { messages, snapshot }
const errorList = ref([]) // 頂端清單：[{ message, key, kind, label }]

function itemSnapshot(key) {
  for (const s of survey.sections || []) {
    if (s.key === key) return JSON.stringify({ ...s, questions: undefined })
    for (const q of s.questions || []) if (q.key === key) return JSON.stringify(q)
  }
  return null
}

const activeServerErrors = computed(() => {
  const out = {}
  for (const [key, e] of Object.entries(serverErrors.value)) {
    if (itemSnapshot(key) === e.snapshot) out[key] = e.messages
  }
  return out
})

const problems = computed(() => {
  const out = {}
  for (const src of [conditionProblems(survey), activeServerErrors.value]) {
    for (const [key, msgs] of Object.entries(src)) out[key] = [...(out[key] || []), ...msgs]
  }
  return out
})
const problemCount = computed(() => Object.values(problems.value).reduce((n, m) => n + m.length, 0))

function clearSaveErrors() {
  error.value = ''
  errors.value = []
  errorList.value = []
  serverErrors.value = {}
}

/** 跳到出錯的題目（展開）或區段 */
async function focusProblem(item) {
  if (!item.key) return
  if (item.kind === 'question') activeKey.value = item.key
  await nextTick()
  const el = document.querySelector(
    item.kind === 'question' ? `[data-question-key="${item.key}"]` : `[data-section-key="${item.key}"]`,
  )
  el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  el?.querySelector('input, select, textarea')?.focus({ preventScroll: true })
}
const dirty = computed(() => !readOnly.value && snapshot.value !== JSON.stringify(survey))
const questionNumbers = computed(() => {
  const map = {}
  let n = 0
  // 段落（純顯示）不編號
  for (const s of survey.sections) for (const q of s.questions) if (!DISPLAY_TYPES.includes(q.type)) map[q.key] = ++n
  return map
})

const startLocal = computed({
  get: () => isoToLocalInput(survey.start_at),
  set: (v) => (survey.start_at = localInputToIso(v)),
})
const endLocal = computed({
  get: () => isoToLocalInput(survey.end_at),
  set: (v) => (survey.end_at = localInputToIso(v)),
})

function assign(data) {
  const { response_count, ...rest } = data
  responseCount.value = response_count || 0
  for (const k of Object.keys(survey)) delete survey[k]
  Object.assign(survey, JSON.parse(JSON.stringify(rest)))
  for (const s of survey.sections) for (const q of s.questions) q.settings ||= {}
  snapshot.value = JSON.stringify(survey)
}

async function load() {
  if (!props.id) {
    assign(newSurvey())
    activeKey.value = survey.sections[0].questions[0]?.key
    snapshot.value = ''
    return
  }
  loading.value = true
  try {
    assign(await adminApi.getSurvey(props.id))
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function save() {
  clearSaveErrors()
  saving.value = true
  try {
    const payload = cleanSurveyForSave(survey)
    const data = isNew.value ? await adminApi.createSurvey(payload) : await adminApi.updateSurvey(props.id, payload)
    assign(data)
    saved.value = true
    setTimeout(() => (saved.value = false), 2000)
    if (isNew.value) router.replace(`/admin/surveys/${data.id}`)
  } catch (e) {
    error.value = e.message
    const located = locateSaveErrors(survey, e.detail)
    errorList.value = located.list
    errors.value = located.list.length ? [] : e.detail?.errors || []
    const next = {}
    for (const [key, messages] of Object.entries(located.byKey)) next[key] = { messages, snapshot: itemSnapshot(key) }
    serverErrors.value = next
    window.scrollTo({ top: 0, behavior: 'smooth' })
  } finally {
    saving.value = false
  }
}

// ---- 題目 / 區段操作
function addQuestion(section, afterIndex = section.questions.length - 1) {
  const q = newQuestion('radio')
  section.questions.splice(afterIndex + 1, 0, q)
  activeKey.value = q.key
}
function duplicateQuestion(section, index) {
  const copy = JSON.parse(JSON.stringify(section.questions[index]))
  copy.key = randomKey('q')
  copy.title = `${copy.title}（複製）`
  section.questions.splice(index + 1, 0, copy)
  activeKey.value = copy.key
}
function removeQuestion(section, index) {
  const q = section.questions[index]
  if (q.title && !confirm(`刪除「${q.title}」？`)) return
  section.questions.splice(index, 1)
}
function addSection() {
  survey.sections.push(newSection(survey.sections.length))
}
function moveSection(i, delta) {
  const j = i + delta
  if (j < 0 || j >= survey.sections.length) return
  const [s] = survey.sections.splice(i, 1)
  survey.sections.splice(j, 0, s)
}
function removeSection(i) {
  const s = survey.sections[i]
  if (survey.sections.length <= 1) return
  if (s.questions.length && !confirm(`刪除此區段與其中 ${s.questions.length} 題？`)) return
  survey.sections.splice(i, 1)
}
function toggleSectionCondition(s, on) {
  s.visible_if = on ? { logic: 'and', conditions: [] } : null
}

// ---- 離開提醒
function beforeUnload(e) {
  if (dirty.value) {
    e.preventDefault()
    e.returnValue = ''
  }
}
onBeforeRouteLeave(() => {
  if (dirty.value && !saving.value && !confirm('有尚未儲存的變更，確定要離開？')) return false
})
onMounted(() => {
  load()
  window.addEventListener('beforeunload', beforeUnload)
})
onBeforeUnmount(() => window.removeEventListener('beforeunload', beforeUnload))
watch(() => props.id, (v, old) => v !== old && v && survey.id !== v && load())

const POLICY = {
  multiple: '可重複填寫',
  once: '每個帳號只能填一次',
  overwrite: '每個帳號一份，重填覆蓋',
}
</script>

<template>
  <div v-if="loading" class="loading">載入中…</div>
  <div v-else class="editor stack">
    <div class="row toolbar">
      <RouterLink to="/admin" class="btn btn-sm btn-ghost">← 返回</RouterLink>
      <h1 class="page-title">{{ isNew ? '新增問卷' : readOnly ? '檢視問卷' : '編輯問卷' }}</h1>
      <span class="spacer"></span>
      <template v-if="!isNew">
        <RouterLink :to="`/admin/surveys/${id}/preview`" class="btn btn-sm">預覽</RouterLink>
        <RouterLink :to="`/admin/surveys/${id}/responses`" class="btn btn-sm">回覆（{{ responseCount }}）</RouterLink>
        <RouterLink :to="`/admin/surveys/${id}/stats`" class="btn btn-sm">統計</RouterLink>
        <button
          type="button"
          class="btn btn-sm"
          :disabled="exportingPackage"
          :title="dirty ? '匯出的是已儲存的版本，尚未儲存的修改不會包含在內' : '匯出題目設定與圖片，可在其他問卷伺服器匯入'"
          @click="exportPackage"
        >
          {{ exportingPackage ? '匯出中…' : '匯出 .zip' }}
        </button>
      </template>
    </div>

    <div v-if="importedNotice !== null && !isNew" class="alert alert-info small" data-testid="imported-notice">
      已從匯入檔建立這份問卷（草稿{{ importedNotice ? `，含 ${importedNotice} 張圖片` : '' }}），請檢查內容後再發布。
    </div>

    <div v-if="error" class="alert alert-error" role="alert" data-testid="save-error">
      {{ error }}<template v-if="errorList.some((x) => x.key)">，已在對應的區段／題目旁標示，點下方項目可直接前往：</template>
      <ul v-if="errorList.length" class="error-list">
        <li v-for="(e, i) in errorList" :key="i">
          <button v-if="e.key" type="button" class="link-btn" @click="focusProblem(e)">{{ e.message }}</button>
          <template v-else>{{ e.message }}</template>
        </li>
      </ul>
      <ul v-else-if="errors.length"><li v-for="e in errors" :key="e">{{ e }}</li></ul>
    </div>
    <div v-if="responseCount && !isNew" class="alert alert-warning small">
      此問卷已有 {{ responseCount }} 筆回覆。修改題目文字不影響既有回覆；刪除題目後，該題的舊答案將不再顯示於統計與匯出。
    </div>

    <div v-if="readOnly" class="alert alert-info small" data-testid="readonly-notice">
      你的帳號權限為「只可讀問卷」，可以檢視問卷內容、回覆與統計，但無法修改。
    </div>

    <!-- 唯讀帳號：fieldset disabled 讓所有欄位與按鈕無法操作 -->
    <fieldset :disabled="readOnly" class="ro-fieldset stack">
    <!-- 問卷設定 -->
    <section class="card stack head-card">
      <input v-model="survey.title" class="survey-title" type="text" placeholder="問卷標題" aria-label="問卷標題" />
      <textarea v-model="survey.description" rows="2" placeholder="問卷說明（選填）" aria-label="問卷說明"></textarea>
      <details class="settings" open>
        <summary>發布與填寫設定</summary>
        <div class="grid-2">
          <label class="field">
            <span>狀態</span>
            <select v-model="survey.status">
              <option value="draft">草稿（前台不可見）</option>
              <option value="published">已發布</option>
              <option value="closed">已關閉</option>
            </select>
          </label>
          <label class="field">
            <span>填寫限制</span>
            <select v-model="survey.response_policy">
              <option v-for="(label, v) in POLICY" :key="v" :value="v">{{ label }}</option>
            </select>
          </label>
          <label class="field">
            <span>開始時間（選填）</span>
            <input v-model="startLocal" type="datetime-local" />
          </label>
          <label class="field">
            <span>結束時間（選填）</span>
            <input v-model="endLocal" type="datetime-local" />
          </label>
        </div>
        <label class="check">
          <input v-model="survey.require_login" type="checkbox" data-testid="require-login" />
          僅接受登入帳號填寫（只採用 HTTP header 帶入的帳號，忽略 ?account=；沒有 header 就無法填寫）
        </label>
        <p v-if="survey.require_login" class="muted small hint">
          帳號 header 名稱由伺服器設定 <code>ACCOUNT_HEADER</code> 決定。請確認前方的登入閘道會注入此 header，
          並且會清除使用者自行送來的同名 header，否則使用者仍可偽造帳號。
        </p>
        <label class="check">
          <input
            type="checkbox"
            :checked="survey.require_account || survey.require_login"
            :disabled="survey.require_login"
            @change="survey.require_account = $event.target.checked"
          />
          必須帶入帳號才能填寫（?account=xxx 或 HTTP header）
          <span v-if="survey.require_login" class="muted small">（已包含在「僅接受登入帳號」中）</span>
        </label>
        <p
          v-if="survey.response_policy !== 'multiple' && !survey.require_account && !survey.require_login"
          class="muted small"
        >
          提示：「{{ POLICY[survey.response_policy] }}」只對有帶帳號的填寫者生效，建議同時勾選「必須帶入帳號」。
        </p>
        <label class="field">
          <span>送出後顯示的訊息（選填）</span>
          <textarea v-model="survey.submit_message" rows="2" placeholder="感謝您的填寫！"></textarea>
        </label>
      </details>
    </section>

    <!-- 區段與題目 -->
    <section v-for="(section, si) in survey.sections" :key="section.key" class="section-block">
      <div class="card section-card" :class="{ problem: problems[section.key] }" :data-section-key="section.key">
        <div class="row">
          <span class="section-tag">區段 {{ si + 1 }} / {{ survey.sections.length }}</span>
          <span class="spacer"></span>
          <button type="button" class="btn btn-ghost btn-icon" title="上移區段" :disabled="si === 0" @click="moveSection(si, -1)">↑</button>
          <button type="button" class="btn btn-ghost btn-icon" title="下移區段" :disabled="si === survey.sections.length - 1" @click="moveSection(si, 1)">↓</button>
          <button type="button" class="btn btn-ghost btn-icon" title="刪除區段" :disabled="survey.sections.length <= 1" @click="removeSection(si)">🗑</button>
        </div>
        <template v-if="si > 0 || section.title || section.description">
          <input v-model="section.title" type="text" class="section-title" placeholder="區段標題" aria-label="區段標題" />
          <textarea
            v-model="section.description"
            class="section-desc"
            :rows="textRows(section.description)"
            placeholder="區段說明（選填，可換行）"
            aria-label="區段說明"
          />
        </template>
        <div v-if="si > 0" class="section-cond">
          <label class="check">
            <input
              type="checkbox"
              :checked="!!section.visible_if"
              @change="toggleSectionCondition(section, $event.target.checked)"
            />
            依條件顯示此區段
          </label>
          <ConditionEditor
            v-if="section.visible_if"
            :group="section.visible_if"
            :sources="sourcesBefore(survey, { sectionKey: section.key })"
            class="cond"
          />
        </div>
        <p v-for="p in problems[section.key] || []" :key="p" class="alert alert-error small">{{ p }}</p>
      </div>

      <draggable
        v-model="section.questions"
        item-key="key"
        group="questions"
        handle=".handle"
        :animation="150"
        class="q-list"
        ghost-class="ghost"
        :disabled="readOnly"
      >
        <template #item="{ element, index }">
          <QuestionEditor
            :question="element"
            :survey="survey"
            :number="questionNumbers[element.key]"
            :expanded="activeKey === element.key"
            :problems="problems[element.key] || []"
            @activate="activeKey = element.key"
            @remove="removeQuestion(section, index)"
            @duplicate="duplicateQuestion(section, index)"
          />
        </template>
      </draggable>
      <div v-if="!readOnly" class="row add-row">
        <button type="button" class="btn btn-sm" @click="addQuestion(section)">＋ 新增題目</button>
        <button v-if="si === survey.sections.length - 1" type="button" class="btn btn-sm" @click="addSection">＋ 新增區段（分頁）</button>
      </div>
    </section>
    </fieldset>

    <div v-if="!readOnly" class="savebar">
      <span v-if="problemCount" class="error-text" data-testid="problem-count">有 {{ problemCount }} 個問題需要修正，請查看標紅處</span>
      <span v-else-if="saved" class="saved">✓ 已儲存</span>
      <span v-else-if="dirty" class="muted small">尚未儲存</span>
      <span class="spacer"></span>
      <button class="btn btn-primary" :disabled="saving" @click="save">{{ saving ? '儲存中…' : '儲存' }}</button>
    </div>
  </div>
</template>

<style scoped>
.editor {
  max-width: 820px;
  margin: 0 auto;
  padding-bottom: 80px;
}
.page-title {
  font-size: 20px;
  margin: 0;
}
.head-card {
  border-top: 8px solid var(--primary);
}
.survey-title {
  font-size: 24px !important;
  font-weight: 700;
}
.settings summary {
  cursor: pointer;
  font-weight: 600;
  margin-bottom: 12px;
}
.settings > * + * {
  margin-top: 12px;
}
.check {
  display: flex;
  align-items: center;
  gap: 8px;
}
.error-list {
  margin: 6px 0 0;
  padding-left: 20px;
}
.link-btn {
  padding: 0;
  border: none;
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  text-decoration: underline;
  cursor: pointer;
}
.section-block {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.section-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  background: var(--primary-soft);
  border-color: var(--primary-border);
}
.section-card.problem {
  border-color: var(--danger);
}
.section-tag {
  font-weight: 700;
  color: var(--primary);
  font-size: 14px;
}
.section-title {
  font-weight: 600;
}
.section-desc {
  min-height: 44px;
}
.section-cond .cond {
  margin-top: 8px;
  padding: 12px;
  border-radius: 8px;
  background: var(--surface);
}
.q-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 12px;
}
.ghost {
  opacity: 0.4;
}
.add-row {
  justify-content: center;
}
/* fieldset 本身沿用 .stack 的間距（與上方提示隔開），內部各區塊也以 .stack 排列 */
.ro-fieldset {
  min-width: 0;
  margin-inline: 0;
  margin-bottom: 0;
  padding: 0;
  border: 0;
}
.savebar {
  position: sticky;
  bottom: 0;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: 0 -4px 16px rgba(16, 24, 40, 0.08);
  z-index: 10;
}
.saved {
  color: var(--success);
  font-weight: 600;
}
.alert ul {
  margin: 6px 0 0;
  padding-left: 20px;
}
</style>
