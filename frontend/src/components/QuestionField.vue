<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { DISPLAY_TYPES, OTHER_VALUE } from '../logic/conditions.js'
import { imageUrl } from '../api.js'
import ImageLightbox from './ImageLightbox.vue'

const props = defineProps({
  question: { type: Object, required: true },
  modelValue: { default: undefined },
  other: { type: String, default: '' },
  error: { type: String, default: '' },
  disabled: { type: Boolean, default: false },
  number: { type: [Number, String], default: '' },
})
const emit = defineEmits(['update:modelValue', 'update:other', 'blur'])
const { t } = useI18n()

const q = computed(() => props.question)
// 段落：純顯示（不是表單欄位），外層改用 section、標題用 h3
const isDisplay = computed(() => DISPLAY_TYPES.includes(q.value.type))
const settings = computed(() => q.value.settings || {})
const uid = computed(() => `q-${q.value.key}`)
const hasOther = computed(() => !!settings.value.has_other && ['radio', 'checkbox'].includes(q.value.type))

// 選項圖片：有任何選項帶圖片時改用卡片格狀排列
const optionImages = computed(() => {
  const map = {}
  for (const [label, id] of Object.entries(settings.value.option_images || {})) {
    const url = imageUrl(id)
    if (url) map[label] = url
  }
  return map
})
// 題目圖片（可多張）
const questionImages = computed(() => {
  const ids = Array.isArray(settings.value.images) ? settings.value.images : []
  const total = ids.length
  return ids
    .map((id) => imageUrl(id))
    .filter(Boolean)
    .map((src, i) => {
      const name = q.value.title || t('field.questionImage')
      return { src, alt: total > 1 ? `${name}（${i + 1}）` : name }
    })
})

// 放大檢視：{ list: [{ src, alt }], index }
const zoomed = ref(null)
function zoomQuestion(index) {
  zoomed.value = { list: questionImages.value, index }
}
function zoomOption(opt) {
  const list = (q.value.options || []).filter((o) => optionImages.value[o]).map((o) => ({ src: optionImages.value[o], alt: o }))
  zoomed.value = { list, index: Math.max(0, list.findIndex((x) => x.alt === opt)) }
}

const hasImages = computed(
  () => ['radio', 'checkbox'].includes(q.value.type) && (q.value.options || []).some((o) => optionImages.value[o]),
)

const scaleValues = computed(() => {
  const lo = Number(settings.value.min ?? 1)
  const hi = Number(settings.value.max ?? 5)
  const out = []
  for (let i = lo; i <= hi; i++) out.push(i)
  return out
})

// 手機版刻度每列幾個：7 個以內一列排完，超過則平均分成兩列（例如 0–10 為 6 + 5）
const scaleCols = computed(() => scaleValues.value.length)
// 超過 7 個選項時手機改用較窄的圓角方塊，維持單列不折行
const scaleDense = computed(() => scaleValues.value.length > 7)

const text = computed({
  get: () => props.modelValue ?? '',
  set: (v) => emit('update:modelValue', v),
})

const checkboxValues = computed(() => (Array.isArray(props.modelValue) ? props.modelValue : []))

// 互斥選項（例如「以上皆無」）：選了就停用其他選項，多選題同時取消其他勾選
const exclusiveOptions = computed(() =>
  ['radio', 'checkbox'].includes(q.value.type) && Array.isArray(settings.value.exclusive_options)
    ? settings.value.exclusive_options.filter((o) => (q.value.options || []).includes(o))
    : [],
)
const selectedExclusive = computed(() => {
  if (q.value.type === 'radio') return exclusiveOptions.value.includes(props.modelValue) ? props.modelValue : null
  if (q.value.type === 'checkbox') return checkboxValues.value.find((v) => exclusiveOptions.value.includes(v)) ?? null
  return null
})
function optionDisabled(value) {
  return selectedExclusive.value !== null && value !== selectedExclusive.value
}

function selectRadio(value) {
  emit('update:modelValue', value)
  if (exclusiveOptions.value.includes(value) && props.other) emit('update:other', '')
}
// 單選：互斥選項再點一次可取消，避免其他選項停用後無法改選
function onRadioClick(value) {
  if (props.modelValue === value && exclusiveOptions.value.includes(value)) emit('update:modelValue', undefined)
}

