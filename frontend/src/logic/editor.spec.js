import { describe, expect, it } from 'vitest'
import {
  BRANCH_TYPES,
  MAX_QUESTION_IMAGES,
  applyTypeDefaults,
  branchRowInUse,
  cleanSurveyForSave,
  conditionProblems,
  getBranch,
  isoToLocalInput,
  localInputToIso,
  locateSaveErrors,
  newQuestion,
  newSurvey,
  pruneOptionImages,
  renameOptionInConditions,
  renameRowInConditions,
  setBranch,
  sourcesBefore,
  targetsAfter,
  textRows,
  parseBulkOptions,
  onlyPlaceholders,
  mergeBulkOptions,
  pruneExclusiveOptions,
  renameExclusiveOption,
  carrySourcesBefore,
  carrySourceItems,
  renameCarriedItem,
} from './editor.js'

describe('快速新增選項', () => {
  it('一行一個，去掉空行、前後空白與重複，支援 Windows 換行', () => {
    expect(parseBulkOptions('  蘋果 \r\n\r\n香蕉\n蘋果\n   \n芭樂\n')).toEqual(['蘋果', '香蕉', '芭樂'])
    expect(parseBulkOptions('')).toEqual([])
    expect(parseBulkOptions(undefined)).toEqual([])
  })

  it('去掉開頭的項目符號與編號', () => {
    const text = ['- 甲', '* 乙', '• 丙', '1. 丁', '2) 戊', '(3) 己', '（4）庚', '5、辛', 'A. 壬', 'b) 癸'].join('\n')
    expect(parseBulkOptions(text)).toEqual(['甲', '乙', '丙', '丁', '戊', '己', '庚', '辛', '壬', '癸'])
  })

  it('不會誤刪看起來像編號的內容', () => {
    const text = ['1-3 次', '2.5 小時', '10 分以上', 'e.g. 範例', 'A+', '-1 度', '100%'].join('\n')
    expect(parseBulkOptions(text)).toEqual(['1-3 次', '2.5 小時', '10 分以上', 'e.g. 範例', 'A+', '-1 度', '100%'])
  })

  it('可關閉去除編號', () => {
    expect(parseBulkOptions('1. 甲\n- 乙', { stripMarkers: false })).toEqual(['1. 甲', '- 乙'])
  })

  it('判斷清單是否只有預設文字', () => {
    expect(onlyPlaceholders(['選項 1'], '選項')).toBe(true)
    expect(onlyPlaceholders(['選項 1', '選項 2'], '選項')).toBe(true)
    expect(onlyPlaceholders(['選項 1', '是'], '選項')).toBe(false)
    expect(onlyPlaceholders(['列 1'], '列')).toBe(true)
  })

  it('接在後面時略過已存在的選項；取代時整份換掉', () => {
    expect(mergeBulkOptions(['是', '否'], ['否', '不確定'])).toEqual({ list: ['是', '否', '不確定'], added: 1, skipped: 1 })
    expect(mergeBulkOptions(['選項 1'], ['甲', '乙'], true)).toEqual({ list: ['甲', '乙'], added: 2, skipped: 0 })
  })
})

describe('textRows（多行說明欄高度）', () => {
  it('跟著行數長高，有上下限', () => {
    expect(textRows('')).toBe(1)
    expect(textRows(undefined)).toBe(1)
    expect(textRows('一行')).toBe(1)
    expect(textRows(['a', 'b', 'c'].join(String.fromCharCode(10)))).toBe(3)
    expect(textRows(['a', 'b'].join(String.fromCharCode(13, 10)))).toBe(2)
    expect(textRows(Array(30).fill('x').join(String.fromCharCode(10)))).toBe(10)
    expect(textRows('', 2)).toBe(2)
  })
})

function sample() {
  return {
    sections: [
      {
        key: 's1',
        questions: [
          { key: 'q1', type: 'radio', title: '你用過Discord嗎？', options: ['是', '否'], visible_if: null },
          { key: 'q2', type: 'short_text', title: 'Q2', visible_if: null },
        ],
      },
      { key: 's2', visible_if: null, questions: [{ key: 'q3', type: 'short_text', title: 'Q3', visible_if: null }] },
    ],
  }
}

