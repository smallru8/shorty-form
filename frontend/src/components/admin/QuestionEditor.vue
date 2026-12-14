<script setup>
import { computed, ref } from 'vue'
import ConditionEditor from './ConditionEditor.vue'
import ListEditor from './ListEditor.vue'
import { adminApi, imageUrl } from '../../api.js'
import { CARRY_TYPES, CHOICE_TYPES, DISPLAY_TYPES, GRID_TYPES, QUESTION_TYPES, TEXT_TYPES, carryList } from '../../logic/conditions.js'
import {
  BRANCH_TYPES,
  EXCLUSIVE_TYPES,
  IMAGE_OPTION_TYPES,
  MAX_QUESTION_IMAGES,
  applyTypeDefaults,
  branchRowInUse,
  carrySourceItems,
  carrySourcesBefore,
  onlyPlaceholders,
  renameCarriedItem,
  getBranch,
  renameExclusiveOption,
  renameOptionInConditions,
  renameRowInConditions,
  setBranch,
  sourcesBefore,
  targetsAfter,
  textRows,
} from '../../logic/editor.js'

const props = defineProps({
  question: { type: Object, required: true },
  survey: { type: Object, required: true },
  number: { type: Number, default: null }, // 段落不編號
  expanded: { type: Boolean, default: false },
  problems: { type: Array, default: () => [] },
})
const emit = defineEmits(['activate', 'remove', 'duplicate'])

const q = computed(() => props.question)
const typeLabel = computed(() => QUESTION_TYPES.find((t) => t.value === q.value.type)?.label)
const isDisplay = computed(() => DISPLAY_TYPES.includes(q.value.type))
// 收合時的標題：段落沒有標題時改顯示說明開頭
const summaryTitle = computed(() => {
  if (q.value.title) return q.value.title
  if (isDisplay.value) {
    const text = (q.value.description || '').trim().split(/\r?\n/)[0]
    if (text) return text
    const n = q.value.settings?.images?.length || 0
    return n ? `（${n} 張圖片）` : '（空白段落）'
  }
  return '（未命名問題）'
})
const sources = computed(() => sourcesBefore(props.survey, { questionKey: q.value.key }))
const showBranch = ref(false)

function changeType(type) {
  q.value.type = type
  applyTypeDefaults(q.value)
}

function toggleCondition(on) {
  q.value.visible_if = on ? { logic: 'and', conditions: [] } : null
}

function onRename(oldValue, newValue) {
  renameOptionInConditions(props.survey, q.value.key, oldValue, newValue)
  renameExclusiveOption(q.value, oldValue, newValue)
  renameCarriedItem(props.survey, q.value.key, oldValue, newValue)
  const images = q.value.settings?.option_images
  if (images && oldValue in images && oldValue !== newValue) {
    const next = { ...images, [newValue]: images[oldValue] }
    delete next[oldValue]
    q.value.settings.option_images = next
  }
}

// 帶入選項：只顯示前面某題選了的列（方格）或選項（選擇題）
const carrySources = computed(() => carrySourcesBefore(props.survey, q.value.key))
const carryFrom = computed(() => q.value.settings?.carry_from || '')
const carrySource = computed(() => carrySources.value.find((s) => s.key === carryFrom.value) || null)
const carryKind = computed(() => (GRID_TYPES.includes(q.value.type) ? '列' : '選項'))
const carryMissing = computed(() => {
  if (!carrySource.value) return []
  const opts = new Set((carrySource.value.options || []).map((o) => String(o).trim()))
  return carryList(q.value).filter((x) => String(x).trim() && !opts.has(String(x).trim()))
})
function sourceLabel(s) {
  return s.title || '（未命名問題）'
}
function fillFromSource() {
  const items = carrySourceItems(carrySource.value)
  if (!items.length) return
  if (GRID_TYPES.includes(q.value.type)) q.value.settings.rows = items
  else q.value.options = items
}
function setCarrySource(key) {
  if (!key) {
    delete q.value.settings.carry_from
    return
  }
  q.value.settings.carry_from = key
  // 清單還是預設內容（例如「列 1」）時直接帶入來源題的選項
  const list = carryList(q.value)
  if (!list.length || onlyPlaceholders(list, carryKind.value)) fillFromSource()
}
function toggleCarry(on) {
  setCarrySource(on ? carrySources.value[0]?.key || '' : '')
}

