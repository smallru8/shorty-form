<script setup>
import { onMounted, ref } from 'vue'
import SurveyForm from '../../components/SurveyForm.vue'
import { adminApi } from '../../api.js'

const props = defineProps({ id: { type: String, required: true } })
const survey = ref(null)
const error = ref('')
const result = ref(null)
const formKey = ref(0)

onMounted(async () => {
  try {
    survey.value = await adminApi.getSurvey(props.id)
  } catch (e) {
    error.value = e.message
  }
})

function onSubmit(payload) {
  result.value = payload
  window.scrollTo({ top: 0, behavior: 'smooth' })
}
function reset() {
  result.value = null
  formKey.value++
}
</script>

<template>
  <div class="preview">
    <div class="row bar">
      <RouterLink :to="`/admin/surveys/${id}`" class="btn btn-sm btn-ghost">← 回編輯</RouterLink>
      <span class="badge">預覽模式：不會儲存回覆</span>
      <span class="spacer"></span>
      <a :href="`/survey/${id}`" target="_blank" rel="noopener" class="btn btn-sm">開啟前台</a>
    </div>
    <p v-if="error" class="alert alert-error">{{ error }}</p>
    <template v-if="survey">
      <header class="card head">
        <h1>{{ survey.title }}</h1>
        <p v-if="survey.description" class="pre">{{ survey.description }}</p>
      </header>
      <div v-if="result" class="card stack">
        <p class="alert alert-success">驗證通過！實際送出時會儲存以下答案（隱藏題目的答案已被排除）：</p>
        <pre class="json">{{ JSON.stringify(result, null, 2) }}</pre>
        <button class="btn" @click="reset">重新預覽</button>
      </div>
      <SurveyForm v-else :key="formKey" :survey="survey" submit-label="送出（預覽）" @submit="onSubmit" />
    </template>
  </div>
</template>

<style scoped>
.preview {
  max-width: 760px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.head {
  border-top: 8px solid var(--primary);
}
.pre {
  white-space: pre-wrap;
}
.json {
  background: var(--surface-2);
  padding: 12px;
  border-radius: 8px;
  overflow-x: auto;
  font-size: 13px;
}
</style>
