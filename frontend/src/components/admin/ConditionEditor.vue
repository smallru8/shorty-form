<script setup>
// 條件群組編輯器（遞迴）。直接修改傳入的 group 物件。
import { computed } from 'vue'
import { OPERATORS, OTHER_VALUE } from '../../logic/conditions.js'

defineOptions({ name: 'ConditionEditor' })

const props = defineProps({
  group: { type: Object, required: true },
  sources: { type: Array, required: true },
  depth: { type: Number, default: 0 },
})
const emit = defineEmits(['remove'])

const OPS_BY_TYPE = {
  choice: ['eq', 'neq', 'in', 'answered', 'not_answered'],
  linear_scale: ['eq', 'neq', 'gt', 'gte', 'lt', 'lte', 'in', 'answered', 'not_answered'],
  text: ['eq', 'neq', 'contains', 'not_contains', 'gt', 'gte', 'lt', 'lte', 'answered', 'not_answered'],
  other: ['eq', 'neq', 'answered', 'not_answered'],
  grid: ['answered', 'not_answered'], // 未指定列：整題是否作答
  grid_row: ['eq', 'neq', 'in', 'answered', 'not_answered'], // 指定列：該列選了哪一欄
}

const sourceMap = computed(() => Object.fromEntries(props.sources.map((q) => [q.key, q])))

function kindOf(q) {
  if (!q) return 'other'
  if (['radio', 'checkbox', 'dropdown'].includes(q.type)) return 'choice'
  if (q.type === 'linear_scale') return 'linear_scale'
  if (q.type === 'short_text' || q.type === 'paragraph') return 'text'
  if (q.type === 'grid_radio' || q.type === 'grid_checkbox') return 'grid'
  return 'other'
}

function hasRow(rule) {
  return rule.row !== undefined && rule.row !== null
}

function operatorsFor(rule) {
  const kind = kindOf(sourceMap.value[rule.question])
  const allowed = OPS_BY_TYPE[kind === 'grid' && hasRow(rule) ? 'grid_row' : kind]
  return OPERATORS.filter((o) => allowed.includes(o.value))
}

function gridRows(rule) {
  const q = sourceMap.value[rule.question]
  return kindOf(q) === 'grid' ? q.settings?.rows || [] : null
}

function onRowChange(rule, value) {
  if (value === '') delete rule.row
  else rule.row = value
  resetValue(rule)
}

function valueChoices(rule) {
  const q = sourceMap.value[rule.question]
  if (!q) return null
  if (kindOf(q) === 'choice') {
    const opts = (q.options || []).map((o) => ({ value: o, label: o }))
    if (q.settings?.has_other && q.type !== 'dropdown') opts.push({ value: OTHER_VALUE, label: '其他' })
    return opts
  }
  if (kindOf(q) === 'grid') {
    return hasRow(rule) ? (q.settings?.columns || []).map((c) => ({ value: c, label: c })) : null
  }
  if (q.type === 'linear_scale') {
    const out = []
    for (let i = Number(q.settings?.min ?? 1); i <= Number(q.settings?.max ?? 5); i++) out.push({ value: i, label: String(i) })
    return out
  }
  return null
}

function needsValue(rule) {
  return OPERATORS.find((o) => o.value === rule.operator)?.needsValue
}

function isGroup(item) {
  return 'conditions' in item
}

function defaultRule() {
  const q = props.sources[props.sources.length - 1]
  const rule = { question: q?.key || '', operator: 'eq', value: null }
  const rows = gridRows(rule)
  if (rows?.length) rule.row = rows[0]
  resetValue(rule)
  return rule
}

function resetValue(rule) {
  const allowed = operatorsFor(rule).map((o) => o.value)
  if (!allowed.includes(rule.operator)) rule.operator = allowed[0]
  const choices = valueChoices(rule)
  if (rule.operator === 'in') rule.value = []
  else if (!needsValue(rule)) rule.value = null
  else rule.value = choices ? choices[0]?.value ?? null : ''
}

function onSourceChange(rule) {
  rule.operator = 'eq'
  // 方格題預設指定第一列，直接可設定「該列選了哪一欄」
  const rows = gridRows(rule)
  if (rows?.length) rule.row = rows[0]
  else delete rule.row
  resetValue(rule)
}

function toggleIn(rule, value, checked) {
  const set = new Set(Array.isArray(rule.value) ? rule.value : [])
  if (checked) set.add(value)
  else set.delete(value)
  rule.value = [...set]
}

