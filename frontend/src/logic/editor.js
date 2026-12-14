// 後台問卷編輯器用的純函式（可單元測試）
import { CARRY_SOURCE_TYPES, CARRY_TYPES, CHOICE_TYPES, DISPLAY_TYPES, GRID_TYPES, referencedKeys } from './conditions.js'

export function randomKey(prefix) {
  const rand = Math.random().toString(36).slice(2, 8)
  return `${prefix}_${Date.now().toString(36).slice(-4)}${rand}`
}

export function newQuestion(type = 'radio') {
  const q = {
    key: randomKey('q'),
    type,
    title: '',
    description: '',
    required: false,
    options: [],
    settings: {},
    visible_if: null,
  }
  applyTypeDefaults(q)
  return q
}

export function newSection(index = 0) {
  return { key: randomKey('s'), title: index ? `第 ${index + 1} 頁` : '', description: '', visible_if: null, questions: [] }
}

export function newSurvey() {
  return {
    title: '未命名問卷',
    description: '',
    status: 'draft',
    start_at: null,
    end_at: null,
    require_account: false,
    require_login: false,
    response_policy: 'multiple',
    submit_message: '',
    sections: [{ ...newSection(0), questions: [{ ...newQuestion('radio'), title: '未命名問題' }] }],
  }
}

/** 切換題型時補上該題型需要的預設值，並清掉不適用的設定 */
export function applyTypeDefaults(q) {
  const s = q.settings || {}
  const keep = {}
  if (CHOICE_TYPES.includes(q.type)) {
    if (!q.options || !q.options.length) q.options = ['選項 1']
    if (q.type !== 'dropdown' && s.has_other) keep.has_other = true
    if (EXCLUSIVE_TYPES.includes(q.type) && s.exclusive_options?.length) keep.exclusive_options = [...s.exclusive_options]
    if (q.type === 'checkbox') {
      if (s.min_select) keep.min_select = s.min_select
      if (s.max_select) keep.max_select = s.max_select
    }
  } else {
    q.options = []
  }
  if (q.type === 'linear_scale') {
    keep.min = s.min ?? 1
    keep.max = s.max ?? 5
    keep.min_label = s.min_label ?? ''
    keep.max_label = s.max_label ?? ''
  }
  if (GRID_TYPES.includes(q.type)) {
    keep.rows = s.rows?.length ? s.rows : ['列 1']
    keep.columns = s.columns?.length ? s.columns : ['欄 1']
  }
  if ((q.type === 'short_text' || q.type === 'paragraph') && s.validation) keep.validation = s.validation
  if (CARRY_TYPES.includes(q.type) && s.carry_from) keep.carry_from = s.carry_from
  // 題目圖片適用所有題型（舊格式 image 單張一併轉為 images）
  const images = [...(Array.isArray(s.images) ? s.images : []), ...(s.image && !(s.images || []).includes(s.image) ? [s.image] : [])]
  if (images.length) keep.images = images
  if (DISPLAY_TYPES.includes(q.type)) q.required = false // 段落：純顯示，不可必填
  q.settings = keep
  return q
}

export function allQuestions(survey) {
  return (survey.sections || []).flatMap((s) => s.questions || [])
}

/** 可作為條件來源的題目：位於 target 之前（題目以 key 定位；區段則為該區段之前所有題目） */
export function sourcesBefore(survey, { questionKey, sectionKey }) {
  const out = []
  for (const s of survey.sections || []) {
    if (sectionKey && s.key === sectionKey) return out
    for (const q of s.questions || []) {
      if (questionKey && q.key === questionKey) return out
      if (!DISPLAY_TYPES.includes(q.type)) out.push(q) // 段落沒有答案，不能當條件來源
    }
  }
  return out
}

/** 位於 source 之後、可被它控制顯示的題目與區段 */
export function targetsAfter(survey, sourceKey) {
  const out = []
  let found = false
  for (const s of survey.sections || []) {
    if (found) out.push({ kind: 'section', item: s })
    for (const q of s.questions || []) {
      if (found) out.push({ kind: 'question', item: q })
      if (q.key === sourceKey) found = true
    }
  }
  return out
}