// 互斥選項（例如「以上皆無」）：選了就停用其他選項並取消勾選
const exclusiveOptions = computed(() => q.value.settings?.exclusive_options || [])
const exclusiveOpen = ref(false)
const showExclusive = computed(() => exclusiveOpen.value || exclusiveOptions.value.length > 0)
function toggleExclusive(on) {
  exclusiveOpen.value = on
  if (!on) delete q.value.settings.exclusive_options
}
function setExclusive(opt, on) {
  const set = new Set(exclusiveOptions.value)
  if (on) set.add(opt)
  else set.delete(opt)
  const list = q.value.options.filter((o) => set.has(o))
  if (list.length) q.value.settings.exclusive_options = list
  else delete q.value.settings.exclusive_options
}

function onRenameRow(oldValue, newValue) {
  renameRowInConditions(props.survey, q.value.key, oldValue, newValue)
  if (branchRow.value === oldValue) branchRow.value = newValue
}
function onRenameColumn(oldValue, newValue) {
  renameOptionInConditions(props.survey, q.value.key, oldValue, newValue)
}

// ---- 題目圖片（任何題型，可多張）
const questionImageInput = ref(null)
const questionImageUploading = ref(false)
const questionImageError = ref('')
const questionImages = computed(() => (Array.isArray(q.value.settings?.images) ? q.value.settings.images : []))
const canAddQuestionImage = computed(() => questionImages.value.length < MAX_QUESTION_IMAGES)

function setQuestionImages(list) {
  const next = { ...q.value.settings }
  if (list.length) next.images = list
  else delete next.images
  q.value.settings = next
}

function pickQuestionImage() {
  questionImageError.value = ''
  questionImageInput.value.value = ''
  questionImageInput.value.click()
}

async function onQuestionImageFile(event) {
  const files = [...(event.target.files || [])]
  if (!files.length) return
  const room = MAX_QUESTION_IMAGES - questionImages.value.length
  const errors = []
  if (files.length > room) errors.push(`題目圖片最多 ${MAX_QUESTION_IMAGES} 張，超過的 ${files.length - room} 張未上傳`)
  questionImageUploading.value = true
  questionImageError.value = ''
  try {
    // 依選取順序逐一上傳，失敗的略過並列出
    for (const file of files.slice(0, Math.max(room, 0))) {
      try {
        const img = await adminApi.uploadImage(file)
        setQuestionImages([...questionImages.value, img.id])
      } catch (e) {
        errors.push(`「${file.name}」上傳失敗：${e.message}`)
      }
    }
  } finally {
    questionImageUploading.value = false
    questionImageError.value = errors.join('；')
  }
}

function removeQuestionImage(i) {
  const list = [...questionImages.value]
  list.splice(i, 1)
  setQuestionImages(list)
}

function moveQuestionImage(i, delta) {
  const j = i + delta
  const list = [...questionImages.value]
  if (j < 0 || j >= list.length) return
  ;[list[i], list[j]] = [list[j], list[i]]
  setQuestionImages(list)
}

// ---- 選項圖片
const supportsImages = computed(() => IMAGE_OPTION_TYPES.includes(q.value.type))
const imageInput = ref(null)
const imageTarget = ref(null)
const uploading = ref(null)
const imageError = ref('')

function pickImage(optionText) {
  imageTarget.value = optionText
  imageError.value = ''
  imageInput.value.value = ''
  imageInput.value.click()
}

async function onImageFile(event) {
  const file = event.target.files?.[0]
  const target = imageTarget.value
  if (!file || target === null) return
  uploading.value = target
  imageError.value = ''
  try {
    const img = await adminApi.uploadImage(file)
    q.value.settings.option_images = { ...(q.value.settings.option_images || {}), [target]: img.id }
  } catch (e) {
    imageError.value = `「${target}」的圖片上傳失敗：${e.message}`
  } finally {
    uploading.value = null
  }
}

function clearImage(optionText) {
  const next = { ...(q.value.settings.option_images || {}) }
  delete next[optionText]
  if (Object.keys(next).length) q.value.settings.option_images = next
  else delete q.value.settings.option_images
}

