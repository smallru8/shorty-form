import { describe, expect, it, beforeAll } from 'vitest'
import { mount as baseMount } from '@vue/test-utils'
import { createAppI18n } from '../i18n/index.js'
import { nextTick } from 'vue'
import cases from '@shared/logic-cases.json'
import SurveyForm from './SurveyForm.vue'
import QuestionField from './QuestionField.vue'

beforeAll(() => {
  window.scrollTo = () => {}
  Element.prototype.scrollIntoView = () => {}
})

// 預設以繁體中文掛載，個別測試可指定語言
function mount(component, options = {}, locale = 'zh-TW') {
  return baseMount(component, { ...options, global: { plugins: [createAppI18n(locale)] } })
}

const xuanwu = cases.definitions.xuanwu
const shown = (w) => w.findAll('[data-question]').map((el) => el.attributes('data-question'))

async function pick(wrapper, key, label) {
  const input = wrapper
    .findAll(`[data-question="${key}"] label`)
    .find((l) => l.text().trim() === label)
    .find('input')
  await input.setValue(true)
  await nextTick()
}

describe('SurveyForm：Discord範例', () => {
  it('一開始只顯示問題一', () => {
    const w = mount(SurveyForm, { props: { survey: xuanwu } })
    expect(shown(w)).toEqual(['q1'])
  })

  it('選「是」顯示問題二、三、四；改選「否」隱藏', async () => {
    const w = mount(SurveyForm, { props: { survey: xuanwu } })
    await pick(w, 'q1', '是')
    expect(shown(w)).toEqual(['q1', 'q2', 'q3', 'q4'])
    await pick(w, 'q1', '否')
    expect(shown(w)).toEqual(['q1', 'q5'])
  })

  it('必填未填時顯示錯誤、不送出', async () => {
    const w = mount(SurveyForm, { props: { survey: xuanwu } })
    await w.find('form').trigger('submit')
    await nextTick()
    expect(w.emitted('submit')).toBeUndefined()
    expect(w.find('[data-question="q1"] .q-error').text()).toContain('必填')
  })

  it('送出時排除隱藏題目的答案', async () => {
    const w = mount(SurveyForm, { props: { survey: xuanwu } })
    await pick(w, 'q1', '是')
    await w.find('[data-question="q2"] .scale-option:nth-child(3) input').setValue(true)
    await pick(w, 'q3', 'A')
    await pick(w, 'q1', '否') // 改為否：q2、q3 的答案不應送出
    await w.find('form').trigger('submit')
    expect(w.emitted('submit')[0][0]).toEqual({ answers: { q1: '否' }, others: {} })
  })

  it('initialAnswers 會帶入表單（目前僅供元件重用，前台不使用）', () => {
    const w = mount(SurveyForm, {
      props: { survey: xuanwu, initialAnswers: { q1: '是', q2: 4, q3: ['B'] } },
    })
    expect(shown(w)).toEqual(['q1', 'q2', 'q3', 'q4'])
    expect(w.find('[data-question="q2"] .scale-option.active').text()).toBe('4')
  })
})

describe('SurveyForm：多區段', () => {
  const chain = cases.definitions.chain

  it('依條件決定頁數，並在換頁前驗證', async () => {
    const w = mount(SurveyForm, { props: { survey: chain } })
    // a 未作答 → 只有 s1 一頁 → 顯示送出
    expect(w.text()).toContain('送出')
    await pick(w, 'a', 'n')
    // a=n → s2 出現，變成兩頁
    expect(w.text()).toContain('下一頁')
    await w.find('form').trigger('submit') // 下一頁
    await nextTick()
    expect(shown(w)).toEqual(['e'])
    await w.find('form').trigger('submit') // e 必填未填
    await nextTick()
    expect(w.emitted('submit')).toBeUndefined()
    await w.find('[data-question="e"] input').setValue('ok')
    await w.find('form').trigger('submit')
    expect(w.emitted('submit')[0][0].answers).toEqual({ a: 'n', e: 'ok' })
  })
})

describe('QuestionField', () => {
  it('輸入「其他」文字會自動勾選其他', async () => {
    const q = { key: 'c', type: 'checkbox', title: 'C', options: ['A'], settings: { has_other: true } }
    const w = mount(QuestionField, { props: { question: q, modelValue: [] } })
    await w.find('.other-input').setValue('自填')
    expect(w.emitted('update:other')[0]).toEqual(['自填'])
    expect(w.emitted('update:modelValue')[0]).toEqual([['__other__']])
  })

  it('單選方格輸出 {列: 欄}', async () => {
    const q = { key: 'g', type: 'grid_radio', title: 'G', settings: { rows: ['r1', 'r2'], columns: ['c1', 'c2'] } }
    const w = mount(QuestionField, { props: { question: q, modelValue: { r1: 'c1' } } })
    await w.find('.grid-table tbody tr:nth-child(2) td:nth-child(3) input').setValue(true)
    expect(w.emitted('update:modelValue')[0]).toEqual([{ r1: 'c1', r2: 'c2' }])
  })

  it('核取方塊格取消最後一項時移除該列', async () => {
    const q = { key: 'g', type: 'grid_checkbox', title: 'G', settings: { rows: ['r1'], columns: ['c1', 'c2'] } }
    const w = mount(QuestionField, { props: { question: q, modelValue: { r1: ['c1'] } } })
    await w.find('.grid-table tbody td:nth-child(2) input').setValue(false)
    expect(w.emitted('update:modelValue')[0]).toEqual([{}])
  })

  it('顯示錯誤訊息與必填標記', () => {
    const q = { key: 't', type: 'short_text', title: 'T', required: true }
    const w = mount(QuestionField, { props: { question: q, error: '此題為必填' } })
    expect(w.find('.req').exists()).toBe(true)
    expect(w.find('.q-error').text()).toContain('此題為必填')
    expect(w.classes()).toContain('has-error')
  })
})