/** 檢查條件是否引用了不存在或位於後面的題目，回傳 { key: [問題描述] } */
export function conditionProblems(survey) {
  const problems = {}
  const seen = new Set()
  const display = new Set()
  const add = (key, msg) => (problems[key] ||= []).push(msg)
  const check = (key, cond) => {
    for (const ref of referencedKeys(cond)) {
      if (!seen.has(ref)) add(key, '條件引用了後面或已刪除的題目，請重新設定')
      else if (display.has(ref)) add(key, '條件引用了「段落」（純顯示，沒有答案），請重新設定')
    }
  }
  for (const s of survey.sections || []) {
    check(s.key, s.visible_if)
    for (const q of s.questions || []) {
      check(q.key, q.visible_if)
      seen.add(q.key)
      if (DISPLAY_TYPES.includes(q.type)) display.add(q.key)
    }
  }
  return problems
}

// ---------------------------------------------------------------- 儲存錯誤定位

const FIELD_LABELS = {
  title: '標題',
  description: '說明',
  key: '識別碼',
  type: '題型',
  options: '選項',
  settings: '設定',
  visible_if: '顯示條件',
  questions: '題目',
}

/**
 * 把後端 422 錯誤對應到區段／題目，讓編輯器在對應位置顯示訊息。
 * 支援兩種格式：
 * - 問卷定義檢查：detail.items = [{ detail, section_index, question_index, section, question }]
 * - 欄位格式檢查（Pydantic）：detail = [{ loc: ['body', 'sections', 0, 'questions', 2, 'title'], msg }]
 * 索引以「送出時的 survey」換算成 key（key 可能重複或空白，索引較可靠）。
 * 回傳 { byKey: { key: [訊息] }, list: [{ message, key, kind: 'question' | 'section' | null, label }] }
 */
export function locateSaveErrors(survey, detail) {
  const byKey = {}
  const list = []
  const sections = survey.sections || []
  const place = (si, qi, fallbackSection, fallbackQuestion) => {
    const section = Number.isInteger(si) ? sections[si] : null
    if (Number.isInteger(qi)) {
      const q = section?.questions?.[qi]
      const key = q?.key || fallbackQuestion || null
      if (!key) return null
      return { key, kind: 'question', label: `第 ${si + 1} 區段第 ${qi + 1} 題` }
    }
    if (section || fallbackSection) {
      return { key: section?.key || fallbackSection, kind: 'section', label: `第 ${(si ?? 0) + 1} 區段` }
    }
    return null
  }
  const add = (message, where, detailText) => {
    list.push({ message, key: where?.key || null, kind: where?.kind || null, label: where?.label || null })
    if (where?.key) (byKey[where.key] ||= []).push(detailText)
  }

  if (Array.isArray(detail?.items)) {
    for (const item of detail.items) {
      const where = place(item.section_index, item.question_index, item.section, item.question)
      add(item.message, where, item.detail || item.message)
    }
  } else if (Array.isArray(detail)) {
    for (const d of detail) {
      const loc = (d.loc || []).filter((x) => x !== 'body')
      let si = null
      let qi = null
      let field = null
      for (let i = 0; i < loc.length; i++) {
        if (loc[i] === 'sections' && Number.isInteger(loc[i + 1])) si = loc[++i]
        else if (loc[i] === 'questions' && Number.isInteger(loc[i + 1])) qi = loc[++i]
        else if (typeof loc[i] === 'string' && field === null) field = loc[i]
      }
      const where = place(si, qi)
      const text = field ? `${FIELD_LABELS[field] || field}：${d.msg}` : d.msg
      add(where ? `${where.label}：${text}` : `${loc.join('.')}: ${d.msg}`, where, text)
    }
  }
  return { byKey, list }
}

// ---------------------------------------------------------------- 依答案顯示（分支）

/** 可使用「依答案顯示後續題目」面板的題型 */
export const BRANCH_TYPES = [...CHOICE_TYPES, 'linear_scale', ...GRID_TYPES]

const rowOf = (r) => (r.row === undefined || r.row === null ? null : String(r.row))

/**
 * 讀取 target 目前是否由 source 的選項控制。
 * 只有「單純條件」（全部規則都是 source eq 某選項，以 OR 串接）才可在分支面板編輯。
 * 方格題需指定 row：規則必須都針對同一列。
 */
export function getBranch(target, sourceKey, row = null) {
  const cond = target.visible_if
  if (!cond || !(cond.conditions || []).length) return { editable: true, values: [] }
  const rules = cond.conditions
  const simple =
    (cond.logic === 'or' || rules.length === 1) &&
    rules.every(
      (r) => !('conditions' in r) && r.question === sourceKey && r.operator === 'eq' && rowOf(r) === (row ?? null),
    )
  if (!simple) return { editable: false, values: [] }
  return { editable: true, values: rules.map((r) => r.value) }
}