// ---- 依答案顯示（分支）
const isGrid = computed(() => GRID_TYPES.includes(q.value.type))
const gridRows = computed(() => (isGrid.value ? q.value.settings?.rows || [] : []))
// 方格題：分支面板一次設定一列（預設為已設定條件的那一列，否則第一列）
const branchRow = ref(branchRowInUse(props.survey, q.value.key))
const activeRow = computed(() => {
  if (!isGrid.value) return null
  return gridRows.value.includes(branchRow.value) ? branchRow.value : gridRows.value[0] ?? null
})
const branchOptions = computed(() => {
  if (isGrid.value) return (q.value.settings?.columns || []).map((c) => ({ value: c, label: c }))
  if (q.value.type === 'linear_scale') {
    const out = []
    for (let i = Number(q.value.settings?.min ?? 1); i <= Number(q.value.settings?.max ?? 5); i++) out.push({ value: i, label: String(i) })
    return out
  }
  const opts = [...(q.value.options || [])].map((o) => ({ value: o, label: o }))
  if (q.value.settings?.has_other && q.value.type !== 'dropdown') opts.push({ value: '__other__', label: '其他' })
  return opts
})
const branchTargets = computed(() =>
  targetsAfter(props.survey, q.value.key).map((t) => ({ ...t, state: getBranch(t.item, q.value.key, activeRow.value) })),
)
function toggleBranch(target, value, checked) {
  const values = new Set(getBranch(target.item, q.value.key, activeRow.value).values)
  if (checked) values.add(value)
  else values.delete(value)
  const ordered = branchOptions.value.map((o) => o.value).filter((v) => values.has(v))
  setBranch(target.item, q.value.key, ordered, activeRow.value)
}
function branchLabel(o) {
  return isGrid.value ? `${activeRow.value} 選 ${o.label}` : o.label
}
function targetLabel(t) {
  if (t.kind === 'section') return `【區段】${t.item.title || '（未命名區段）'}`
  return t.item.title || '（未命名問題）'
}

const validationType = computed({
  get: () => q.value.settings?.validation?.type || '',
  set: (v) => {
    q.value.settings = { ...q.value.settings }
    if (!v) delete q.value.settings.validation
    else q.value.settings.validation = { type: v }
  },
})
function numOrNull(v) {
  return v === '' || v === null || v === undefined ? null : Number(v)
}
const scaleMaxOptions = [2, 3, 4, 5, 6, 7, 8, 9, 10]
</script>