describe('editor helpers', () => {
  it('newSurvey 至少有一區段一題', () => {
    const s = newSurvey()
    expect(s.sections).toHaveLength(1)
    expect(s.sections[0].questions).toHaveLength(1)
  })

  it('newQuestion 產生唯一 key', () => {
    const keys = new Set(Array.from({ length: 200 }, () => newQuestion().key))
    expect(keys.size).toBe(200)
  })

  it('applyTypeDefaults 依題型補預設值', () => {
    const q = newQuestion('radio')
    expect(q.options).toEqual(['選項 1'])
    q.type = 'linear_scale'
    applyTypeDefaults(q)
    expect(q.options).toEqual([])
    expect(q.settings).toMatchObject({ min: 1, max: 5 })
    q.type = 'grid_checkbox'
    applyTypeDefaults(q)
    expect(q.settings.rows).toEqual(['列 1'])
    expect(q.settings.min).toBeUndefined()
  })

  it('sourcesBefore / targetsAfter', () => {
    const s = sample()
    expect(sourcesBefore(s, { questionKey: 'q2' }).map((q) => q.key)).toEqual(['q1'])
    expect(sourcesBefore(s, { sectionKey: 's2' }).map((q) => q.key)).toEqual(['q1', 'q2'])
    expect(targetsAfter(s, 'q1').map((t) => `${t.kind}:${t.item.key}`)).toEqual([
      'question:q2',
      'section:s2',
      'question:q3',
    ])
  })

  it('分支：選「是」顯示 q2 與區段 s2', () => {
    const s = sample()
    const [q2] = [s.sections[0].questions[1]]
    setBranch(q2, 'q1', ['是'])
    setBranch(s.sections[1], 'q1', ['是'])
    expect(q2.visible_if).toEqual({ logic: 'or', conditions: [{ question: 'q1', operator: 'eq', value: '是' }] })
    expect(getBranch(q2, 'q1')).toEqual({ editable: true, values: ['是'] })
    setBranch(q2, 'q1', [])
    expect(q2.visible_if).toBeNull()
  })

  it('分支：已有複雜條件時不可在分支面板編輯', () => {
    const t = { visible_if: { logic: 'and', conditions: [{ question: 'x', operator: 'answered' }] } }
    expect(getBranch(t, 'q1').editable).toBe(false)
  })

  it('conditionProblems 偵測引用後面的題目', () => {
    const s = sample()
    s.sections[0].questions[0].visible_if = { logic: 'and', conditions: [{ question: 'q3', operator: 'answered' }] }
    expect(Object.keys(conditionProblems(s))).toEqual(['q1'])
  })

  it('選項改名同步條件', () => {
    const s = sample()
    s.sections[0].questions[1].visible_if = { logic: 'or', conditions: [{ question: 'q1', operator: 'eq', value: '是' }] }
    s.sections[1].visible_if = { logic: 'or', conditions: [{ question: 'q1', operator: 'in', value: ['是', '否'] }] }
    renameOptionInConditions(s, 'q1', '是', '有')
    expect(s.sections[0].questions[1].visible_if.conditions[0].value).toBe('有')
    expect(s.sections[1].visible_if.conditions[0].value).toEqual(['有', '否'])
  })

  it('時間轉換來回一致', () => {
    const iso = localInputToIso('2030-05-06T07:08')
    expect(isoToLocalInput(iso)).toBe('2030-05-06T07:08')
    expect(localInputToIso('')).toBeNull()
  })

  it('cleanSurveyForSave 去除空白選項與後端唯讀欄位', () => {
    const s = { ...sample(), id: 1, response_count: 3 }
    s.sections[0].questions[0].options = [' 是 ', '', '否']
    const out = cleanSurveyForSave(s)
    expect(out.sections[0].questions[0].options).toEqual(['是', '否'])
    expect(out.id).toBeUndefined()
    expect(out.response_count).toBeUndefined()
  })
})

