// 答案驗證 —— 與 backend/app/logic.py 的 validate_answer / validate_submission 一致。
// 前端驗證只為了即時提示，後端仍會做最終驗證。
// 錯誤以 { key, params }（對應 i18n 的 validation.*）或 { text }（後台自訂訊息）表示，由畫面層翻譯。
import { carriedQuestion, computeVisibility, DISPLAY_TYPES, GRID_TYPES, isEmpty, OTHER_VALUE, TEXT_TYPES } from './conditions.js'

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/
const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/
const NUMBER_RE = /^[-+]?(\d+(\.\d*)?|\.\d+)$/
const INTEGER_RE = /^[-+]?\d+$/

const fmt = (n) => String(Number(n))
const err = (key, params) => (params ? { key, params } : { key })
const customOr = (custom, key, params) => (custom ? { text: custom } : err(key, params))

function validateText(value, rule) {
  if (!rule || !rule.type) return null
  const custom = rule.message || null
  const lo = rule.min ?? null
  const hi = rule.max ?? null
  if (rule.type === 'number' || rule.type === 'integer') {
    const text = value.trim()
    const re = rule.type === 'integer' ? INTEGER_RE : NUMBER_RE
    if (!re.test(text)) return customOr(custom, rule.type === 'integer' ? 'integer' : 'number')
    const num = Number(text)
    if (lo !== null && num < lo) return customOr(custom, 'min', { n: fmt(lo) })
    if (hi !== null && num > hi) return customOr(custom, 'max', { n: fmt(hi) })
  } else if (rule.type === 'length') {
    const n = [...value].length
    if (lo !== null && n < lo) return customOr(custom, 'minLength', { n: fmt(lo) })
    if (hi !== null && n > hi) return customOr(custom, 'maxLength', { n: fmt(hi) })
  } else if (rule.type === 'email') {
    if (!EMAIL_RE.test(value.trim())) return customOr(custom, 'email')
  } else if (rule.type === 'regex') {
    let re
    try {
      re = new RegExp(`^(?:${rule.pattern || ''})$`)
    } catch {
      return null
    }
    if (!re.test(value)) return customOr(custom, 'pattern')
  }
  return null
}

function validDate(value) {
  if (typeof value !== 'string' || !DATE_RE.test(value)) return false
  const [y, m, d] = value.split('-').map(Number)
  const dt = new Date(Date.UTC(y, m - 1, d))
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === m - 1 && dt.getUTCDate() === d
}

/** 驗證單題（已確定非空），回傳錯誤（{ key, params } / { text }）或 null */
export function validateAnswer(question, value, otherText) {
  const type = question.type
  const options = (question.options || []).map(String)
  const settings = question.settings || {}
  const allowOther = !!settings.has_other && (type === 'radio' || type === 'checkbox')
  const checkOther = () =>
    typeof otherText !== 'string' || otherText.trim() === '' ? err('other') : null

  if (TEXT_TYPES.includes(type)) {
    if (typeof value !== 'string') return err('format')
    if (value.length > 10000) return err('tooLong')
    return validateText(value, settings.validation)
  }
  if (type === 'radio' || type === 'dropdown') {
    if (typeof value !== 'string') return err('format')
    if (value === OTHER_VALUE && allowOther) return checkOther()
    if (!options.includes(value)) return err('option')
    return null
  }
  if (type === 'checkbox') {
    if (!Array.isArray(value) || !value.every((v) => typeof v === 'string')) return err('format')
    if (new Set(value).size !== value.length) return err('duplicate')
    for (const v of value) {
      if (v === OTHER_VALUE && allowOther) {
        const otherErr = checkOther()
        if (otherErr) return otherErr
      } else if (!options.includes(v)) return err('option')
    }
    // 互斥選項（例如「以上皆無」）只能單獨選，選了就不受「至少選幾項」限制
    const exclusive = Array.isArray(settings.exclusive_options) ? settings.exclusive_options : []
    const picked = value.find((v) => exclusive.includes(v))
    if (picked !== undefined) return value.length > 1 ? err('exclusive', { opt: picked }) : null
    if (settings.min_select && value.length < settings.min_select) return err('minSelect', { n: settings.min_select })
    if (settings.max_select && value.length > settings.max_select) return err('maxSelect', { n: settings.max_select })
    return null
  }
  if (type === 'linear_scale') {
    if (!Number.isInteger(value)) return err('format')
    const lo = Number(settings.min ?? 1)
    const hi = Number(settings.max ?? 5)
    if (value < lo || value > hi) return err('scale', { min: lo, max: hi })
    return null
  }
  if (GRID_TYPES.includes(type)) {
    const rows = (settings.rows || []).map(String)
    const cols = (settings.columns || []).map(String)
    if (typeof value !== 'object' || value === null || Array.isArray(value)) return err('format')
    for (const [row, sel] of Object.entries(value)) {
      if (!rows.includes(row)) return err('format')
      const picked = type === 'grid_checkbox' ? sel : [sel]
      if (!Array.isArray(picked) || picked.some((c) => !cols.includes(c))) return err('option')
    }
    if (question.required && rows.some((r) => isEmpty(value[r]))) return err('gridRows')
    return null
  }
  if (type === 'date') return validDate(value) ? null : err('date')
  if (type === 'time') return typeof value === 'string' && TIME_RE.test(value) ? null : err('time')
  return err('unknownType')
}

function normalize(question, value) {
  if (GRID_TYPES.includes(question.type) && value && typeof value === 'object' && !Array.isArray(value)) {
    return Object.fromEntries(Object.entries(value).filter(([, v]) => !isEmpty(v)))
  }
  return value
}

/** 單題錯誤（含必填） */
export function questionError(question, value, otherText) {
  if (DISPLAY_TYPES.includes(question.type)) return null // 段落：純顯示
  const v = normalize(question, value)
  if (isEmpty(v)) return question.required ? err('required') : null
  return validateAnswer(question, v, otherText)
}

/** 整份驗證：回傳 { answers, others, errors }，只保留可見題目 */
export function validateSubmission(definition, answers = {}, others = {}) {
  const questions = {}
  for (const s of definition.sections || []) for (const q of s.questions || []) questions[q.key] = q
  const cleaned = {}
  for (const [k, v] of Object.entries(answers || {})) if (questions[k]) cleaned[k] = normalize(questions[k], v)
  const visible = computeVisibility(definition, cleaned)

  const outAnswers = {}
  const outOthers = {}
  const errors = {}
  for (const key of visible.questions) {
    // 帶入選項的題目只驗證實際顯示的列／選項；答案已去掉不顯示的部分
    const q = carriedQuestion(questions[key], visible.carried[key])
    if (DISPLAY_TYPES.includes(q.type)) continue // 段落：沒有答案也不檢查必填
    const value = visible.answers[key]
    if (isEmpty(value)) {
      if (q.required) errors[key] = err('required')
      continue
    }
    const problem = validateAnswer(q, value, others[key])
    if (problem) {
      errors[key] = problem
      continue
    }
    outAnswers[key] = value
    const usesOther = value === OTHER_VALUE || (Array.isArray(value) && value.includes(OTHER_VALUE))
    if (usesOther) outOthers[key] = String(others[key] ?? '').trim()
  }
  return { answers: outAnswers, others: outOthers, errors }
}