/** 設定 target 只在 source（方格題為其中 row 這一列）選到 values 其中之一時顯示；values 為空則移除條件 */
export function setBranch(target, sourceKey, values, row = null) {
  const rule = (v) => (row === null || row === undefined ? { question: sourceKey, operator: 'eq', value: v } : { question: sourceKey, row, operator: 'eq', value: v })
  target.visible_if = values.length ? { logic: 'or', conditions: values.map(rule) } : null
}

/** 找出 source 的分支條件目前用的是哪一列（方格題），找不到則回傳 null */
export function branchRowInUse(survey, sourceKey) {
  for (const t of targetsAfter(survey, sourceKey)) {
    for (const r of t.item.visible_if?.conditions || []) {
      if (!('conditions' in r) && r.question === sourceKey && rowOf(r) !== null) return rowOf(r)
    }
  }
  return null
}

/** 方格列改名時同步更新引用該列的條件 */
export function renameRowInConditions(survey, sourceKey, oldRow, newRow) {
  const walk = (cond) => {
    if (!cond) return
    if ('conditions' in cond) return cond.conditions.forEach(walk)
    if (cond.question === sourceKey && rowOf(cond) === oldRow) cond.row = newRow
  }
  for (const s of survey.sections || []) {
    walk(s.visible_if)
    for (const q of s.questions || []) walk(q.visible_if)
  }
}

/** 選項改名時同步更新引用該選項的條件 */
export function renameOptionInConditions(survey, sourceKey, oldValue, newValue) {
  const walk = (cond) => {
    if (!cond) return
    if ('conditions' in cond) return cond.conditions.forEach(walk)
    if (cond.question !== sourceKey) return
    if (Array.isArray(cond.value)) cond.value = cond.value.map((v) => (v === oldValue ? newValue : v))
    else if (cond.value === oldValue) cond.value = newValue
  }
  for (const s of survey.sections || []) {
    walk(s.visible_if)
    for (const q of s.questions || []) walk(q.visible_if)
  }
}

// ---------------------------------------------------------------- 帶入選項

/** 可當「帶入選項」來源的題目：在這題之前的單選／多選／下拉選單 */
export function carrySourcesBefore(survey, questionKey) {
  return sourcesBefore(survey, { questionKey }).filter((q) => CARRY_SOURCE_TYPES.includes(q.type))
}

/** 從來源題帶入的清單：來源題的選項，去掉互斥選項（例如「以上皆無」） */
export function carrySourceItems(source) {
  const exclusive = new Set(source?.settings?.exclusive_options || [])
  return (source?.options || []).map((o) => String(o).trim()).filter((o) => o && !exclusive.has(o))
}

/** 來源題的選項改名時，帶入它的題目的列／選項與相關條件跟著改名 */
export function renameCarriedItem(survey, sourceKey, oldValue, newValue) {
  if (oldValue === newValue) return
  for (const s of survey.sections || []) {
    for (const q of s.questions || []) {
      if (q.settings?.carry_from !== sourceKey || !CARRY_TYPES.includes(q.type)) continue
      const rename = (list) => list.map((x) => (x === oldValue ? newValue : x))
      if (GRID_TYPES.includes(q.type)) {
        if (!(q.settings.rows || []).includes(oldValue)) continue
        q.settings.rows = rename(q.settings.rows)
        renameRowInConditions(survey, q.key, oldValue, newValue)
      } else {
        if (!(q.options || []).includes(oldValue)) continue
        q.options = rename(q.options)
        renameOptionInConditions(survey, q.key, oldValue, newValue)
        renameExclusiveOption(q, oldValue, newValue)
        const images = q.settings.option_images
        if (images && oldValue in images) {
          const next = { ...images, [newValue]: images[oldValue] }
          delete next[oldValue]
          q.settings.option_images = next
        }
      }
    }
  }
}

// ---------------------------------------------------------------- 時間

