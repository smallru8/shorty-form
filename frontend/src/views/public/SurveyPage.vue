<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import SurveyForm from '../../components/SurveyForm.vue'
import LanguageSwitcher from '../../components/LanguageSwitcher.vue'
import { publicApi } from '../../api.js'

const props = defineProps({ id: { type: String, required: true } })
const route = useRoute()
const { t, te, locale } = useI18n()

// 帳號：?account=xxx 轉帶給 API；若上游閘道有注入帳號 header（名稱由後端 ACCOUNT_HEADER 決定），後端會自行讀取
const queryAccount = computed(() => (typeof route.query.account === 'string' ? route.query.account : undefined))

const survey = ref(null)
const loading = ref(true)
const loadError = ref(null) // { code, startAt }
const submitting = ref(false)
const submitError = ref(null) // 錯誤代碼
const serverErrors = ref({})
const done = ref(null)
const formKey = ref(0)

// 錯誤只保存代碼，畫面依目前語言翻譯，切換語言時會即時更新
function errorText(code) {
  return code && te(`errors.${code}`) ? t(`errors.${code}`) : t('errors.unknown')
}
const loadErrorText = computed(() => {
  const e = loadError.value
  if (!e) return ''
  if (e.code === 'not_started' && e.startAt) {
    return t('errors.not_started_at', { time: new Date(e.startAt).toLocaleString(locale.value) })
  }
  return errorText(e.code)
})
const submitErrorText = computed(() => {
  if (!submitError.value) return ''
  return submitError.value === 'validation_error' ? t('survey.fixErrors') : errorText(submitError.value)
})

async function load() {
  loading.value = true
  loadError.value = null
  try {
    survey.value = await publicApi.getSurvey(props.id, queryAccount.value)
    document.title = survey.value.title
  } catch (e) {
    loadError.value = { code: e?.code, startAt: e?.detail?.start_at }
  } finally {
    loading.value = false
  }
}

async function onSubmit(payload) {
  submitting.value = true
  submitError.value = null
  serverErrors.value = {}
  try {
    done.value = await publicApi.submit(props.id, queryAccount.value, payload)
    window.scrollTo({ top: 0 })
  } catch (e) {
    if (e.code === 'validation_error') serverErrors.value = e.detail.errors || {}
    submitError.value = e.code || 'unknown'
  } finally {
    submitting.value = false
  }
}

function again() {
  done.value = null
  formKey.value++
  load()
}

const blocked = computed(
  () => survey.value?.already_submitted && survey.value.response_policy === 'once',
)

onMounted(load)
watch(() => [props.id, queryAccount.value], load)
</script>

<template>
  <main class="page">
    <div class="lang-bar"><LanguageSwitcher /></div>
    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>

    <div v-else-if="loadError" class="card center-card" data-testid="load-error">
      <img src="/logo.png" alt="" class="big-icon" width="47" height="56" />
      <p>{{ loadErrorText }}</p>
    </div>

    <template v-else-if="survey">
      <header class="card head">
        <h1>{{ survey.title }}</h1>
        <p v-if="survey.description" class="desc">{{ survey.description }}</p>
        <p v-if="survey.account" class="account small" data-testid="account">
          {{ t('survey.account') }}<strong>{{ survey.account }}</strong>
        </p>
        <p v-if="!done && !blocked" class="small req-note">{{ t('survey.requiredNote') }}</p>
      </header>

      <div v-if="done" class="card center-card" data-testid="done">
        <div class="big-icon">✅</div>
        <h2>{{ done.updated ? t('survey.updated') : t('survey.submitted') }}</h2>
        <p class="pre">{{ done.message || t('survey.thanks') }}</p>
        <!-- 完成頁不提供「再填一份」；只有「重填覆蓋」的問卷可重新填寫 -->
        <button v-if="survey.response_policy === 'overwrite'" class="btn" data-testid="refill" @click="again">
          {{ t('survey.refill') }}
        </button>
      </div>

      <div v-else-if="blocked" class="card center-card" data-testid="blocked">
        <div class="big-icon">🙏</div>
        <p>{{ t('survey.blocked') }}</p>
      </div>

      <template v-else>
        <p v-if="survey.already_submitted" class="alert alert-warning" data-testid="overwrite-note">
          {{ t('survey.overwriteNote') }}
        </p>
        <p v-if="submitError" class="alert alert-error" role="alert">{{ submitErrorText }}</p>
        <SurveyForm
          :key="formKey"
          :survey="survey"
          :server-errors="serverErrors"
          :submitting="submitting"
          @submit="onSubmit"
        />
      </template>
    </template>
  </main>
</template>

<style scoped>
.page {
  max-width: 760px;
  margin: 0 auto;
  padding: 24px 16px 48px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.lang-bar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: -4px;
}
.head {
  border-top: 8px solid var(--primary);
}
.head h1 {
  font-size: 26px;
  word-break: break-word;
}
.desc {
  white-space: pre-wrap;
  margin: 0 0 8px;
}
.account {
  display: inline-block;
  margin: 4px 0 0;
  padding: 4px 10px;
  border-radius: 6px;
  background: var(--primary-soft);
  color: var(--primary-hover);
}
.req-note {
  color: var(--danger);
  margin: 8px 0 0;
}
.center-card {
  text-align: center;
  padding: 40px 20px;
}
.big-icon {
  display: block;
  width: 47px;
  height: 56px;
  margin: 0 auto 8px;
}
.pre {
  white-space: pre-wrap;
}
@media (max-width: 640px) {
  .page {
    padding: 12px 12px 32px;
    gap: 12px;
  }
  .head h1 {
    font-size: 22px;
  }
}
</style>