function toggleCheckbox(value, checked) {
  if (checked && exclusiveOptions.value.includes(value)) {
    emit('update:modelValue', [value])
    if (props.other) emit('update:other', '')
    return
  }
  const set = new Set(checkboxValues.value)
  if (checked) set.add(value)
  else set.delete(value)
  // 依選項原順序輸出
  const order = [...(q.value.options || []), OTHER_VALUE]
  emit('update:modelValue', order.filter((o) => set.has(o)))
}

function onOtherInput(e) {
  if (selectedExclusive.value !== null) return
  emit('update:other', e.target.value)
  // 輸入「其他」文字時自動勾選「其他」
  if (q.value.type === 'radio' && props.modelValue !== OTHER_VALUE) emit('update:modelValue', OTHER_VALUE)
  if (q.value.type === 'checkbox' && !checkboxValues.value.includes(OTHER_VALUE)) toggleCheckbox(OTHER_VALUE, true)
}

function clearChoice() {
  emit('update:modelValue', undefined)
}

const gridValue = computed(() =>
  props.modelValue && typeof props.modelValue === 'object' && !Array.isArray(props.modelValue) ? props.modelValue : {},
)
function gridChecked(row, col) {
  const sel = gridValue.value[row]
  return q.value.type === 'grid_checkbox' ? Array.isArray(sel) && sel.includes(col) : sel === col
}
function setGrid(row, col, checked) {
  const next = { ...gridValue.value }
  if (q.value.type === 'grid_checkbox') {
    const set = new Set(Array.isArray(next[row]) ? next[row] : [])
    if (checked) set.add(col)
    else set.delete(col)
    const cols = settings.value.columns || []
    next[row] = cols.filter((c) => set.has(c))
    if (!next[row].length) delete next[row]
  } else {
    next[row] = col
  }
  emit('update:modelValue', next)
}
</script>

