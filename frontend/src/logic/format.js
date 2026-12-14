import { isEmpty, OTHER_VALUE } from './conditions.js'

/** 將答案轉為可讀文字（後台回覆檢視用，與後端匯出格式一致） */
export function formatAnswer(question, value, otherText) {
  if (isEmpty(value)) return ''
  const label = (v) => (v === OTHER_VALUE ? `其他：${otherText || ''}` : String(v))
  if (Array.isArray(value)) return value.map(label).join(', ')
  if (typeof value === 'object') {
    const rows = question?.settings?.rows || Object.keys(value)
    return rows
      .filter((r) => !isEmpty(value[r]))
      .map((r) => `${r}: ${Array.isArray(value[r]) ? value[r].join(', ') : value[r]}`)
      .join('; ')
  }
  return label(value)
}