describe('選項圖片清理', () => {
  const A = 'a'.repeat(32) + '.png'
  const B = 'b'.repeat(32) + '.png'

  it('移除已刪除選項的圖片，並配合選項文字去除空白', () => {
    const q = { type: 'radio', options: ['是', '否'], settings: { option_images: { '是 ': A, 已刪除: B } } }
    pruneOptionImages(q)
    expect(q.settings.option_images).toEqual({ 是: A })
  })

  it('改成下拉選單或其他題型時移除圖片設定', () => {
    for (const type of ['dropdown', 'short_text']) {
      const q = { type, options: ['是'], settings: { option_images: { 是: A } } }
      pruneOptionImages(q)
      expect(q.settings.option_images).toBeUndefined()
    }
  })

  it('cleanSurveyForSave 會一併清理', () => {
    const s = {
      sections: [{ key: 's', title: '', questions: [
        { key: 'q', type: 'checkbox', title: 'x', options: [' 是 ', ''], settings: { option_images: { 是: A, 否: B } } },
      ] }],
    }
    const out = cleanSurveyForSave(s)
    expect(out.sections[0].questions[0].settings.option_images).toEqual({ 是: A })
  })
})

describe('方格題分支（指定列）', () => {
  function gridSurvey() {
    return {
      sections: [
        {
          key: 's1',
          questions: [
            { key: 'g', type: 'grid_radio', title: 'G', settings: { rows: ['服務', '價格'], columns: ['滿意', '不滿意'] } },
            { key: 't', type: 'short_text', title: 'T', visible_if: null },
          ],
        },
      ],
    }
  }

  it('setBranch / getBranch 以列區分', () => {
    const s = gridSurvey()
    const t = s.sections[0].questions[1]
    setBranch(t, 'g', ['不滿意'], '服務')
    expect(t.visible_if).toEqual({ logic: 'or', conditions: [{ question: 'g', row: '服務', operator: 'eq', value: '不滿意' }] })
    expect(getBranch(t, 'g', '服務')).toEqual({ editable: true, values: ['不滿意'] })
    // 針對其他列時不可編輯，避免覆蓋
    expect(getBranch(t, 'g', '價格').editable).toBe(false)
    expect(getBranch(t, 'g').editable).toBe(false)
    expect(branchRowInUse(s, 'g')).toBe('服務')
    setBranch(t, 'g', [], '服務')
    expect(t.visible_if).toBeNull()
    expect(branchRowInUse(s, 'g')).toBeNull()
  })

  it('一般題目的分支不帶 row', () => {
    const t = { visible_if: null }
    setBranch(t, 'q1', ['是'])
    expect(t.visible_if.conditions[0]).toEqual({ question: 'q1', operator: 'eq', value: '是' })
  })

  it('列改名同步條件', () => {
    const s = gridSurvey()
    const t = s.sections[0].questions[1]
    setBranch(t, 'g', ['滿意'], '服務')
    renameRowInConditions(s, 'g', '服務', '客服')
    expect(t.visible_if.conditions[0].row).toBe('客服')
  })

  it('可使用分支面板的題型包含方格與線性刻度', () => {
    expect(BRANCH_TYPES).toEqual(expect.arrayContaining(['radio', 'checkbox', 'dropdown', 'linear_scale', 'grid_radio', 'grid_checkbox']))
  })
})

describe('題目圖片', () => {
  const A = 'a'.repeat(32) + '.png'
  const B = 'b'.repeat(32) + '.jpg'

  it('切換題型時保留多張題目圖片與順序', () => {
    const q = newQuestion('radio')
    q.settings.images = [B, A]
    q.type = 'grid_checkbox'
    applyTypeDefaults(q)
    expect(q.settings.images).toEqual([B, A])
    q.type = 'short_text'
    applyTypeDefaults(q)
    expect(q.settings.images).toEqual([B, A])
  })

  it('舊格式單張 image 轉為 images', () => {
    const q = { type: 'short_text', settings: { image: A } }
    applyTypeDefaults(q)
    expect(q.settings).toEqual({ images: [A] })
  })

  it('上限與後端一致', () => {
    expect(MAX_QUESTION_IMAGES).toBe(10)
  })
})

