// 條件邏輯 / 答案驗證 —— 與 backend/app/logic.py 語意一致。
// 兩邊共用 shared/logic-cases.json 測試案例，修改語意時兩邊都要改。

export const OTHER_VALUE = '__other__'

export const QUESTION_TYPES = [
  { value: 'short_text', label: '簡答' },
  { value: 'paragraph', label: '詳答' },
  { value: 'radio', label: '選擇題（單選）' },
  { value: 'checkbox', label: '核取方塊（多選）' },
  { value: 'dropdown', label: '下拉式選單' },
  { value: 'linear_scale', label: '線性刻度' },
  { value: 'grid_radio', label: '單選方格' },
  { value: 'grid_checkbox', label: '核取方塊格' },
  { value: 'date', label: '日期' },
  { value: 'time', label: '時間' },
  { value: 'statement', label: '段落' },
]
// 純顯示題型（段落）：只顯示標題、說明與圖片，沒有答案、不可必填、不能當條件來源
export const DISPLAY_TYPES = ['statement']
export const CHOICE_TYPES = ['radio', 'checkbox', 'dropdown']
export const TEXT_TYPES = ['short_text', 'paragraph']
export const GRID_TYPES = ['grid_radio', 'grid_checkbox']

export const OPERATORS = [
  { value: 'eq', label: '等於', needsValue: true },
  { value: 'neq', label: '不等於', needsValue: true },
  { value: 'contains', label: '包含', needsValue: true },
  { value: 'not_contains', label: '不包含', needsValue: true },
  { value: 'in', label: '是其中之一', needsValue: true, multi: true },
  { value: 'gt', label: '大於', needsValue: true },
  { value: 'gte', label: '大於等於', needsValue: true },
  { value: 'lt', label: '小於', needsValue: true },
  { value: 'lte', label: '小於等於', needsValue: true },
  { value: 'answered', label: '已作答', needsValue: false },
  { value: 'not_answered', label: '未作答', needsValue: false },
]

export function isEmpty(value) {
  if (value === null || value === undefined) return true
  if (typeof value === 'string') return value.trim() === ''
  if (Array.isArray(value)) return value.length === 0
  if (typeof value === 'object') return Object.keys(value).length === 0
  return false
}

function toStr(v) {
  if (typeof v === 'boolean') return v ? 'true' : 'false'
  return String(v)
}

function toNum(v) {
  if (v === null || v === undefined || typeof v === 'boolean') return null
  if (typeof v === 'string' && v.trim() === '') return null
  const n = Number(v)
  return Number.isNaN(n) ? null : n
}

export function evalRule(rule, answers) {
  const op = rule.operator
  let value = answers[rule.question]
  const target = rule.value
  // 方格題可指定列：改以該列的答案比較
  if (rule.row !== undefined && rule.row !== null) {
    value = value && typeof value === 'object' && !Array.isArray(value) ? value[String(rule.row)] : undefined
  }

  if (op === 'answered') return !isEmpty(value)
  if (op === 'not_answered') return isEmpty(value)
  if (isEmpty(value)) return false

  if (['eq', 'neq', 'contains', 'not_contains'].includes(op)) {
    let hit
    if (Array.isArray(value)) hit = value.map(toStr).includes(toStr(target))
    else if ((op === 'contains' || op === 'not_contains') && typeof value === 'string')
      hit = value.includes(toStr(target))
    else hit = toStr(value) === toStr(target)
    return op === 'eq' || op === 'contains' ? hit : !hit
  }
  if (op === 'in') {
    const targets = (Array.isArray(target) ? target : [target]).map(toStr)
    const values = Array.isArray(value) ? value : [value]
    return values.some((v) => targets.includes(toStr(v)))
  }
  if (['gt', 'gte', 'lt', 'lte'].includes(op)) {
    const a = toNum(value)
    const b = toNum(target)
    if (a === null || b === null) return false
    return { gt: a > b, gte: a >= b, lt: a < b, lte: a <= b }[op]
  }
  return false
}

export function evalCondition(cond, answers) {
  if (!cond) return true
  if ('conditions' in cond) {
    const items = cond.conditions || []
    if (!items.length) return true
    return cond.logic === 'or'
      ? items.some((c) => evalCondition(c, answers))
      : items.every((c) => evalCondition(c, answers))
  }
  return evalRule(cond, answers)
}

/** 回傳 { sections: [key], questions: [key], answers: 有效答案 } */
export function computeVisibility(definition, answers) {
  const effective = {}
  const sections = []
  const questions = []
  const carried = {}
  for (const section of definition.sections || []) {
    const secVisible = evalCondition(section.visible_if, effective)
    if (secVisible) sections.push(section.key)
    for (const q of section.questions || []) {
      if (!secVisible || !evalCondition(q.visible_if, effective)) continue
      let value = answers[q.key]
      const from = q.settings?.carry_from
      if (from && CARRY_TYPES.includes(q.type)) {
        // 帶入選項：只留下來源題選了的列／選項；一個都沒有就整題不顯示
        const items = carriedItems(q, effective[from])
        if (!items.length) continue
        carried[q.key] = items
        value = filterCarriedAnswer(q, items, value)
      }
      questions.push(q.key)
      if (!DISPLAY_TYPES.includes(q.type) && !isEmpty(value)) effective[q.key] = value
    }
  }
  return { sections, questions, answers: effective, carried }
}

/** 可設定「帶入選項」（settings.carry_from）的題型：選擇題篩選選項、方格題篩選列 */
export const CARRY_TYPES = ['radio', 'checkbox', 'dropdown', 'grid_radio', 'grid_checkbox']
/** 可當「帶入選項」來源的題型 */
export const CARRY_SOURCE_TYPES = ['radio', 'checkbox', 'dropdown']

/** 這題受篩選的清單：方格題是列，選擇題是選項 */
export function carryList(q) {
  return GRID_TYPES.includes(q.type) ? q.settings?.rows || [] : q.options || []
}

/** 依來源題的答案，回傳這題要顯示的列／選項（保持這題原本的順序） */
export function carriedItems(q, sourceValue) {
  const picked = new Set((Array.isArray(sourceValue) ? sourceValue : [sourceValue]).filter((v) => typeof v === 'string'))
  return carryList(q).filter((x) => picked.has(x))
}

/** 去掉答案中已不顯示的列／選項（來源題改選後留下的舊答案） */
export function filterCarriedAnswer(q, items, value) {
  if (value === undefined || value === null) return value
  const keep = new Set(items)
  if (GRID_TYPES.includes(q.type)) {
    if (typeof value !== 'object' || Array.isArray(value)) return value
    return Object.fromEntries(Object.entries(value).filter(([row]) => keep.has(row)))
  }
  if (Array.isArray(value)) return value.filter((v) => v === OTHER_VALUE || keep.has(v))
  return value === OTHER_VALUE || keep.has(value) ? value : undefined
}

/** 套用帶入選項後實際顯示的題目（只換掉列／選項，其餘設定不變） */
export function carriedQuestion(q, items) {
  if (!items) return q
  if (GRID_TYPES.includes(q.type)) return { ...q, settings: { ...q.settings, rows: items } }
  return { ...q, options: items }
}

/** 收集條件中引用到的題目 key（後台用） */
export function referencedKeys(cond, out = new Set()) {
  if (!cond) return out
  if ('conditions' in cond) (cond.conditions || []).forEach((c) => referencedKeys(c, out))
  else if (cond.question) out.add(cond.question)
  return out
}