<template>
  <div
    class="qe card"
    :class="{ expanded, problem: problems.length }"
    :data-question-key="q.key"
    @click="!expanded && emit('activate')"
  >
    <!-- 收合狀態 -->
    <div v-if="!expanded" class="summary">
      <span class="handle" title="拖拉排序" @click.stop>⋮⋮</span>
      <span v-if="number" class="num">{{ number }}.</span>
      <span class="title" :class="{ 'display-title': isDisplay && !q.title }">{{ summaryTitle }}<span v-if="q.required" class="req">*</span></span>
      <span class="badge">{{ typeLabel }}</span>
      <span v-if="q.visible_if" class="badge cond-badge" title="有顯示條件">條件</span>
    </div>
    <ul v-if="!expanded && problems.length" class="problem-list" data-testid="question-problems">
      <li v-for="p in problems" :key="p">⚠ {{ p }}</li>
    </ul>

    <!-- 展開編輯 -->
    <div v-else-if="expanded" class="edit stack" @click.stop>
      <ul v-if="problems.length" class="alert alert-error small problem-alert" role="alert" data-testid="question-problems">
        <li v-for="p in problems" :key="p">{{ p }}</li>
      </ul>
      <div class="row top">
        <span class="handle" title="拖拉排序">⋮⋮</span>
        <input
          v-model="q.title"
          class="title-input"
          type="text"
          :placeholder="isDisplay ? '標題（選填）' : '問題'"
          aria-label="問題標題"
        />
        <select :value="q.type" class="type-select" aria-label="題型" @change="changeType($event.target.value)">
          <option v-for="t in QUESTION_TYPES" :key="t.value" :value="t.value">{{ t.label }}</option>
        </select>
      </div>
      <textarea
        v-if="isDisplay"
        v-model="q.description"
        class="desc-textarea"
        rows="4"
        placeholder="說明文字（可換行）"
        aria-label="題目說明"
      />
      <textarea
        v-else
        v-model="q.description"
        class="desc-input"
        :rows="textRows(q.description)"
        placeholder="說明（選填，可換行）"
        aria-label="題目說明"
      />
      <p v-if="isDisplay" class="muted small">「段落」只做顯示，不需要作答；可放說明文字與最多 10 張圖片，標題可留白。</p>

      <!-- 題目圖片 -->
      <div class="q-image-row">
        <div v-if="questionImages.length" class="q-image-list">
          <figure v-for="(id, i) in questionImages" :key="id + i" class="q-image-item" data-testid="question-image-item">
            <img :src="imageUrl(id)" :alt="`題目圖片 ${i + 1}`" />
            <figcaption class="q-image-actions">
              <button
                type="button"
                class="btn btn-ghost btn-icon"
                :disabled="i === 0"
                :aria-label="`第 ${i + 1} 張題目圖片往前移`"
                @click="moveQuestionImage(i, -1)"
              >‹</button>
              <span class="muted small">{{ i + 1 }}</span>
              <button
                type="button"
                class="btn btn-ghost btn-icon"
                :disabled="i === questionImages.length - 1"
                :aria-label="`第 ${i + 1} 張題目圖片往後移`"
                @click="moveQuestionImage(i, 1)"
              >›</button>
              <button
                type="button"
                class="btn btn-ghost btn-icon danger"
                :aria-label="`移除第 ${i + 1} 張題目圖片`"
                @click="removeQuestionImage(i)"
              >✕</button>
            </figcaption>
          </figure>
        </div>
        <button
          v-if="canAddQuestionImage"
          type="button"
          class="btn btn-ghost btn-sm"
          :disabled="questionImageUploading"
          @click="pickQuestionImage"
        >
          🖼 {{ questionImageUploading ? '上傳中…' : '加入題目圖片' }}
          <span v-if="questionImages.length" class="muted small">（{{ questionImages.length }} / {{ MAX_QUESTION_IMAGES }}）</span>
        </button>
        <p v-else class="muted small">題目圖片已達上限 {{ MAX_QUESTION_IMAGES }} 張</p>
        <input
          ref="questionImageInput"
          type="file"
          multiple
          accept="image/png,image/jpeg,image/gif,image/webp"
          class="visually-hidden"
          data-testid="question-image-input"
          @change="onQuestionImageFile"
        />
        <p v-if="questionImageError" class="error-text" role="alert">{{ questionImageError }}</p>
      </div>

      <!-- 選擇題 -->
      <template v-if="CHOICE_TYPES.includes(q.type)">
        <ListEditor
          v-model="q.options"
          :marker="q.type === 'radio' ? 'radio' : q.type === 'checkbox' ? 'checkbox' : 'number'"
          :images="supportsImages ? q.settings.option_images || {} : null"
          :uploading="uploading"
          @rename="onRename"
          @pick-image="pickImage"
          @clear-image="clearImage"
        />
        <input
          v-if="supportsImages"
          ref="imageInput"
          type="file"
          accept="image/png,image/jpeg,image/gif,image/webp"
          class="visually-hidden"
          data-testid="option-image-input"
          @change="onImageFile"
        />
        <p v-if="imageError" class="error-text" role="alert">{{ imageError }}</p>
        <p v-if="q.type === 'dropdown' && q.settings.option_images" class="muted small">下拉選單不顯示圖片，儲存時會移除選項圖片。</p>
        <div class="row small">
          <label v-if="q.type !== 'dropdown'" class="inline">
            <input v-model="q.settings.has_other" type="checkbox" /> 加入「其他」選項（可自行填寫）
          </label>
          <template v-if="q.type === 'checkbox'">
            <label class="inline">至少選
              <input type="number" min="0" class="tiny" :value="q.settings.min_select ?? ''" @input="q.settings.min_select = numOrNull($event.target.value)" />項
            </label>
            <label class="inline">最多選
              <input type="number" min="0" class="tiny" :value="q.settings.max_select ?? ''" @input="q.settings.max_select = numOrNull($event.target.value)" />項
            </label>
          </template>
          <label v-if="EXCLUSIVE_TYPES.includes(q.type)" class="inline">
            <input
              type="checkbox"
              :checked="showExclusive"
              data-testid="exclusive-toggle"
              @change="toggleExclusive($event.target.checked)"
            />
            設定互斥選項（例如「以上皆無」）
          </label>
        </div>
        <div v-if="EXCLUSIVE_TYPES.includes(q.type) && showExclusive" class="exclusive small" data-testid="exclusive-options">
          <div class="muted">
            選了以下任一選項時，其他選項{{ q.type === 'checkbox' ? '會取消勾選並' : '' }}停用，填寫者要取消這個選項才能改選其他。
          </div>
          <div class="row">
            <label v-for="opt in q.options.filter((o) => String(o).trim())" :key="opt" class="inline">
              <input
                type="checkbox"
                :checked="exclusiveOptions.includes(opt)"
                :aria-label="`互斥選項：${opt}`"
                @change="setExclusive(opt, $event.target.checked)"
              />
              {{ opt }}
            </label>
          </div>
        </div>
      </template>

      <!-- 線性刻度 -->
      <div v-else-if="q.type === 'linear_scale'" class="grid-2">
        <div class="row">
          <select v-model.number="q.settings.min" class="tiny-select" aria-label="最小值">
            <option :value="0">0</option>
            <option :value="1">1</option>
          </select>
          <span>到</span>
          <select v-model.number="q.settings.max" class="tiny-select" aria-label="最大值">
            <option v-for="n in scaleMaxOptions" :key="n" :value="n">{{ n }}</option>
          </select>
        </div>
        <div class="stack-sm">
          <input v-model="q.settings.min_label" type="text" :placeholder="`${q.settings.min} 的標籤（選填）`" />
          <input v-model="q.settings.max_label" type="text" :placeholder="`${q.settings.max} 的標籤（選填）`" />
        </div>
      </div>

      <!-- 方格 -->
      <div v-else-if="GRID_TYPES.includes(q.type)" class="grid-2">
        <div>
          <div class="sub">列</div>
          <ListEditor v-model="q.settings.rows" marker="number" placeholder="列" add-label="新增列" @rename="onRenameRow" />
        </div>
        <div>
          <div class="sub">欄</div>
          <ListEditor
            v-model="q.settings.columns"
            :marker="q.type === 'grid_radio' ? 'radio' : 'checkbox'"
            placeholder="欄"
            add-label="新增欄"
            @rename="onRenameColumn"
          />
        </div>
      </div>

      <!-- 文字 -->
      <template v-else-if="TEXT_TYPES.includes(q.type)">
        <div class="fake-input muted">{{ q.type === 'short_text' ? '簡答文字' : '詳答文字' }}</div>
        <div class="validation row small">
          <label class="inline">回應驗證
            <select v-model="validationType" class="small-select">
              <option value="">不驗證</option>
              <option value="number">數字</option>
              <option value="integer">整數</option>
              <option value="length">長度</option>
              <option value="email">Email</option>
              <option value="regex">規則運算式</option>
            </select>
          </label>
          <template v-if="['number', 'integer', 'length'].includes(validationType)">
            <label class="inline">{{ validationType === 'length' ? '最少字數' : '最小值' }}
              <input type="number" class="tiny" :value="q.settings.validation.min ?? ''" @input="q.settings.validation.min = numOrNull($event.target.value)" />
            </label>
            <label class="inline">{{ validationType === 'length' ? '最多字數' : '最大值' }}
              <input type="number" class="tiny" :value="q.settings.validation.max ?? ''" @input="q.settings.validation.max = numOrNull($event.target.value)" />
            </label>
          </template>
          <label v-if="validationType === 'regex'" class="inline grow">規則
            <input v-model="q.settings.validation.pattern" type="text" placeholder="例如 [A-Z]\d{9}" />
          </label>
          <label v-if="validationType" class="inline grow">錯誤訊息
            <input v-model="q.settings.validation.message" type="text" placeholder="（選填，使用預設訊息）" />
          </label>
        </div>
      </template>

      <div v-else-if="!isDisplay" class="fake-input muted">{{ q.type === 'date' ? '年 / 月 / 日' : '時 : 分' }}</div>

      <!-- 帶入選項 -->
      <div v-if="CARRY_TYPES.includes(q.type)" class="panel" data-testid="carry-panel">
        <label class="inline">
          <input
            type="checkbox"
            :checked="!!carryFrom"
            :disabled="!carrySources.length && !carryFrom"
            data-testid="carry-toggle"
            @change="toggleCarry($event.target.checked)"
          />
          <strong>只顯示前面某題選了的{{ carryKind }}</strong>
          <span v-if="!carrySources.length && !carryFrom" class="muted small">（前面沒有單選、多選或下拉選單題）</span>
        </label>
        <div v-if="carryFrom" class="carry small">
          <div class="row">
            <label class="inline">來源題目
              <select :value="carryFrom" aria-label="帶入選項的來源題目" @change="setCarrySource($event.target.value)">
                <option v-if="!carrySource" :value="carryFrom">（來源題目不存在或不在這題之前）</option>
                <option v-for="s in carrySources" :key="s.key" :value="s.key">{{ sourceLabel(s) }}</option>
              </select>
            </label>
            <button type="button" class="btn btn-sm" :disabled="!carrySource" @click="fillFromSource">
              重新帶入來源題目的選項
            </button>
          </div>
          <p class="muted">
            填寫者在來源題目選了哪些選項，這題就只顯示那些{{ carryKind }}；一個都沒選時這題不顯示。{{ carryKind }}文字要與來源題目的選項相同。
          </p>
          <p v-if="!carrySource" class="error-text">找不到來源題目，請重新選擇。</p>
          <p v-else-if="carryMissing.length" class="error-text" data-testid="carry-missing">
            這些{{ carryKind }}不是來源題目的選項，不會顯示：{{ carryMissing.join('、') }}
          </p>
        </div>
      </div>

      <!-- 顯示條件 -->
      <div class="panel">
        <label class="inline">
          <input type="checkbox" :checked="!!q.visible_if" :disabled="!sources.length" @change="toggleCondition($event.target.checked)" />
          <strong>依條件顯示此題</strong>
          <span v-if="!sources.length" class="muted small">（第一題前沒有可引用的題目）</span>
        </label>
        <ConditionEditor v-if="q.visible_if" :group="q.visible_if" :sources="sources" class="cond" />
      </div>

      <!-- 依答案顯示後續題目 -->
      <div v-if="BRANCH_TYPES.includes(q.type)" class="panel">
        <button type="button" class="btn btn-sm" @click="showBranch = !showBranch">
          {{ showBranch ? '▾' : '▸' }} 依答案顯示後續題目
        </button>
        <div v-if="showBranch" class="branch">
          <p class="muted small">
            勾選「選到某{{ isGrid ? '欄' : '選項' }}時才顯示」的題目或區段；全部不勾代表不受此題影響（一律顯示）。
          </p>
          <label v-if="isGrid && gridRows.length" class="inline small branch-row">
            依哪一列的答案
            <select :value="activeRow" class="small-select" aria-label="依哪一列的答案" @change="branchRow = $event.target.value">
              <option v-for="r in gridRows" :key="r" :value="r">{{ r }}</option>
            </select>
          </label>
          <p v-if="!branchTargets.length" class="muted small">此題之後沒有題目或區段。</p>
          <div v-else class="table-wrap">
            <table class="table branch-table">
              <thead>
                <tr>
                  <th>後續題目 / 區段</th>
                  <th v-for="o in branchOptions" :key="o.value">{{ isGrid ? `選「${o.label}」` : o.label }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="t in branchTargets" :key="t.kind + t.item.key">
                  <td>{{ targetLabel(t) }}</td>
                  <template v-if="t.state.editable">
                    <td v-for="o in branchOptions" :key="o.value" class="c">
                      <input
                        type="checkbox"
                        :aria-label="`${branchLabel(o)} 時顯示 ${targetLabel(t)}`"
                        :checked="t.state.values.includes(o.value)"
                        @change="toggleBranch(t, o.value, $event.target.checked)"
                      />
                    </td>
                  </template>
                  <td v-else :colspan="branchOptions.length" class="muted small">已有其他條件，請至該題「依條件顯示」調整</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>


      <div class="row footer">
        <span class="spacer"></span>
        <button type="button" class="btn btn-ghost btn-sm" title="複製此題" @click="emit('duplicate')">⧉ 複製</button>
        <button type="button" class="btn btn-ghost btn-sm danger" title="刪除此題" @click="emit('remove')">🗑 刪除</button>
        <label v-if="!isDisplay" class="inline switch">
          <input v-model="q.required" type="checkbox" /> 必填
        </label>
      </div>
    </div>
  </div>
</template>

<style scoped>
.qe {
  padding: 14px 18px;
  cursor: pointer;
  transition: box-shadow 0.15s;
}
.qe.expanded {
  cursor: default;
  border-left: 5px solid var(--primary);
  box-shadow: 0 4px 12px rgba(16, 24, 40, 0.08);
}
.qe.problem {
  border-color: var(--danger);
}
.summary {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 32px;
}
.summary .title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.num {
  color: var(--muted);
}
.req {
  color: var(--danger);
  margin-left: 2px;
}
.problem-list {
  margin: 6px 0 0;
  padding-left: 26px;
  list-style: none;
  color: var(--danger);
  font-size: 13px;
}
.problem-alert {
  margin: 0;
  padding-left: 30px;
}
.cond-badge {
  background: var(--primary-soft);
  color: var(--primary);
  border-color: var(--primary-border);
}
.handle {
  cursor: grab;
  color: var(--muted);
  letter-spacing: -3px;
  user-select: none;
}
.top {
  flex-wrap: nowrap;
}
.title-input {
  flex: 1;
  font-size: 17px !important;
  font-weight: 600;
  background: var(--surface-2) !important;
}
.type-select {
  width: 190px !important;
  flex-shrink: 0;
}
.desc-textarea {
  font-size: 14px !important;
  resize: vertical;
}
.display-title {
  color: var(--muted);
  font-style: italic;
}
.desc-input {
  font-size: 14px !important;
  min-height: 36px !important;
  resize: vertical;
}
.fake-input {
  border-bottom: 1px dotted var(--border);
  padding: 6px 0;
  max-width: 320px;
  font-size: 14px;
}
.carry {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 8px;
}
.carry p {
  margin: 0;
}
.exclusive {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 8px;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--surface-2);
}
.inline {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}
.inline.grow {
  flex: 1 1 220px;
}
.inline.grow input {
  min-height: 34px;
  padding: 4px 8px;
}
.tiny {
  width: 72px !important;
  min-height: 34px !important;
  padding: 4px 8px !important;
}
.tiny-select,
.small-select {
  width: auto !important;
  min-height: 36px !important;
  padding: 4px 8px !important;
}
.stack-sm {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.sub {
  font-size: 13px;
  font-weight: 600;
  color: var(--muted);
  margin-bottom: 4px;
}
.panel {
  border-top: 1px solid var(--border);
  padding-top: 12px;
}
.q-image-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 8px;
  margin-bottom: 6px;
}
.q-image-item {
  margin: 0;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface);
}
.q-image-item img {
  display: block;
  width: 100%;
  aspect-ratio: 4 / 3;
  object-fit: contain;
  border-radius: 6px;
  background: var(--surface-2);
}
.q-image-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 2px;
  margin-top: 4px;
}
.branch-row {
  margin-bottom: 8px;
}
.cond {
  margin-top: 10px;
  padding: 12px;
  border-radius: 8px;
  background: var(--surface-2);
}
.branch {
  margin-top: 10px;
}
.branch-table td.c,
.branch-table th:not(:first-child) {
  text-align: center;
}
.footer {
  border-top: 1px solid var(--border);
  padding-top: 10px;
}
.danger {
  color: var(--danger);
}
.switch {
  margin-left: 8px;
  padding-left: 12px;
  border-left: 1px solid var(--border);
  font-weight: 600;
}
@media (max-width: 640px) {
  .top {
    flex-wrap: wrap;
  }
  .type-select {
    width: 100% !important;
  }
  .qe {
    padding: 12px;
  }
}
</style>