describe('儲存錯誤定位', () => {
  const survey = {
    sections: [
      { key: 's1', questions: [{ key: 'q1' }, { key: 'q2' }] },
      { key: 's2', questions: [{ key: 'q3' }] },
    ],
  }

  it('問卷定義檢查的 items 依索引對應到題目與區段', () => {
    const { byKey, list } = locateSaveErrors(survey, {
      message: '問卷設定有誤',
      items: [
        { message: '第 1 區段第 2 題：標題不可空白', detail: '標題不可空白', section_index: 0, question_index: 1, section: 's1', question: 'q2' },
        { message: '第 1 區段第 2 題：選項不可重複', detail: '選項不可重複', section_index: 0, question_index: 1, section: 's1', question: 'q2' },
        { message: '第 2 區段：條件只能引用前面的題目（x）', detail: '條件只能引用前面的題目（x）', section_index: 1, question_index: null, section: 's2', question: null },
        { message: '結束時間必須晚於開始時間', detail: '結束時間必須晚於開始時間', section_index: null, question_index: null },
      ],
    })
    expect(byKey).toEqual({
      q2: ['標題不可空白', '選項不可重複'],
      s2: ['條件只能引用前面的題目（x）'],
    })
    expect(list.map((x) => [x.key, x.kind])).toEqual([
      ['q2', 'question'],
      ['q2', 'question'],
      ['s2', 'section'],
      [null, null],
    ])
  })

  it('Pydantic 欄位錯誤依 loc 對應', () => {
    const { byKey, list } = locateSaveErrors(survey, [
      { loc: ['body', 'sections', 1, 'questions', 0, 'title'], msg: 'String should have at most 5000 characters' },
      { loc: ['body', 'title'], msg: 'Field required' },
    ])
    expect(byKey).toEqual({ q3: ['標題：String should have at most 5000 characters'] })
    expect(list[0]).toMatchObject({ key: 'q3', kind: 'question', message: '第 2 區段第 1 題：標題：String should have at most 5000 characters' })
    expect(list[1]).toMatchObject({ key: null, message: 'title: Field required' })
  })

  it('沒有細節時回傳空結果', () => {
    expect(locateSaveErrors(survey, null)).toEqual({ byKey: {}, list: [] })
    expect(locateSaveErrors(survey, { message: 'x' })).toEqual({ byKey: {}, list: [] })
  })
})

describe('段落（純顯示）', () => {
  function withStatement() {
    return {
      sections: [
        {
          key: 's1',
          questions: [
            { key: 'q1', type: 'radio', title: 'Q1', options: ['是'], visible_if: null },
            { key: 'p', type: 'statement', title: '', description: '說明', visible_if: null },
            { key: 'q2', type: 'short_text', title: 'Q2', visible_if: null },
          ],
        },
      ],
    }
  }

  it('不能當條件來源', () => {
    const s = withStatement()
    expect(sourcesBefore(s, { questionKey: 'q2' }).map((q) => q.key)).toEqual(['q1'])
  })

  it('既有條件引用了段落（例如題型被改成段落）會被標出', () => {
    const s = withStatement()
    s.sections[0].questions[2].visible_if = { logic: 'and', conditions: [{ question: 'p', operator: 'answered' }] }
    expect(conditionProblems(s).q2[0]).toContain('段落')
  })

  it('切換成段落時清除選項與必填，保留題目圖片', () => {
    const q = newQuestion('radio')
    q.required = true
    q.settings.images = ['a'.repeat(32) + '.png']
    q.settings.has_other = true
    q.type = 'statement'
    applyTypeDefaults(q)
    expect(q.options).toEqual([])
    expect(q.required).toBe(false)
    expect(q.settings).toEqual({ images: ['a'.repeat(32) + '.png'] })
  })
})

