<script setup>
// 可拖拉排序的字串清單（選項、方格列/欄）
import { computed, nextTick, ref, useId } from 'vue'
import draggable from 'vuedraggable'
import { imageUrl } from '../../api.js'
import { mergeBulkOptions, onlyPlaceholders, parseBulkOptions } from '../../logic/editor.js'

const props = defineProps({
  modelValue: { type: Array, required: true },
  marker: { type: String, default: 'radio' }, // radio | checkbox | number | none
  placeholder: { type: String, default: '選項' },
  addLabel: { type: String, default: '新增選項' },
  // 選項圖片 { 選項文字: 圖片識別碼 }；為 null 時不顯示圖片功能
  images: { type: Object, default: null },
  uploading: { type: String, default: null }, // 正在上傳圖片的選項文字
})
const emit = defineEmits(['update:modelValue', 'rename', 'pick-image', 'clear-image'])
const root = ref(null)

// vuedraggable 需要物件陣列才有穩定 key
let seq = 0
const items = computed({
  get: () => props.modelValue.map((text, i) => ({ id: `${i}:${text}:${seq}`, text })),
  set: (list) => emit('update:modelValue', list.map((x) => x.text)),
})

const duplicates = computed(() => {
  const seen = new Set()
  const dup = new Set()
  for (const v of props.modelValue) {
    const t = String(v).trim()
    if (seen.has(t)) dup.add(t)
    seen.add(t)
  }
  return dup
})

function setAt(i, value) {
  const next = [...props.modelValue]
  const old = next[i]
  next[i] = value
  emit('update:modelValue', next)
  emit('rename', old, value)
}

async function add() {
  emit('update:modelValue', [...props.modelValue, `${props.placeholder} ${props.modelValue.length + 1}`])
  seq++
  await nextTick()
  const inputs = root.value?.querySelectorAll('input.list-input')
  inputs?.[inputs.length - 1]?.select()
}

function removeAt(i) {
  const next = [...props.modelValue]
  next.splice(i, 1)
  seq++
  emit('update:modelValue', next)
}

function onEnter(i) {
  if (i === props.modelValue.length - 1) add()
}

// ---- 快速新增：貼上多行文字，一行一個
const bulkId = useId()
const bulkDialog = ref(null)
const bulkText = ref('')
const bulkStrip = ref(true)
const bulkReplace = ref(false)
const bulkParsed = computed(() => parseBulkOptions(bulkText.value, { stripMarkers: bulkStrip.value }))
const bulkResult = computed(() => mergeBulkOptions(props.modelValue, bulkParsed.value, bulkReplace.value))

function openBulk() {
  bulkText.value = ''
  bulkStrip.value = true
  // 還只有預設的「選項 1」時，直接取代比較符合預期
  bulkReplace.value = onlyPlaceholders(props.modelValue, props.placeholder)
  bulkDialog.value?.showModal()
}

function closeBulk() {
  bulkDialog.value?.close()
}

function applyBulk() {
  if (!bulkParsed.value.length) return
  const { list } = bulkResult.value
  seq++
  emit('update:modelValue', list)
  closeBulk()
}
</script>

