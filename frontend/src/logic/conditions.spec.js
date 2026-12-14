// 跑前後端共用的 shared/logic-cases.json，確保 JS 與 Python 語意一致
import { describe, expect, it } from 'vitest'
import cases from '@shared/logic-cases.json'
import { computeVisibility, evalRule, referencedKeys } from './conditions.js'
import { questionError, validateSubmission } from './validation.js'

const defs = cases.definitions
const sorted = (o) => Object.keys(o).sort()

describe('條件顯示（共用案例）', () => {
  for (const c of cases.visibility) {
    it(c.name, () => {
      const result = computeVisibility(defs[c.definition], c.answers)
      expect(result.questions).toEqual(c.visible)
      if (c.sections) expect(result.sections).toEqual(c.sections)
      if (c.carried) expect(result.carried).toEqual(c.carried)
    })
  }
})

describe('送出驗證（共用案例）', () => {
  for (const c of cases.validation) {
    it(c.name, () => {
      const result = validateSubmission(defs[c.definition], c.answers, c.others || {})
      expect(sorted(result.errors)).toEqual([...c.errors].sort())
      expect(sorted(result.answers)).toEqual([...c.saved].sort())
      expect(sorted(result.others)).toEqual([...(c.saved_others || [])].sort())
      if (c.saved_values) expect(result.answers).toEqual(c.saved_values)
    })
  }
})

describe('其他', () => {
  it('未知運算子為 false', () => {
    expect(evalRule({ question: 'a', operator: 'bogus', value: 1 }, { a: 1 })).toBe(false)
  })

  it('referencedKeys 收集巢狀條件', () => {
    const keys = referencedKeys({
      logic: 'or',
      conditions: [{ question: 'a', operator: 'eq' }, { logic: 'and', conditions: [{ question: 'b', operator: 'eq' }] }],
    })
    expect([...keys]).toEqual(['a', 'b'])
  })

  it('questionError 處理必填與空白', () => {
    const q = { key: 'x', type: 'short_text', title: 'x', required: true }
    expect(questionError(q, '  ')).toEqual({ key: 'required' })
    expect(questionError({ ...q, required: false }, '')).toBeNull()
    expect(questionError(q, 'ok')).toBeNull()
  })

  it('規則運算式錯誤時不阻擋', () => {
    const q = { key: 'x', type: 'short_text', title: 'x', settings: { validation: { type: 'regex', pattern: '(' } } }
    expect(questionError(q, 'anything')).toBeNull()
  })
})
