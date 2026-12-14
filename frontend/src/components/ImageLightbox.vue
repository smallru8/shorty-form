<script setup>
// 圖片放大檢視：可在多張圖片間切換（按鈕或左右鍵），點背景、按 Esc 或關閉鈕關閉
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps({
  images: { type: Array, default: () => [] }, // [{ src, alt }]
  index: { type: Number, default: null }, // null = 關閉
})
const emit = defineEmits(['close', 'update:index'])
const { t } = useI18n()
const closeBtn = ref(null)
let lastFocus = null

const open = computed(() => props.index !== null && props.index >= 0 && props.index < props.images.length)
const current = computed(() => (open.value ? props.images[props.index] : null))
const multiple = computed(() => props.images.length > 1)

function go(delta) {
  if (!multiple.value) return
  const n = props.images.length
  emit('update:index', (props.index + delta + n) % n)
}

function onKey(e) {
  if (e.key === 'Escape') emit('close')
  else if (e.key === 'ArrowLeft') go(-1)
  else if (e.key === 'ArrowRight') go(1)
}

watch(
  open,
  async (isOpen) => {
    if (isOpen) {
      lastFocus = document.activeElement
      window.addEventListener('keydown', onKey)
      await nextTick()
      closeBtn.value?.focus()
    } else {
      window.removeEventListener('keydown', onKey)
      lastFocus?.focus?.()
      lastFocus = null
    }
  },
  { immediate: true },
)
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <Teleport to="body">
    <div
      v-if="current"
      class="lightbox"
      role="dialog"
      aria-modal="true"
      :aria-label="current.alt"
      data-testid="lightbox"
      @click.self="emit('close')"
    >
      <img :src="current.src" :alt="current.alt" class="lightbox-img" @click="emit('close')" />
      <button ref="closeBtn" type="button" class="lb-btn lightbox-close" :aria-label="t('field.closeImage')" @click="emit('close')">✕</button>
      <template v-if="multiple">
        <button type="button" class="lb-btn lb-prev" :aria-label="t('field.prevImage')" @click="go(-1)">‹</button>
        <button type="button" class="lb-btn lb-next" :aria-label="t('field.nextImage')" @click="go(1)">›</button>
        <div class="lb-counter" data-testid="lightbox-counter">{{ index + 1 }} / {{ images.length }}</div>
      </template>
    </div>
  </Teleport>
</template>

<style scoped>
.lightbox {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  background: rgba(10, 14, 22, 0.85);
}
/* 填滿可用空間並等比例縮放，小圖也會放大顯示 */
.lightbox-img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  cursor: zoom-out;
}
.lb-btn {
  position: absolute;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  padding: 0;
  border: none;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.92);
  color: #111;
  font-size: 20px;
  line-height: 1;
  cursor: pointer;
}
.lightbox-close {
  top: 12px;
  right: 12px;
}
.lb-prev,
.lb-next {
  top: 50%;
  transform: translateY(-50%);
  font-size: 30px;
}
.lb-prev {
  left: 12px;
}
.lb-next {
  right: 12px;
}
.lb-counter {
  position: absolute;
  bottom: 14px;
  left: 50%;
  transform: translateX(-50%);
  padding: 4px 12px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.92);
  color: #111;
  font-size: 14px;
}
</style>