describe('QuestionField：選項圖片', () => {
  const A = 'a'.repeat(32) + '.png'
  const B = 'b'.repeat(32) + '.jpg'
  const question = (type, images) => ({
    key: 'pic',
    type,
    title: '選一張',
    required: false,
    options: ['貓', '狗', '鳥'],
    settings: { option_images: images, has_other: true },
  })

  it('單選：有圖片的選項顯示圖片並改為卡片排列', () => {
    const w = mount(QuestionField, { props: { question: question('radio', { 貓: A, 狗: B }) } })
    expect(w.find('.choices').classes()).toContain('has-images')
    const imgs = w.findAll('img.choice-img')
    expect(imgs.map((i) => i.attributes('src'))).toEqual([`/api/uploads/${A}`, `/api/uploads/${B}`])
    // 圖片為裝飾（選項名稱由文字提供，避免螢幕閱讀器重複念）
    expect(imgs.map((i) => i.attributes('alt'))).toEqual(['', ''])
    expect(w.findAll('label.choice').map((l) => l.text().trim()).slice(0, 2)).toEqual(['貓', '狗'])
    // 放大鈕在 label 外
    expect(w.findAll('label.choice .zoom-btn')).toHaveLength(0)
    expect(w.findAll('.choice-cell > .zoom-btn')).toHaveLength(2)
  })

  it('點選含圖片的選項送出的仍是選項文字', async () => {
    const w = mount(QuestionField, { props: { question: question('checkbox', { 狗: B }) } })
    const dog = w.findAll('label.choice').find((l) => l.text().includes('狗'))
    await dog.find('input').setValue(true)
    expect(w.emitted('update:modelValue').at(-1)).toEqual([['狗']])
  })

  it('不合法的圖片識別碼不會產生圖片（防止外部網址）', () => {
    const w = mount(QuestionField, {
      props: { question: question('radio', { 貓: 'https://evil.example/x.png', 狗: '../x.png' }) },
    })
    expect(w.findAll('img').length).toBe(0)
    expect(w.find('.choices').classes()).not.toContain('has-images')
  })

  it('沒有圖片時維持原本的清單排列', () => {
    const w = mount(QuestionField, { props: { question: question('radio', undefined) } })
    expect(w.find('.choices').classes()).not.toContain('has-images')
  })
})

describe('SurveyForm：帶入選項', () => {
  const carry = cases.definitions.carry
  const rows = (w, key) => w.findAll(`[data-question="${key}"] .grid-table tbody th`).map((th) => th.text())
  const options = (w, key) => w.findAll(`[data-question="${key}"] label.choice`).map((l) => l.text().trim())
  async function rate(w, key, row, col) {
    const tr = w.findAll(`[data-question="${key}"] .grid-table tbody tr`).find((r) => r.find('th').text() === row)
    const cols = w.findAll(`[data-question="${key}"] .grid-table thead th`).map((th) => th.text())
    await tr.findAll('input')[cols.indexOf(col) - 1].setValue(true)
    await nextTick()
  }

  it('只顯示第一題選了的列與選項，改選時跟著變', async () => {
    const w = mount(SurveyForm, { props: { survey: carry } })
    expect(shown(w)).toEqual(['used'])
    await pick(w, 'used', '匯入')
    await pick(w, 'used', '刪除')
    expect(shown(w)).toEqual(['used', 'rating', 'keep', 'best'])
    expect(rows(w, 'rating')).toEqual(['匯入', '刪除'])
    expect(rows(w, 'keep')).toEqual(['匯入', '刪除'])
    expect(options(w, 'best')).toEqual(['匯入', '刪除'])

    // 選互斥選項：其他取消，後續題目都不顯示
    await pick(w, 'used', '都沒用過')
    expect(shown(w)).toEqual(['used'])
  })

  it('送出時只送出顯示的列，取消勾選的項目答案不送出', async () => {
    const w = mount(SurveyForm, { props: { survey: carry } })
    await pick(w, 'used', '匯入')
    await pick(w, 'used', '刪除')
    await rate(w, 'rating', '匯入', '5')
    await rate(w, 'rating', '刪除', '2')
    await rate(w, 'keep', '匯入', '是')
    await rate(w, 'keep', '刪除', '否')
    await pick(w, 'best', '刪除')
    // 取消「刪除」：它的評分與「最常用」都不算數，最常用要重選
    const del = w.findAll('[data-question="used"] label').find((l) => l.text().trim() === '刪除').find('input')
    await del.setValue(false)
    await nextTick()
    expect(rows(w, 'rating')).toEqual(['匯入'])
    await w.find('form').trigger('submit')
    await nextTick()
    expect(w.emitted('submit')).toBeUndefined()
    expect(w.find('[data-question="best"] .q-error').text()).toContain('必填')
    await pick(w, 'best', '匯入')
    await w.find('form').trigger('submit')
    expect(w.emitted('submit')[0][0]).toEqual({
      answers: { used: ['匯入'], rating: { 匯入: '5' }, keep: { 匯入: '是' }, best: '匯入' },
      others: {},
    })
  })
})