/** ISO（UTC）→ <input type="datetime-local"> 的本地時間字串 */
export function isoToLocalInput(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/** datetime-local 字串 → ISO（UTC） */
export function localInputToIso(value) {
  if (!value) return null
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? null : d.toISOString()
}

/** 送出前整理：去除空白選項、修剪文字 */
/** 每題最多幾張題目圖片（與後端 MAX_QUESTION_IMAGES 一致） */
export const MAX_QUESTION_IMAGES = 10

/** 選項可加圖片的題型；圖片存在 settings.option_images = { 選項文字: 圖片識別碼 } */
export const IMAGE_OPTION_TYPES = ['radio', 'checkbox']

/** 移除不支援圖片的題型、已刪除選項的圖片設定 */
export function pruneOptionImages(q) {
  const images = q.settings?.option_images
  if (!images) return
  const kept = {}
  if (IMAGE_OPTION_TYPES.includes(q.type)) {
    for (const [label, id] of Object.entries(images)) {
      const key = String(label).trim()
      if (id && q.options.includes(key)) kept[key] = id
    }
  }
  if (Object.keys(kept).length) q.settings.option_images = kept
  else delete q.settings.option_images
}

/** 可設定「互斥選項」的題型：選了這些選項時，其他選項停用並取消勾選（例如「以上皆無」） */
export const EXCLUSIVE_TYPES = ['radio', 'checkbox']

/** 移除不支援的題型、已刪除選項的互斥設定 */
export function pruneExclusiveOptions(q) {
  const list = q.settings?.exclusive_options
  if (!list) return
  const kept = EXCLUSIVE_TYPES.includes(q.type)
    ? [...new Set(list.map((x) => String(x).trim()))].filter((x) => q.options.includes(x))
    : []
  if (kept.length) q.settings.exclusive_options = kept
  else delete q.settings.exclusive_options
}

/** 選項改名時，互斥設定跟著改名 */
export function renameExclusiveOption(q, oldValue, newValue) {
  const list = q.settings?.exclusive_options
  if (!list || oldValue === newValue) return
  q.settings.exclusive_options = list.map((x) => (x === oldValue ? newValue : x))
}

export function cleanSurveyForSave(survey) {
  const copy = JSON.parse(JSON.stringify(survey))
  for (const s of copy.sections) {
    s.title = (s.title || '').trim()
    for (const q of s.questions) {
      q.title = (q.title || '').trim()
      q.options = (q.options || []).map((o) => String(o).trim()).filter(Boolean)
      pruneOptionImages(q)
      pruneExclusiveOptions(q)
      if (q.settings?.rows) q.settings.rows = q.settings.rows.map((o) => String(o).trim()).filter(Boolean)
      if (q.settings?.columns) q.settings.columns = q.settings.columns.map((o) => String(o).trim()).filter(Boolean)
    }
  }
  delete copy.id
  delete copy.created_at
  delete copy.updated_at
  delete copy.response_count
  return copy
}

// 多行說明欄的列數：跟著內容的行數長高（至少 min 列、最多 max 列，超過就捲動）
export function textRows(text, min = 1, max = 10) {
  const lines = String(text ?? '').split(/\r?\n/).length
  return Math.min(max, Math.max(min, lines))
}

// 開頭的項目符號或編號：「- 」「* 」「• 」「· 」「1. 」「1) 」「(1) 」「1、」「A. 」「a) 」
const LIST_MARKER = /^(?:[-*•·●○▪]\s+|[（(]?(?:\d{1,3}|[A-Za-z])[.)）]\s+|[（(](?:\d{1,3}|[A-Za-z])[)）]\s*|\d{1,3}、\s*)/

// 快速新增：把貼上的文字拆成選項（一行一個），去掉空行、前後空白與重複
export function parseBulkOptions(text, { stripMarkers = true } = {}) {
  const out = []
  const seen = new Set()
  for (const raw of String(text ?? '').split(/\r?\n/)) {
    let line = raw.trim()
    if (stripMarkers) line = line.replace(LIST_MARKER, '').trim()
    if (!line || seen.has(line)) continue
    seen.add(line)
    out.push(line)
  }
  return out
}

// 目前清單是否只有預設文字（例如「選項 1」「選項 2」），這時快速新增預設取代
export function onlyPlaceholders(list, placeholder) {
  const re = new RegExp(`^${placeholder.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} \\d+$`)
  return list.every((x) => re.test(String(x).trim()))
}

// 合併快速新增的選項：replace 時取代整份清單，否則接在後面並略過已存在的
export function mergeBulkOptions(current, added, replace = false) {
  if (replace) return { list: [...added], added: added.length, skipped: 0 }
  const existing = new Set(current.map((x) => String(x).trim()))
  const fresh = added.filter((x) => !existing.has(x))
  return { list: [...current, ...fresh], added: fresh.length, skipped: added.length - fresh.length }
}