<template>
  <component
    :is="isDisplay ? 'section' : 'fieldset'"
    class="question card"
    :class="{ 'has-error': error, statement: isDisplay }"
    :id="uid"
    :data-question="q.key"
    :data-type="q.type"
    :disabled="isDisplay ? undefined : disabled"
    :aria-invalid="isDisplay ? undefined : !!error"
    :aria-describedby="error ? `${uid}-err` : undefined"
  >
    <h3 v-if="isDisplay && q.title" class="q-title">{{ q.title }}</h3>
    <legend v-else-if="!isDisplay" class="q-title">
      <span v-if="number" class="q-num">{{ number }}.</span>
      {{ q.title }}
      <span v-if="q.required" class="req" :aria-label="t('field.required')">*</span>
    </legend>
    <p v-if="q.description" class="q-desc" :class="{ muted: !isDisplay }">{{ q.description }}</p>
    <div v-if="questionImages.length" class="q-images" :class="{ multi: questionImages.length > 1 }">
      <img
        v-for="(img, i) in questionImages"
        :key="i"
        :src="img.src"
        :alt="img.alt"
        class="q-image"
        tabindex="0"
        role="button"
        loading="lazy"
        :aria-label="`${t('field.zoomImage')}：${img.alt}`"
        data-testid="question-image"
        @click="zoomQuestion(i)"
        @keydown.enter.prevent="zoomQuestion(i)"
      />
    </div>

    <!-- 簡答 -->
    <input
      v-if="q.type === 'short_text'"
      type="text"
      v-model="text"
      :inputmode="['number', 'integer'].includes(settings.validation?.type) ? 'decimal' : undefined"
      :placeholder="t('field.placeholder')"
      @blur="emit('blur')"
    />

    <!-- 詳答 -->
    <textarea v-else-if="q.type === 'paragraph'" v-model="text" :placeholder="t('field.placeholder')" rows="4" @blur="emit('blur')" />

    <!-- 單選 -->
    <div v-else-if="q.type === 'radio'" class="choices" :class="{ 'has-images': hasImages }" role="radiogroup">
      <div v-for="opt in q.options" :key="opt" class="choice-cell">
      <label class="choice" :class="{ 'is-disabled': optionDisabled(opt) }">
        <img v-if="optionImages[opt]" :src="optionImages[opt]" alt="" class="choice-img" loading="lazy" />
        <span class="choice-line">
          <input
            type="radio"
            :name="uid"
            :value="opt"
            :checked="modelValue === opt"
            :disabled="optionDisabled(opt)"
            @click="onRadioClick(opt)"
            @change="selectRadio(opt)"
          />
          <span>{{ opt }}</span>
        </span>
      </label>
        <!-- 放大鈕放在 label 外，避免成為選項名稱的一部分、也不會觸發選取 -->
        <button
          v-if="optionImages[opt]"
          type="button"
          class="zoom-btn"
          :aria-label="`${t('field.zoomImage')}：${opt}`"
          @click="zoomOption(opt)"
        >⤢</button>
      </div>
      <label v-if="hasOther" class="choice choice-other" :class="{ 'is-disabled': optionDisabled(OTHER_VALUE) }">
        <input
          type="radio"
          :name="uid"
          :value="OTHER_VALUE"
          :checked="modelValue === OTHER_VALUE"
          :disabled="optionDisabled(OTHER_VALUE)"
          @change="emit('update:modelValue', OTHER_VALUE)"
        />
        <span>{{ t('field.otherLabel') }}</span>
        <input
          type="text"
          class="other-input"
          :value="other"
          :aria-label="t('field.other')"
          :disabled="optionDisabled(OTHER_VALUE)"
          @input="onOtherInput"
        />
      </label>
      <p v-if="selectedExclusive !== null" class="exclusive-hint small muted" data-testid="exclusive-hint">
        {{ t('field.exclusiveHint', { opt: selectedExclusive }) }}
      </p>
      <button v-if="modelValue && (!q.required || selectedExclusive !== null)" type="button" class="btn btn-ghost btn-sm clear" @click="clearChoice">
        {{ t('field.clear') }}
      </button>
    </div>

    <!-- 多選 -->
    <div v-else-if="q.type === 'checkbox'" class="choices" :class="{ 'has-images': hasImages }">
      <div v-for="opt in q.options" :key="opt" class="choice-cell">
      <label class="choice" :class="{ 'is-disabled': optionDisabled(opt) }">
        <img v-if="optionImages[opt]" :src="optionImages[opt]" alt="" class="choice-img" loading="lazy" />
        <span class="choice-line">
          <input
            type="checkbox"
            :value="opt"
            :checked="checkboxValues.includes(opt)"
            :disabled="optionDisabled(opt)"
            @change="toggleCheckbox(opt, $event.target.checked)"
          />
          <span>{{ opt }}</span>
        </span>
      </label>
        <!-- 放大鈕放在 label 外，避免成為選項名稱的一部分、也不會觸發選取 -->
        <button
          v-if="optionImages[opt]"
          type="button"
          class="zoom-btn"
          :aria-label="`${t('field.zoomImage')}：${opt}`"
          @click="zoomOption(opt)"
        >⤢</button>
      </div>
      <label v-if="hasOther" class="choice choice-other" :class="{ 'is-disabled': optionDisabled(OTHER_VALUE) }">
        <input
          type="checkbox"
          :value="OTHER_VALUE"
          :checked="checkboxValues.includes(OTHER_VALUE)"
          :disabled="optionDisabled(OTHER_VALUE)"
          @change="toggleCheckbox(OTHER_VALUE, $event.target.checked)"
        />
        <span>{{ t('field.otherLabel') }}</span>
        <input
          type="text"
          class="other-input"
          :value="other"
          :aria-label="t('field.other')"
          :disabled="optionDisabled(OTHER_VALUE)"
          @input="onOtherInput"
        />
      </label>
      <p v-if="selectedExclusive !== null" class="exclusive-hint small muted" data-testid="exclusive-hint">
        {{ t('field.exclusiveHint', { opt: selectedExclusive }) }}
      </p>
    </div>

    <!-- 下拉 -->
    <select
      v-else-if="q.type === 'dropdown'"
      :value="modelValue ?? ''"
      @change="emit('update:modelValue', $event.target.value || undefined)"
    >
      <option value="">{{ t('field.select') }}</option>
      <option v-for="opt in q.options" :key="opt" :value="opt">{{ opt }}</option>
    </select>

    <!-- 線性刻度 -->
    <div v-else-if="q.type === 'linear_scale'" class="scale" :class="{ 'scale-dense': scaleDense }" :style="{ '--scale-cols': scaleCols }">
      <span v-if="settings.min_label" class="scale-label scale-min">{{ settings.min_label }}</span>
      <div class="scale-options" role="radiogroup">
        <label v-for="n in scaleValues" :key="n" class="scale-option" :class="{ active: modelValue === n }">
          <input
            type="radio"
            class="sr-only"
            :name="uid"
            :value="n"
            :checked="modelValue === n"
            @change="emit('update:modelValue', n)"
          />
          <span>{{ n }}</span>
        </label>
      </div>
      <span v-if="settings.max_label" class="scale-label scale-max">{{ settings.max_label }}</span>
    </div>

    <!-- 方格 -->
    <div v-else-if="q.type === 'grid_radio' || q.type === 'grid_checkbox'" class="grid-q">
      <table class="grid-table">
        <thead>
          <tr>
            <th></th>
            <th v-for="col in settings.columns" :key="col" scope="col">{{ col }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in settings.rows" :key="row">
            <th scope="row">{{ row }}</th>
            <td v-for="col in settings.columns" :key="col">
              <label class="grid-cell">
                <input
                  :type="q.type === 'grid_radio' ? 'radio' : 'checkbox'"
                  :name="`${uid}-t-${row}`"
                  :aria-label="`${row} - ${col}`"
                  :checked="gridChecked(row, col)"
                  @change="setGrid(row, col, $event.target.checked)"
                />
              </label>
            </td>
          </tr>
        </tbody>
      </table>
      <div class="grid-list">
        <div v-for="row in settings.rows" :key="row" class="grid-row">
          <div class="grid-row-title">{{ row }}</div>
          <label v-for="col in settings.columns" :key="col" class="choice">
            <input
              :type="q.type === 'grid_radio' ? 'radio' : 'checkbox'"
              :name="`${uid}-m-${row}`"
              :checked="gridChecked(row, col)"
              @change="setGrid(row, col, $event.target.checked)"
            />
            <span>{{ col }}</span>
          </label>
        </div>
      </div>
    </div>

    <!-- 日期 / 時間 -->
    <input
      v-else-if="q.type === 'date'"
      type="date"
      class="narrow"
      :value="modelValue ?? ''"
      @input="emit('update:modelValue', $event.target.value || undefined)"
    />
    <input
      v-else-if="q.type === 'time'"
      type="time"
      class="narrow"
      :value="modelValue ?? ''"
      @input="emit('update:modelValue', $event.target.value || undefined)"
    />

    <p v-if="error" :id="`${uid}-err`" class="error-text q-error" role="alert">⚠ {{ error }}</p>
    <ImageLightbox
      :images="zoomed?.list || []"
      :index="zoomed ? zoomed.index : null"
      @update:index="zoomed.index = $event"
      @close="zoomed = null"
    />
  </component>
</template>

<style scoped>
.question {
  border: 1px solid var(--border);
  margin-inline: 0;
  margin-bottom: 0;
  min-width: 0;
}
.question.has-error {
  border-color: var(--danger);
  box-shadow: 0 0 0 1px var(--danger);
}
.q-title {
  float: left;
  width: 100%;
  padding: 0;
  margin-bottom: 8px;
  font-size: 17px;
  font-weight: 600;
}
.q-title + * {
  clear: both;
}
.statement .q-title {
  margin-top: 0;
}
.statement .q-desc {
  font-size: 15px;
  line-height: 1.7;
}
.statement .q-desc:last-child,
.statement .q-images:last-child {
  margin-bottom: 0;
}
.q-num {
  color: var(--muted);
  margin-right: 4px;
}
.req {
  color: var(--danger);
  margin-left: 2px;
}
.q-desc {
  clear: both;
  margin: 0 0 12px;
  font-size: 14px;
  white-space: pre-wrap;
}
.choices {
  clear: both;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.choice {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 44px;
  padding: 6px 10px;
  margin: 0 -10px;
  border-radius: 8px;
}
.choice:hover {
  background: var(--surface-2);
}
.choice-other {
  flex-wrap: wrap;
}
/* 一般選項：choice-line 不產生額外排版 */
.choice-line {
  display: contents;
}
/* 選項圖片：卡片格狀，手機約兩欄 */
.choices.has-images {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 12px;
}
.has-images .choice-cell,
.has-images .choice {
  height: 100%;
}
.has-images .choice {
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
  margin: 0;
  padding: 8px;
  border: 1px solid var(--border);
  cursor: pointer;
}
.has-images .choice:has(input:checked) {
  border-color: var(--primary);
  box-shadow: 0 0 0 1px var(--primary);
  background: var(--primary-soft);
}
.has-images .choice-line {
  display: flex;
  align-items: center;
  gap: 10px;
  word-break: break-word;
}
.choice-cell {
  position: relative;
}
.choice-img {
  display: block;
  width: 100%;
  aspect-ratio: 4 / 3;
  object-fit: contain;
  border-radius: 6px;
  background: var(--surface-2);
}
.zoom-btn {
  position: absolute;
  top: 14px;
  right: 14px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.92);
  color: #111;
  font-size: 18px;
  line-height: 1;
  cursor: zoom-in;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.15);
}
.zoom-btn:hover {
  background: #fff;
}
.q-images {
  clear: both;
  margin: 0 0 14px;
}
.q-image {
  display: block;
  max-width: 100%;
  max-height: 420px;
  object-fit: contain;
  border-radius: 8px;
  background: var(--surface-2);
  cursor: zoom-in;
}
/* 多張：縮圖格狀排列，點擊放大後可左右切換 */
.q-images.multi {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 8px;
}
.q-images.multi .q-image {
  width: 100%;
  max-height: none;
  aspect-ratio: 4 / 3;
}
.q-image:focus-visible {
  outline: 3px solid rgba(var(--primary-rgb), 0.5);
  outline-offset: 2px;
}
.has-images .choice-other,
.has-images .clear {
  grid-column: 1 / -1;
}
.has-images .choice-other {
  flex-direction: row;
  align-items: center;
}
.other-input {
  flex: 1;
  min-width: 140px;
  min-height: 38px !important;
  padding: 6px 10px !important;
}
.clear {
  align-self: flex-end;
  color: var(--muted);
}
.narrow {
  max-width: 240px;
}
.choice.is-disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.choice.is-disabled input {
  cursor: not-allowed;
}
.exclusive-hint {
  margin: 0;
  grid-column: 1 / -1;
}
.scale {
  clear: both;
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.scale-options {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.scale-option {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border: 1px solid var(--border);
  border-radius: 50%;
  font-weight: 600;
  user-select: none;
  transition: background 0.15s, color 0.15s;
}
.scale-option:hover {
  border-color: var(--primary);
}
.scale-option.active {
  background: var(--primary);
  border-color: var(--primary);
  color: #fff;
}
.scale-option:focus-within {
  box-shadow: 0 0 0 3px rgba(var(--primary-rgb), 0.3);
}
.scale-label {
  font-size: 14px;
  color: var(--muted);
}
.grid-q {
  clear: both;
}
.grid-table {
  width: 100%;
  border-collapse: collapse;
}
.grid-table th,
.grid-table td {
  padding: 8px;
  text-align: center;
  font-size: 14px;
}
.grid-table tbody th {
  text-align: left;
  font-weight: 500;
}
.grid-table tbody tr:nth-child(odd) {
  background: var(--surface-2);
}
.grid-cell {
  display: flex;
  justify-content: center;
  align-items: center;
  min-height: 40px;
}
.grid-list {
  display: none;
}
.grid-row {
  padding: 10px 0;
  border-top: 1px solid var(--border);
}
.grid-row-title {
  font-weight: 600;
  margin-bottom: 4px;
}
.q-error {
  margin: 10px 0 0;
}
@media (max-width: 640px) {
  .q-images.multi {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .choices.has-images {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }
  .grid-table {
    display: none;
  }
  .grid-list {
    display: block;
  }
  /* 手機：選項等寬排成一列（不折行），兩端標籤同一行置於下方、分別靠左右 */
  .scale {
    display: grid;
    grid-template-columns: 1fr 1fr;
    grid-template-areas:
      'opts opts'
      'min max';
    gap: 8px 12px;
  }
  .scale-options {
    grid-area: opts;
    display: grid;
    grid-template-columns: repeat(var(--scale-cols), minmax(0, 1fr));
    gap: 6px;
    justify-items: center;
  }
  .scale-option {
    width: 100%;
    max-width: 48px;
    height: auto;
    aspect-ratio: 1;
  }
  .scale-dense .scale-options {
    gap: 4px;
  }
  .scale-dense .scale-option {
    max-width: none;
    height: 44px;
    aspect-ratio: auto;
    border-radius: 10px;
    font-size: 14px;
  }
  .scale-min {
    grid-area: min;
    justify-self: start;
  }
  .scale-max {
    grid-area: max;
    justify-self: end;
    text-align: right;
  }
  .narrow {
    max-width: none;
  }
}
</style>