describe('互斥選項設定', () => {
  it('儲存時移除已刪除選項與不支援題型的設定', () => {
    const q = { type: 'checkbox', options: ['A', '都沒有'], settings: { exclusive_options: ['都沒有', '已刪除', '都沒有'] } }
    pruneExclusiveOptions(q)
    expect(q.settings.exclusive_options).toEqual(['都沒有'])
    const d = { type: 'dropdown', options: ['A'], settings: { exclusive_options: ['A'] } }
    pruneExclusiveOptions(d)
    expect(d.settings.exclusive_options).toBeUndefined()
  })

  it('選項改名時跟著改', () => {
    const q = { type: 'radio', options: ['無'], settings: { exclusive_options: ['無'] } }
    renameExclusiveOption(q, '無', '以上皆無')
    expect(q.settings.exclusive_options).toEqual(['以上皆無'])
  })

  it('切換題型：單選與多選之間保留，其他題型清除', () => {
    const q = { type: 'checkbox', options: ['A', '無'], settings: { exclusive_options: ['無'] } }
    q.type = 'radio'
    applyTypeDefaults(q)
    expect(q.settings.exclusive_options).toEqual(['無'])
    q.type = 'dropdown'
    applyTypeDefaults(q)
    expect(q.settings.exclusive_options).toBeUndefined()
  })
})

describe('帶入選項（carry_from）', () => {
  const survey = () => ({
    sections: [{ key: 's', questions: [
      { key: 'used', type: 'checkbox', options: ['匯入', '刪除', '都沒用過'], settings: { exclusive_options: ['都沒用過'] } },
      { key: 'txt', type: 'short_text', options: [], settings: {} },
      { key: 'rating', type: 'grid_radio', options: [], settings: { carry_from: 'used', rows: ['匯入', '刪除'], columns: ['1'] } },
      { key: 'best', type: 'radio', options: ['匯入', '刪除'], settings: { carry_from: 'used', option_images: { 刪除: 'x.png' } } },
      { key: 'why', type: 'short_text', options: [], settings: {}, visible_if: { logic: 'and', conditions: [
        { question: 'rating', row: '刪除', operator: 'eq', value: '1' },
        { question: 'best', operator: 'eq', value: '刪除' },
      ] } },
    ] }],
  })

  it('來源只能是前面的單選、多選、下拉選單', () => {
    expect(carrySourcesBefore(survey(), 'rating').map((q) => q.key)).toEqual(['used'])
    expect(carrySourcesBefore(survey(), 'used')).toEqual([])
  })

  it('帶入來源題的選項時去掉互斥選項', () => {
    expect(carrySourceItems(survey().sections[0].questions[0])).toEqual(['匯入', '刪除'])
    expect(carrySourceItems(null)).toEqual([])
  })

  it('來源選項改名時，帶入的列／選項、圖片與條件跟著改', () => {
    const s = survey()
    renameCarriedItem(s, 'used', '刪除', '移除')
    const [, , rating, best, why] = s.sections[0].questions
    expect(rating.settings.rows).toEqual(['匯入', '移除'])
    expect(best.options).toEqual(['匯入', '移除'])
    expect(best.settings.option_images).toEqual({ 移除: 'x.png' })
    expect(why.visible_if.conditions[0].row).toBe('移除')
    expect(why.visible_if.conditions[1].value).toBe('移除')
  })

  it('切換題型時保留 carry_from（僅限可帶入的題型）', () => {
    const q = { type: 'grid_radio', options: [], settings: { carry_from: 'used', rows: ['a'], columns: ['1'] } }
    q.type = 'grid_checkbox'
    applyTypeDefaults(q)
    expect(q.settings.carry_from).toBe('used')
    q.type = 'short_text'
    applyTypeDefaults(q)
    expect(q.settings.carry_from).toBeUndefined()
  })
})
