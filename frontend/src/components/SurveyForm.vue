<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import QuestionField from './QuestionField.vue'
import { carriedQuestion, computeVisibility, DISPLAY_TYPES } from '../logic/conditions.js'
import { questionError, validateSubmission } from '../logic/validation.js'

const props = defineProps({
  survey: { type: Object, required: true },
  initialAnswers: { type: Object, default: () => ({}) },
  initialOthers: { type: Object, default: () => ({}) },
  serverErrors: { type: Object, default: () => ({}) },
  submitting: { type: Boolean, default: false },
  submitLabel: { type: String, default: '' },
})
const emit = defineEmits(['submit'])
const { t } = useI18n()

/** 驗證錯誤 { key, params } / { text } → 目前語言的文字 */
function translate(error) {
  if (!error) return ''
  if (error.text) return error.text
  return t(`validation.${error.key}`, error.params || {})
}

const answers = reactive(JSON.parse(JSON.stringify(props.initialAnswers || {})))
const others = reactive({ ...(props.initialOthers || {}) })
const pageIndex = ref(0)
const attempted = reactive(new Set()) // 已嘗試前往下一頁/送出的區段
const touched = reactive(new Set())
const localServerErrors = ref({ ...props.serverErrors })
watch(
  () => props.serverErrors,
  (v) => {
    localServerErrors.value = { ...v }
    const keys = Object.keys(v || {})
    if (keys.length) jumpToQuestion(keys[0])
  },
)

const visibility = computed(() => computeVisibility(props.survey, answers))
const pages = computed(() => (props.survey.sections || []).filter((s) => visibility.value.sections.includes(s.key)))
const currentPage = computed(() => pages.value[Math.min(pageIndex.value, pages.value.length - 1)])
const isLast = computed(() => pageIndex.value >= pages.value.length - 1)
// 帶入選項的題目只顯示來源題選了的列／選項
const visibleQuestions = computed(() =>
  (currentPage.value?.questions || [])
    .filter((q) => visibility.value.questions.includes(q.key))
    .map((q) => carriedQuestion(q, visibility.value.carried[q.key])),
)

// 驗證用的答案：帶入選項的題目去掉已不顯示的列／選項
function answerFor(q) {
  if (!visibility.value.carried[q.key] || DISPLAY_TYPES.includes(q.type)) return answers[q.key]
  return visibility.value.answers[q.key]
}

watch(
  () => pages.value.length,
  (n) => {
    if (pageIndex.value > n - 1) pageIndex.value = Math.max(0, n - 1)
  },
)

function errorFor(q) {
  const local = questionError(q, answerFor(q), others[q.key])
  // 後端回傳的錯誤訊息為固定語言，改顯示本地翻譯；本地判斷不出原因時顯示通用訊息
  if (localServerErrors.value[q.key]) return translate(local) || t('validation.invalid')
  if (!attempted.has(currentPage.value?.key) && !touched.has(q.key)) return ''
  return translate(local)
}

function update(q, value) {
  answers[q.key] = value
  delete localServerErrors.value[q.key]
  if (q.type !== 'short_text' && q.type !== 'paragraph') touched.add(q.key)
}
function updateOther(q, value) {
  others[q.key] = value
  delete localServerErrors.value[q.key]
}

function pageErrors() {
  return visibleQuestions.value.filter((q) => questionError(q, answerFor(q), others[q.key]))
}

async function scrollToFirstError() {
  await nextTick()
  const el = document.querySelector('.question.has-error')
  if (el) {
    el.scrollIntoView({ behavior: 'smooth', block: 'center' })
    el.querySelector('input, select, textarea')?.focus({ preventScroll: true })
  }
}

async function jumpToQuestion(key) {
  const idx = pages.value.findIndex((s) => s.questions.some((q) => q.key === key))
  if (idx >= 0) {
    pageIndex.value = idx
    attempted.add(pages.value[idx].key)
  }
  await scrollToFirstError()
}

function scrollTop() {
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function next() {
  attempted.add(currentPage.value.key)
  if (pageErrors().length) return scrollToFirstError()
  pageIndex.value++
  scrollTop()
}

function prev() {
  pageIndex.value = Math.max(0, pageIndex.value - 1)
  scrollTop()
}

function submit() {
  attempted.add(currentPage.value.key)
  const result = validateSubmission(props.survey, answers, others)
  const keys = Object.keys(result.errors)
  if (keys.length) return jumpToQuestion(keys[0])
  emit('submit', { answers: result.answers, others: result.others })
}

defineExpose({ answers, others, pageIndex })
</script>

<template>
  <form class="survey-form" novalidate @submit.prevent="isLast ? submit() : next()">
    <div v-if="pages.length > 1" class="progress" aria-hidden="true">
      <div class="progress-bar" :style="{ width: `${((pageIndex + 1) / pages.length) * 100}%` }"></div>
    </div>

    <section v-if="currentPage" :key="currentPage.key" class="stack" :data-section="currentPage.key">
      <header v-if="pageIndex > 0 && (currentPage.title || currentPage.description)" class="card section-head">
        <h2>{{ currentPage.title }}</h2>
        <p v-if="currentPage.description" class="muted">{{ currentPage.description }}</p>
      </header>

      <QuestionField
        v-for="q in visibleQuestions"
        :key="q.key"
        :question="q"
        :model-value="answers[q.key]"
        :other="others[q.key] || ''"
        :error="errorFor(q)"
        @update:model-value="update(q, $event)"
        @update:other="updateOther(q, $event)"
        @blur="touched.add(q.key)"
      />
      <p v-if="!visibleQuestions.length" class="card muted">{{ t('form.emptyPage') }}</p>
    </section>

    <div class="nav">
      <button v-if="pageIndex > 0" type="button" class="btn" @click="prev">{{ t('form.prev') }}</button>
      <span class="spacer"></span>
      <span v-if="pages.length > 1" class="muted small page-no">{{ t('form.page', { current: pageIndex + 1, total: pages.length }) }}</span>
      <button v-if="!isLast" type="submit" class="btn btn-primary">{{ t('form.next') }}</button>
      <button v-else type="submit" class="btn btn-primary" :disabled="submitting">
        {{ submitting ? t('form.submitting') : submitLabel || t('form.submit') }}
      </button>
    </div>
  </form>
</template>

<style scoped>
.survey-form {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.progress {
  height: 6px;
  background: var(--border);
  border-radius: 999px;
  overflow: hidden;
}
.progress-bar {
  height: 100%;
  background: var(--primary);
  transition: width 0.25s;
}
.section-head {
  border-top: 6px solid var(--primary);
}
.section-head h2 {
  font-size: 20px;
}
.section-head p {
  margin: 0;
  white-space: pre-wrap;
}
.nav {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 4px 0 24px;
}
.spacer {
  flex: 1;
}
@media (max-width: 640px) {
  .nav .btn {
    flex: 1;
  }
  .page-no {
    display: none;
  }
}
</style>