function addRule() {
  props.group.conditions.push(defaultRule())
}
function addGroup() {
  props.group.conditions.push({ logic: props.group.logic === 'and' ? 'or' : 'and', conditions: [defaultRule()] })
}
function removeAt(i) {
  props.group.conditions.splice(i, 1)
  if (!props.group.conditions.length && props.depth > 0) emit('remove')
}
</script>

<template>
  <div class="cond-group" :class="{ nested: depth > 0 }">
    <div class="row group-head">
      <select v-model="group.logic" class="logic" aria-label="條件組合方式">
        <option value="and">符合以下「全部」條件</option>
        <option value="or">符合以下「任一」條件</option>
      </select>
      <button v-if="depth > 0" type="button" class="btn btn-ghost btn-icon" title="移除群組" @click="emit('remove')">✕</button>
    </div>

    <div v-for="(item, i) in group.conditions" :key="i" class="cond-item">
      <ConditionEditor
        v-if="isGroup(item)"
        :group="item"
        :sources="sources"
        :depth="depth + 1"
        @remove="removeAt(i)"
      />
      <div v-else class="rule">
        <select v-model="item.question" class="src" aria-label="來源題目" @change="onSourceChange(item)">
          <option v-if="!sourceMap[item.question]" :value="item.question" disabled>（題目已不存在）</option>
          <option v-for="(q, qi) in sources" :key="q.key" :value="q.key">
            {{ qi + 1 }}. {{ q.title || '（未命名）' }}
          </option>
        </select>
        <select
          v-if="gridRows(item)"
          :value="hasRow(item) ? item.row : ''"
          class="row-sel"
          aria-label="列"
          @change="onRowChange(item, $event.target.value)"
        >
          <option value="">（整題）</option>
          <option v-if="hasRow(item) && !gridRows(item).includes(item.row)" :value="item.row" disabled>（列已不存在）</option>
          <option v-for="r in gridRows(item)" :key="r" :value="r">列：{{ r }}</option>
        </select>
        <select v-model="item.operator" class="op" aria-label="運算子" @change="resetValue(item)">
          <option v-for="o in operatorsFor(item)" :key="o.value" :value="o.value">{{ o.label }}</option>
        </select>

        <template v-if="needsValue(item)">
          <div v-if="item.operator === 'in' && valueChoices(item)" class="in-values">
            <label v-for="c in valueChoices(item)" :key="c.value" class="in-choice">
              <input
                type="checkbox"
                :checked="(item.value || []).includes(c.value)"
                @change="toggleIn(item, c.value, $event.target.checked)"
              />
              {{ c.label }}
            </label>
          </div>
          <select v-else-if="valueChoices(item)" v-model="item.value" class="val" aria-label="值">
            <option v-for="c in valueChoices(item)" :key="c.value" :value="c.value">{{ c.label }}</option>
          </select>
          <input v-else v-model="item.value" type="text" class="val" placeholder="值" aria-label="值" />
        </template>

        <button type="button" class="btn btn-ghost btn-icon" title="移除條件" @click="removeAt(i)">✕</button>
      </div>
    </div>

    <div class="row">
      <button type="button" class="btn btn-sm" :disabled="!sources.length" @click="addRule">＋ 條件</button>
      <button v-if="depth < 2" type="button" class="btn btn-sm" :disabled="!sources.length" @click="addGroup">＋ 條件群組</button>
    </div>
  </div>
</template>

<style scoped>
.cond-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.cond-group.nested {
  padding: 10px;
  border: 1px dashed var(--border);
  border-radius: 8px;
  background: var(--surface);
}
.group-head .logic {
  width: auto;
  min-height: 36px;
  padding: 4px 8px;
}
.rule {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}
.rule select,
.rule input {
  min-height: 36px;
  padding: 4px 8px;
  width: auto;
}
.rule .src {
  flex: 2 1 200px;
  min-width: 0;
}
.rule .op {
  flex: 0 1 120px;
}
.rule .row-sel {
  flex: 1 1 120px;
  min-width: 0;
}
.rule .val {
  flex: 1 1 140px;
  min-width: 0;
}
.in-values {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  flex: 1 1 200px;
}
.in-choice {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 14px;
}
.in-choice input {
  width: 16px;
  height: 16px;
}
</style>
