// 題目圖片、選項圖片放大檢視
import { afterEach, describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { createAppI18n } from '../i18n/index.js'
import QuestionField from './QuestionField.vue'

const IMG = 'a'.repeat(32) + '.png'
const IMG2 = 'b'.repeat(32) + '.jpg'

function mountField(question, props = {}) {
  return mount(QuestionField, {
    props: { question, ...props },
    attachTo: document.body,
    global: { plugins: [createAppI18n('zh-TW')] },
  })
}
const lightbox = () => document.body.querySelector('[data-testid="lightbox"]')

afterEach(() => {
  document.body.innerHTML = ''
})

const lbSrc = () => lightbox().querySelector('img').getAttribute('src')
const key = async (k) => {
  window.dispatchEvent(new KeyboardEvent('keydown', { key: k }))
  await nextTick()
}

describe('題目圖片', () => {
  it('單張：點擊可放大、Esc 關閉，沒有切換鈕', async () => {
    const w = mountField({ key: 'q', type: 'short_text', title: '看圖回答', settings: { images: [IMG] } })
    const imgs = w.findAll('[data-testid="question-image"]')
    expect(imgs).toHaveLength(1)
    expect(w.find('.q-images').classes()).not.toContain('multi')
    expect(lightbox()).toBeNull()
    await imgs[0].trigger('click')
    expect(lbSrc()).toBe(`/api/uploads/${IMG}`)
    expect(lightbox().querySelector('[data-testid="lightbox-counter"]')).toBeNull()
    await key('Escape')
    expect(lightbox()).toBeNull()
    w.unmount()
  })

  it('多張：依順序排列，放大後可用按鈕與左右鍵切換', async () => {
    const IMG3 = 'c'.repeat(32) + '.webp'
    const w = mountField({ key: 'q', type: 'radio', title: '比較', options: ['甲'], settings: { images: [IMG, IMG2, IMG3] } })
    const imgs = w.findAll('[data-testid="question-image"]')
    expect(imgs.map((i) => i.attributes('src'))).toEqual([IMG, IMG2, IMG3].map((id) => `/api/uploads/${id}`))
    expect(imgs.map((i) => i.attributes('alt'))).toEqual(['比較（1）', '比較（2）', '比較（3）'])
    expect(w.find('.q-images').classes()).toContain('multi')

    await imgs[1].trigger('click')
    expect(lbSrc()).toBe(`/api/uploads/${IMG2}`)
    expect(lightbox().querySelector('[data-testid="lightbox-counter"]').textContent).toBe('2 / 3')
    lightbox().querySelector('[aria-label="下一張"]').click()
    await nextTick()
    expect(lbSrc()).toBe(`/api/uploads/${IMG3}`)
    await key('ArrowRight') // 最後一張再往後回到第一張
    expect(lbSrc()).toBe(`/api/uploads/${IMG}`)
    await key('ArrowLeft')
    expect(lbSrc()).toBe(`/api/uploads/${IMG3}`)
    lightbox().querySelector('[aria-label="上一張"]').click()
    await nextTick()
    expect(lightbox().querySelector('[data-testid="lightbox-counter"]').textContent).toBe('2 / 3')
    w.unmount()
  })

  it('不合法的圖片識別碼不顯示', () => {
    const w = mountField({ key: 'q', type: 'short_text', title: 'x', settings: { images: ['../../etc/passwd', 'https://x/y.png'] } })
    expect(w.find('[data-testid="question-image"]').exists()).toBe(false)
    w.unmount()
  })
})

describe('選項圖片放大', () => {
  it('按放大鈕開啟大圖，且不會選到該選項', async () => {
    const w = mountField({
      key: 'q',
      type: 'radio',
      title: '選一個',
      options: ['貓', '狗'],
      settings: { option_images: { 貓: IMG, 狗: IMG2 } },
    })
    const zoom = w.findAll('.zoom-btn')
    expect(zoom).toHaveLength(2)
    expect(zoom[1].attributes('aria-label')).toBe('放大圖片：狗')
    await zoom[1].trigger('click')
    expect(lightbox().querySelector('img').getAttribute('src')).toBe(`/api/uploads/${IMG2}`)
    // 可在同一題各選項的圖片間切換
    expect(lightbox().querySelector('[data-testid="lightbox-counter"]').textContent).toBe('2 / 2')
    expect(w.emitted('update:modelValue')).toBeUndefined()
    // 點關閉鈕
    lightbox().querySelector('button').click()
    await nextTick()
    expect(lightbox()).toBeNull()
    w.unmount()
  })
})

describe('段落（純顯示）', () => {
  it('不是表單欄位：無輸入元件、無必填星號，說明保留換行，可放多張圖片', () => {
    const w = mountField({
      key: 'p',
      type: 'statement',
      title: '注意事項',
      description: '第一行\n第二行',
      required: true,
      settings: { images: [IMG, IMG2] },
    })
    const root = w.get('[data-question="p"]')
    expect(root.element.tagName).toBe('SECTION')
    expect(root.find('h3').text()).toBe('注意事項')
    expect(root.find('legend').exists()).toBe(false)
    expect(root.findAll('input, textarea, select')).toHaveLength(0)
    expect(root.find('.req').exists()).toBe(false)
    expect(root.find('.q-desc').text()).toBe('第一行\n第二行')
    expect(root.findAll('[data-testid="question-image"]')).toHaveLength(2)
    w.unmount()
  })

  it('標題空白時不顯示標題', () => {
    const w = mountField({ key: 'p', type: 'statement', title: '', description: '只有說明' })
    expect(w.find('h3').exists()).toBe(false)
    expect(w.find('.q-desc').text()).toBe('只有說明')
    w.unmount()
  })
})

describe('互斥選項（以上皆無）', () => {
  // 模擬 v-model：emit 後回寫 props
  function mountModel(question, value, other = '') {
    const w = mountField(question, { modelValue: value, other })
    w.setProps({
      'onUpdate:modelValue': (v) => w.setProps({ modelValue: v }),
      'onUpdate:other': (v) => w.setProps({ other: v }),
    })
    return w
  }
  const input = (w, label) => w.findAll('label.choice').find((l) => l.text().includes(label)).find('input')

  const checkboxQ = {
    key: 'q', type: 'checkbox', title: '用過哪些功能', options: ['報表', '排程', '以上功能我都沒有印象'],
    settings: { has_other: true, exclusive_options: ['以上功能我都沒有印象'] },
  }

  it('多選：勾選互斥選項時取消其他勾選並停用，含「其他」', async () => {
    const w = mountModel(checkboxQ, ['報表', '__other__'], '自訂')
    await nextTick()
    await input(w, '以上功能我都沒有印象').setValue(true)
    await nextTick()
    expect(w.props('modelValue')).toEqual(['以上功能我都沒有印象'])
    expect(w.props('other')).toBe('')
    expect(input(w, '報表').element.disabled).toBe(true)
    expect(input(w, '排程').element.disabled).toBe(true)
    expect(input(w, '其他').element.disabled).toBe(true)
    expect(w.find('.other-input').element.disabled).toBe(true)
    expect(input(w, '以上功能我都沒有印象').element.disabled).toBe(false)
    expect(w.find('[data-testid="exclusive-hint"]').text()).toContain('以上功能我都沒有印象')

    // 取消互斥選項後，其他選項恢復可選
    await input(w, '以上功能我都沒有印象').setValue(false)
    await nextTick()
    expect(w.props('modelValue')).toEqual([])
    expect(input(w, '報表').element.disabled).toBe(false)
    expect(w.find('[data-testid="exclusive-hint"]').exists()).toBe(false)
    await input(w, '報表').setValue(true)
    await input(w, '排程').setValue(true)
    expect(w.props('modelValue')).toEqual(['報表', '排程'])
    w.unmount()
  })

  it('單選：選了互斥選項時停用其他選項，再點一次可取消', async () => {
    const q = { key: 'r', type: 'radio', title: '最常用', required: true, options: ['報表', '都不常用'], settings: { exclusive_options: ['都不常用'] } }
    const w = mountModel(q, undefined)
    await nextTick()
    await input(w, '都不常用').setValue(true)
    await nextTick()
    expect(w.props('modelValue')).toBe('都不常用')
    expect(input(w, '報表').element.disabled).toBe(true)
    // 必填題平常沒有「清除選取」，但選了互斥選項時要能取消
    expect(w.find('.clear').exists()).toBe(true)
    await input(w, '都不常用').trigger('click')
    await nextTick()
    expect(w.props('modelValue')).toBeUndefined()
    expect(input(w, '報表').element.disabled).toBe(false)
    w.unmount()
  })

  it('沒有設定互斥選項時不停用任何選項', async () => {
    const w = mountModel({ ...checkboxQ, settings: {} }, ['以上功能我都沒有印象'])
    await nextTick()
    expect(w.findAll('input[type="checkbox"]').some((i) => i.element.disabled)).toBe(false)
    w.unmount()
  })
})