<template>
  <div ref="root" class="list-editor">
    <draggable v-model="items" item-key="id" handle=".handle" :animation="150">
      <template #item="{ element, index }">
        <div class="list-row">
          <span class="handle" title="拖拉排序" aria-hidden="true">⋮⋮</span>
          <span v-if="marker === 'radio'" class="mark round"></span>
          <span v-else-if="marker === 'checkbox'" class="mark square"></span>
          <span v-else-if="marker === 'number'" class="mark-num">{{ index + 1 }}.</span>
          <input
            class="list-input"
            :class="{ dup: duplicates.has(String(element.text).trim()) }"
            type="text"
            :value="element.text"
            :aria-label="`${placeholder} ${index + 1}`"
            @change="setAt(index, $event.target.value)"
            @keydown.enter.prevent="setAt(index, $event.target.value); onEnter(index)"
          />
          <template v-if="images">
            <span v-if="uploading === element.text" class="img-status muted small">上傳中…</span>
            <span v-else-if="images[element.text]" class="img-thumb">
              <img
                :src="imageUrl(images[element.text])"
                :alt="element.text"
                title="更換圖片"
                data-testid="option-image"
                @click="emit('pick-image', element.text)"
              />
              <button type="button" class="img-clear" title="移除圖片" @click="emit('clear-image', element.text)">✕</button>
            </span>
            <button
              v-else
              type="button"
              class="btn btn-ghost btn-icon"
              title="加入圖片"
              :aria-label="`為第 ${index + 1} 個選項加入圖片`"
              data-testid="add-option-image"
              @click="emit('pick-image', element.text)"
            >🖼</button>
          </template>
          <button type="button" class="btn btn-ghost btn-icon" title="移除" :disabled="modelValue.length <= 1" @click="removeAt(index)">✕</button>
        </div>
      </template>
    </draggable>
    <p v-if="duplicates.size" class="error-text">有重複的{{ placeholder }}</p>
    <div class="add-row">
      <button type="button" class="btn btn-sm btn-ghost add" @click="add">＋ {{ addLabel }}</button>
      <button type="button" class="btn btn-sm btn-ghost add" @click="openBulk">☰ 快速新增</button>
    </div>
    <slot />

    <dialog ref="bulkDialog" class="bulk-dialog" :aria-labelledby="bulkId" @click.self="closeBulk">
      <form method="dialog" class="bulk-body" @submit.prevent="applyBulk">
        <h3 :id="bulkId" class="bulk-title">快速新增{{ placeholder }}</h3>
        <p class="muted small">貼上所有{{ placeholder }}，一行一個；空行與重複的會自動略過。</p>
        <textarea
          v-model="bulkText"
          rows="10"
          :placeholder="`例如：\n非常同意\n同意\n普通`"
          :aria-label="`${placeholder}（一行一個）`"
          data-testid="bulk-text"
        />
        <label class="bulk-check">
          <input v-model="bulkStrip" type="checkbox" />
          去掉開頭的編號或項目符號（例如「1.」「A)」「-」「•」）
        </label>
        <label class="bulk-check">
          <input v-model="bulkReplace" type="checkbox" />
          取代目前的{{ placeholder }}（{{ modelValue.length }} 個）
        </label>
        <p v-if="bulkReplace && !onlyPlaceholders(modelValue, placeholder)" class="small warn">
          取代後，引用舊{{ placeholder }}的條件或圖片要重新設定。
        </p>
        <p class="small" data-testid="bulk-summary">
          <template v-if="!bulkParsed.length">尚未輸入{{ placeholder }}</template>
          <template v-else-if="bulkReplace">將以 {{ bulkResult.added }} 個{{ placeholder }}取代目前的清單</template>
          <template v-else>
            將新增 {{ bulkResult.added }} 個{{ placeholder }}<template v-if="bulkResult.skipped">，略過 {{ bulkResult.skipped }} 個已存在的</template>
          </template>
        </p>
        <div class="bulk-actions">
          <button type="button" class="btn" @click="closeBulk">取消</button>
          <button type="submit" class="btn btn-primary" :disabled="!bulkResult.added">
            {{ bulkReplace ? '取代' : '新增' }}
          </button>
        </div>
      </form>
    </dialog>
  </div>
</template>

<style scoped>
.list-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 2px 0;
}
.handle {
  cursor: grab;
  color: var(--muted);
  letter-spacing: -3px;
  padding: 0 4px;
  user-select: none;
}
.mark {
  width: 16px;
  height: 16px;
  border: 2px solid #b6bac8;
  flex-shrink: 0;
}
.mark.round {
  border-radius: 50%;
}
.mark.square {
  border-radius: 3px;
}
.mark-num {
  color: var(--muted);
  min-width: 20px;
}
.list-input {
  min-height: 36px !important;
  padding: 4px 8px !important;
  border-color: transparent !important;
  border-bottom: 1px solid var(--border) !important;
  border-radius: 0 !important;
}
.list-input:focus {
  border-bottom-color: var(--primary) !important;
  box-shadow: none !important;
}
.list-input.dup {
  border-bottom-color: var(--danger) !important;
}
.img-thumb {
  position: relative;
  flex-shrink: 0;
}
.img-thumb img {
  display: block;
  width: 56px;
  height: 42px;
  object-fit: cover;
  border-radius: 6px;
  border: 1px solid var(--border);
  cursor: pointer;
  background: var(--surface-2);
}
.img-clear {
  position: absolute;
  top: -7px;
  right: -7px;
  width: 20px;
  height: 20px;
  padding: 0;
  border-radius: 50%;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--muted);
  font-size: 11px;
  line-height: 1;
  cursor: pointer;
}
.img-clear:hover {
  color: var(--danger);
}
.img-status {
  flex-shrink: 0;
  min-width: 56px;
}
.add {
  color: var(--primary);
}
.add-row {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-left: 22px;
}
.bulk-dialog {
  width: min(520px, calc(100vw - 32px));
  max-height: calc(100vh - 32px);
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--surface);
  color: inherit;
  box-shadow: 0 12px 40px rgba(16, 24, 40, 0.2);
}
.bulk-dialog::backdrop {
  background: rgba(16, 24, 40, 0.45);
}
.bulk-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 20px;
}
.bulk-title {
  margin: 0;
  font-size: 18px;
}
.bulk-body p {
  margin: 0;
}
.bulk-check {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 14px;
  cursor: pointer;
}
.bulk-check input {
  width: auto;
  min-height: 0;
  margin-top: 3px;
}
.warn {
  color: var(--danger);
}
.bulk-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
